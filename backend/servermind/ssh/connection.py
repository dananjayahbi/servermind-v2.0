"""SSH connection establishment and host-key trust."""

from __future__ import annotations

import base64
import hashlib
import logging
from pathlib import Path

import paramiko

from servermind.core.errors import (
    AuthenticationError,
    ConnectionFailureError,
    HostKeyMismatchError,
    SSHError,
)
from servermind.ssh.ppk import PPKHandler
from servermind.ssh.types import ConnectionProfile

logger = logging.getLogger(__name__)


def fingerprint(key: paramiko.PKey | None) -> str | None:
    if key is None:
        return None
    digest = hashlib.sha256(key.asbytes()).digest()
    return "SHA256:" + base64.b64encode(digest).decode("ascii").rstrip("=")


class TrustOnFirstUsePolicy(paramiko.MissingHostKeyPolicy):
    """Accept and pin a new host key; reject changed keys."""

    def __init__(self, known_hosts_path: Path) -> None:
        self._path = known_hosts_path

    def missing_host_key(
        self, client: paramiko.SSHClient, hostname: str, key: paramiko.PKey
    ) -> None:
        client.get_host_keys().add(hostname, key.get_name(), key)
        try:
            client.save_host_keys(str(self._path))
        except OSError as exc:
            logger.warning("Could not save host key for %s: %s", hostname, exc)
        logger.info("Accepted and stored new host key for %s", hostname)


def establish_connection(profile: ConnectionProfile, known_hosts_path: Path) -> paramiko.SSHClient:
    known_hosts_path.parent.mkdir(parents=True, exist_ok=True)
    known_hosts_path.touch(exist_ok=True)

    client = paramiko.SSHClient()
    try:
        client.load_host_keys(str(known_hosts_path))
    except (OSError, paramiko.SSHException):
        pass
    client.set_missing_host_key_policy(TrustOnFirstUsePolicy(known_hosts_path))

    pkey = None
    password = None
    if profile.auth_method == "ppk":
        if not profile.ppk_file_path:
            raise SSHError("Key authentication selected but no key file is configured")
        pkey = PPKHandler.load(profile.ppk_file_path, passphrase=profile.passphrase)
    elif profile.auth_method == "password":
        password = profile.password or None
        if not password:
            raise AuthenticationError(
                "Password authentication selected but no password is configured"
            )
    else:
        raise SSHError(f"Unsupported authentication method: {profile.auth_method}")

    try:
        client.connect(
            hostname=profile.hostname,
            port=profile.port,
            username=profile.username,
            pkey=pkey,
            password=password,
            timeout=profile.connection_timeout,
            allow_agent=False,
            look_for_keys=False,
            banner_timeout=profile.connection_timeout,
            auth_timeout=profile.connection_timeout,
        )
    except paramiko.BadHostKeyException as exc:
        raise HostKeyMismatchError(
            f"Host key mismatch for {profile.hostname}. The server's key has changed.",
            details={
                "hostname": profile.hostname,
                "presented": fingerprint(exc.key),
                "stored": fingerprint(exc.expected_key),
            },
        ) from exc
    except paramiko.AuthenticationException as exc:
        raise AuthenticationError(
            f"Authentication failed for {profile.username}@{profile.hostname}: {exc}"
        ) from exc
    except (TimeoutError, OSError) as exc:
        raise ConnectionFailureError(
            f"Network error connecting to {profile.hostname}:{profile.port}: {exc}"
        ) from exc
    except paramiko.SSHException as exc:
        raise SSHError(f"SSH error connecting to {profile.hostname}: {exc}") from exc

    transport = client.get_transport()
    if transport is not None:
        transport.set_keepalive(profile.keepalive_transport_interval)

    logger.info(
        "SSH connection established: %s@%s:%d", profile.username, profile.hostname, profile.port
    )
    return client


def test_connection(profile: ConnectionProfile, known_hosts_path: Path) -> dict:
    client = establish_connection(profile, known_hosts_path)
    try:
        transport = client.get_transport()
        remote_version = transport.remote_version if transport else ""
        return {"ok": True, "remote_version": remote_version}
    finally:
        client.close()

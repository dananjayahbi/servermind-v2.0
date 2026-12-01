"""SSH connection establishment logic."""

from __future__ import annotations

import base64
import hashlib
import logging
import socket
from pathlib import Path

import paramiko

from config.paths import get_known_hosts_path
from shared.exceptions import (
    AuthenticationError,
    HostKeyMismatchError,
    PPKLoadError,
)
from shared.models import ServerProfile
from ssh.ppk_handler import PPKHandler

logger = logging.getLogger(__name__)


class HostKeyPolicy(paramiko.MissingHostKeyPolicy):
    """
    Custom host key policy:
    - Accepts and stores new host keys on first connection.
    - Raises HostKeyMismatchError on key changes.
    """

    def __init__(self, known_hosts_path: str) -> None:
        self._path = known_hosts_path

    def missing_host_key(
        self, client: paramiko.SSHClient, hostname: str, key: paramiko.PKey
    ) -> None:
        client.get_host_keys().add(hostname, key.get_name(), key)
        try:
            client.save_host_keys(self._path)
        except OSError as exc:
            logger.warning("Could not save host key for %s: %s", hostname, exc)
        logger.info("Accepted and stored new host key for %s", hostname)


def _fingerprint(key: paramiko.PKey | None) -> str | None:
    """OpenSSH-style SHA256 fingerprint (matches `ssh-keygen -lf`)."""
    if key is None:
        return None
    digest = hashlib.sha256(key.asbytes()).digest()
    return "SHA256:" + base64.b64encode(digest).decode("ascii").rstrip("=")


def establish_connection(
    profile: ServerProfile,
    passphrase: str | None = None,
) -> paramiko.SSHClient:
    """
    Establish an authenticated SSH connection for the given profile.
    Returns a connected paramiko.SSHClient.
    Raises SSHError subclasses on failure.
    """
    known_hosts = str(get_known_hosts_path())

    client = paramiko.SSHClient()

    # ServerMind keeps its own trust store. Loading the user's OpenSSH
    # ~/.ssh/known_hosts here mixes two unrelated trust domains: an unrelated
    # client's stale entry for the same IP makes every connection fail with a
    # host-key mismatch that no ServerMind action can clear. Pinning against
    # our own store is both predictable and strictly scoped.
    #
    # paramiko's save_host_keys() re-reads the file it last loaded, so if that
    # file does not exist the first accepted key can never be persisted.
    # Later connections then have to trust whatever key the server presents.
    known_hosts_path = Path(known_hosts)
    try:
        known_hosts_path.parent.mkdir(parents=True, exist_ok=True)
        known_hosts_path.touch(exist_ok=True)
    except OSError as exc:
        logger.warning("Could not create %s: %s", known_hosts, exc)

    try:
        client.load_host_keys(known_hosts)
    except (OSError, paramiko.SSHException):
        pass  # No known_hosts file yet is acceptable

    client.set_missing_host_key_policy(HostKeyPolicy(known_hosts))

    # Determine authentication method
    pkey = None
    password = None

    if profile.auth_method == "ppk":
        if not profile.ppk_file_path:
            from shared.exceptions import PPKLoadError as _PPKLoadError
            raise _PPKLoadError("PPK auth method selected but no ppk_file_path is configured.")
        try:
            pkey = PPKHandler.load(profile.ppk_file_path, passphrase=passphrase)
        except PPKLoadError:
            raise
    else:
        # password auth
        password = profile.password or None

    # Connect
    try:
        client.connect(
            hostname=profile.hostname,
            port=profile.port,
            username=profile.username,
            pkey=pkey,
            password=password,
            timeout=profile.connection_timeout_sec,
            allow_agent=False,
            look_for_keys=False,
            banner_timeout=profile.connection_timeout_sec,
            auth_timeout=profile.connection_timeout_sec,
        )
    except paramiko.BadHostKeyException as exc:
        raise HostKeyMismatchError(
            profile.hostname,
            presented=_fingerprint(exc.key),
            stored=_fingerprint(exc.expected_key),
        ) from exc
    except paramiko.AuthenticationException as exc:
        raise AuthenticationError(
            f"Authentication failed for {profile.username}@{profile.hostname}: {exc}"
        ) from exc
    except (socket.timeout, socket.error, OSError) as exc:
        from shared.exceptions import ConnectionError as SMConnectionError
        raise SMConnectionError(
            f"Network error connecting to {profile.hostname}:{profile.port}: {exc}"
        ) from exc
    except paramiko.SSHException as exc:
        from shared.exceptions import SSHError
        raise SSHError(f"SSH error connecting to {profile.hostname}: {exc}") from exc

    logger.info(
        "SSH connection established: %s@%s:%d",
        profile.username,
        profile.hostname,
        profile.port,
    )
    return client

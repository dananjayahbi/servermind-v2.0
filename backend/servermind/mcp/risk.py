"""Command risk analysis used by explain, dry-run, and approval decisions."""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class RiskFactor:
    signal: str
    weight: int
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {"signal": self.signal, "weight": self.weight, "detail": self.detail}


@dataclass(slots=True)
class CommandRisk:
    command: str
    score: int = 0
    level: str = "low"
    read_only: bool = False
    factors: list[RiskFactor] = field(default_factory=list)
    explanation: str = ""
    safe_alternative: str | None = None
    requires_approval: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "command": self.command,
            "risk_score": self.score,
            "risk_level": self.level,
            "read_only": self.read_only,
            "factors": [factor.to_dict() for factor in self.factors],
            "explanation": self.explanation,
            "safe_alternative": self.safe_alternative,
            "requires_approval": self.requires_approval,
        }


_PATTERNS: list[tuple[str, int, str, str]] = [
    (r"\brm\s+(-[a-zA-Z]*r[a-zA-Z]*f|-[a-zA-Z]*f[a-zA-Z]*r)\b", 55, "destructive-delete", "Recursive forced delete"),
    (r"\brm\s+-rf\s+/(?:\s|$)", 55, "root-delete", "Delete from the filesystem root"),
    (r"\bmkfs(\.\w+)?\b", 50, "format", "Filesystem format"),
    (r"\bdd\s+.*\bof=", 40, "raw-write", "Raw device write"),
    (r"\bshred\b|\bwipefs\b|\btruncate\b", 30, "data-destruction", "Irreversible data destruction"),
    (r"\bmv\s+[^;&|]+\s+/(?:dev/null|tmp)\b", 25, "displace", "Move a file into a disposable path"),
    (r"\bsudo\b|\bsu\s+-|\bdoas\b", 22, "privilege", "Privilege escalation"),
    (r"\bchmod\s+777\b|\bchown\s+root\b", 18, "permissions", "Broad permission change"),
    (r"\bsystemctl\s+(stop|disable|mask|restart|kill)\b|\bservice\s+\S+\s+(stop|restart)\b", 24, "service-control", "Service disruption"),
    (r"\b(reboot|shutdown|halt|poweroff)\b", 45, "host-power", "Host power state change"),
    (r"\bkill\s+-9\b|\bpkill\b|\bkillall\b", 20, "process-kill", "Forced process termination"),
    (r"\b(curl|wget)\b[^|]*\|\s*(sudo\s+)?(ba)?sh\b", 60, "remote-exec", "Download and execute remote code"),
    (r"\biptables\b|\bufw\b|\bnft\b", 25, "firewall", "Firewall change"),
    (r"\bDROP\s+(TABLE|DATABASE)\b|\bTRUNCATE\s+TABLE\b", 40, "database-destructive", "Destructive SQL"),
    (r"\bDELETE\s+FROM\b(?!.*\bWHERE\b)", 30, "database-delete", "Delete without a WHERE clause"),
    (r"\bALTER\s+TABLE\b", 15, "database-schema", "Schema change"),
    (r"/etc/(shadow|sudoers|passwd)\b|\.env\b|id_rsa\b|\.ssh/", 20, "secret-access", "Access to sensitive credentials"),
    (r"\b(apt|apt-get|yum|dnf|pacman|pip|npm|pnpm)\s+(install|remove|purge|upgrade)\b", 12, "package-change", "Package installation or removal"),
    (r"\bcrontab\b|\bat\s+\d|\bsystemd-run\b", 12, "persistence", "Scheduled or persistent execution"),
    (r"\bdocker\s+(rm|rmi|prune|system\s+prune)\b", 25, "container-destructive", "Container or image removal"),
    (r"\bgit\s+(reset\s+--hard|clean\s+-[a-zA-Z]*f|push\s+--force)\b", 22, "vcs-destructive", "Destructive version-control operation"),
    (r">\s*/dev/sd|>\s*/dev/nvme", 45, "device-write", "Write to a block device"),
    (r"\b(tee|sed\s+-i|perl\s+-pi)\b|>>?\s*[^&]", 10, "write", "File modification"),
    (r"\b(rm|mv|cp|chmod|chown|mkdir|touch|ln)\b", 8, "filesystem-write", "Filesystem mutation"),
]

_READ_ONLY_COMMANDS = {
    "ls",
    "cat",
    "head",
    "tail",
    "grep",
    "egrep",
    "rg",
    "find",
    "stat",
    "wc",
    "ps",
    "top",
    "htop",
    "df",
    "du",
    "free",
    "uptime",
    "whoami",
    "id",
    "pwd",
    "echo",
    "printf",
    "uname",
    "hostname",
    "date",
    "which",
    "whereis",
    "file",
    "md5sum",
    "sha256sum",
    "journalctl",
    "systemctl",
    "ss",
    "netstat",
    "ip",
    "curl",
    "wget",
    "dig",
    "nslookup",
    "ping",
    "tree",
    "lsof",
}


def _first_command(command: str) -> str:
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        tokens = command.split()
    for token in tokens:
        cleaned = token.strip()
        if not cleaned or cleaned in {"sudo", "doas"}:
            continue
        if "=" in cleaned and not cleaned.startswith("/"):
            continue
        return cleaned.rsplit("/", 1)[-1]
    return ""


def analyze_command(command: str, *, approval_threshold: int = 60) -> CommandRisk:
    text = (command or "").strip()
    risk = CommandRisk(command=text)
    if not text:
        risk.explanation = "Empty command."
        risk.level = "low"
        return risk

    lowered = text.lower()
    seen: set[str] = set()
    for pattern, weight, signal, detail in _PATTERNS:
        if signal in seen:
            continue
        if re.search(pattern, lowered, re.IGNORECASE):
            seen.add(signal)
            risk.factors.append(RiskFactor(signal=signal, weight=weight, detail=detail))
            risk.score += weight

    first = _first_command(text)
    piped = "|" in text or ";" in text or "&&" in text
    read_only = first in _READ_ONLY_COMMANDS and not any(
        factor.signal in {"write", "filesystem-write", "data-destruction", "remote-exec"}
        for factor in risk.factors
    )
    if read_only and not piped:
        risk.score = min(risk.score, 10)
    risk.read_only = read_only
    risk.score = max(0, min(100, risk.score))

    if risk.score >= 85:
        risk.level = "critical"
    elif risk.score >= 60:
        risk.level = "high"
    elif risk.score >= 30:
        risk.level = "medium"
    else:
        risk.level = "low"

    risk.requires_approval = risk.score >= approval_threshold
    if not risk.factors:
        risk.explanation = (
            f"'{first or text}' looks like a routine operation with no destructive signals."
        )
    else:
        details = ", ".join(factor.detail.lower() for factor in risk.factors)
        risk.explanation = f"Detected {len(risk.factors)} risk signal(s): {details}."
        if risk.read_only:
            risk.explanation += " The primary command is normally read-only."

    if "destructive-delete" in seen or "root-delete" in seen:
        risk.safe_alternative = (
            "List the exact targets first (for example with find), verify them, then delete "
            "individually instead of using a recursive force delete."
        )
    elif "service-control" in seen:
        risk.safe_alternative = "Use the read-only status action first, then reload instead of restart."
    elif "remote-exec" in seen:
        risk.safe_alternative = "Download the script, inspect it, verify its checksum, then run it."
    elif "database-delete" in seen:
        risk.safe_alternative = "Run the same statement as a SELECT first and confirm the row count."
    return risk


def requires_approval(risk: CommandRisk, *, threshold: int = 60) -> bool:
    return risk.score >= threshold

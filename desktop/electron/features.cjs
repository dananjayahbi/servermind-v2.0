const path = require("node:path");

function parseDeepLink(rawUrl) {
  if (!rawUrl || typeof rawUrl !== "string") return "/command";
  try {
    const parsed = new URL(rawUrl);
    if (parsed.protocol !== "servermind:") return "/command";
    const route = [parsed.hostname, parsed.pathname].filter(Boolean).join("/");
    const normalized = `/${route}`.replace(/\/+/g, "/");
    return normalized === "/" ? "/command" : normalized;
  } catch {
    return "/command";
  }
}

function rolloutBucket(seed) {
  let hash = 0;
  for (let index = 0; index < seed.length; index += 1) {
    hash = (hash * 31 + seed.charCodeAt(index)) >>> 0;
  }
  return hash % 100;
}

function shouldStageUpdate(currentVersion, latestVersion, percentage = 100, clientId = "servermind") {
  if (!latestVersion || compareVersions(latestVersion, currentVersion) <= 0) return false;
  const pct = Math.max(0, Math.min(100, Number(percentage) || 0));
  if (pct >= 100) return true;
  return rolloutBucket(`${clientId}:${latestVersion}`) < pct;
}

function compareVersions(left, right) {
  const a = String(left || "0").split(".").map((part) => Number.parseInt(part, 10) || 0);
  const b = String(right || "0").split(".").map((part) => Number.parseInt(part, 10) || 0);
  const length = Math.max(a.length, b.length);
  for (let index = 0; index < length; index += 1) {
    const difference = (a[index] || 0) - (b[index] || 0);
    if (difference !== 0) return difference;
  }
  return 0;
}

function portableDataDir(executablePath, isPortable) {
  if (!isPortable) return null;
  return path.join(path.dirname(executablePath), "ServerMind-data");
}

function normalizeRemoteUrl(value) {
  const raw = String(value || "").trim().replace(/\/$/, "");
  if (!raw) return "";
  try {
    const parsed = new URL(raw);
    if (!["http:", "https:"].includes(parsed.protocol)) return "";
    return parsed.toString().replace(/\/$/, "");
  } catch {
    return "";
  }
}

const RESTART_BACKOFF_MS = [2000, 5000, 10000];

function restartDelay(attempt) {
  const index = Number(attempt);
  if (!Number.isInteger(index) || index < 0 || index >= RESTART_BACKOFF_MS.length) {
    return null;
  }
  return RESTART_BACKOFF_MS[index];
}

module.exports = {
  compareVersions,
  normalizeRemoteUrl,
  parseDeepLink,
  portableDataDir,
  restartDelay,
  rolloutBucket,
  shouldStageUpdate,
};

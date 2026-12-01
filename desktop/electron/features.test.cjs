const assert = require("node:assert/strict");
const {
  compareVersions,
  normalizeRemoteUrl,
  parseDeepLink,
  portableDataDir,
  restartDelay,
  shouldStageUpdate,
} = require("./features.cjs");

assert.equal(parseDeepLink("servermind://servers/abc"), "/servers/abc");
assert.equal(parseDeepLink("servermind://deployments?release=r1"), "/deployments");
assert.equal(parseDeepLink("https://example.com"), "/command");
assert.equal(compareVersions("2.1.0", "2.0.9"), 1);
assert.equal(compareVersions("2.0.0", "2.0.0"), 0);
assert.equal(shouldStageUpdate("2.0.0", "2.1.0", 100, "a"), true);
assert.equal(shouldStageUpdate("2.0.0", "2.0.0", 100, "a"), false);
assert.equal(shouldStageUpdate("2.0.0", "2.1.0", 0, "a"), false);
assert.equal(normalizeRemoteUrl("https://servermind.example/"), "https://servermind.example");
assert.equal(normalizeRemoteUrl("file:///etc/passwd"), "");
assert.ok(portableDataDir("C:/Apps/ServerMind.exe", true).endsWith("ServerMind-data"));
assert.equal(portableDataDir("C:/Apps/ServerMind.exe", false), null);
assert.equal(restartDelay(0), 2000);
assert.equal(restartDelay(2), 10000);
assert.equal(restartDelay(3), null);
assert.equal(restartDelay(-1), null);
console.log("desktop feature checks passed");

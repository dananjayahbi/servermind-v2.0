import { AgentClient } from "@servermind/sdk";

const apiKey = process.env.SERVERMIND_AGENT_KEY;
if (!apiKey) throw new Error("Set SERVERMIND_AGENT_KEY");
const server = process.env.SERVERMIND_SERVER ?? "sandbox-1";

const agent = new AgentClient(apiKey, {
  baseUrl: process.env.SERVERMIND_URL ?? "http://127.0.0.1:47831",
});

const capabilities = await agent.capabilities();
console.log(`agent=${(capabilities.agent as { name?: string })?.name}`);

const lease = await agent.claimServer(server, 300);
const leaseId = String(lease.id);
try {
  const result = await agent.executeCommand(leaseId, "uname -a");
  console.log(result.output ?? result);
} finally {
  await agent.releaseLease(leaseId);
  console.log(`released ${leaseId}`);
}

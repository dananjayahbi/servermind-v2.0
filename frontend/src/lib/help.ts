export type HelpIconName =
  | "compass"
  | "server"
  | "shield"
  | "terminal"
  | "git"
  | "rocket"
  | "radar"
  | "database"
  | "gauge"
  | "boxes"
  | "dashboard"
  | "command"
  | "files"
  | "runbooks"
  | "compare"
  | "views"
  | "fleet"
  | "sessions"
  | "leases"
  | "access"
  | "approvals"
  | "agents"
  | "tiles"
  | "workflow"
  | "builder"
  | "play"
  | "parallel"
  | "automation"
  | "deploy"
  | "brain"
  | "analytics"
  | "observability"
  | "logs"
  | "connect"
  | "data"
  | "code"
  | "integrations"
  | "collab"
  | "scale"
  | "reliability"
  | "ecosystem"
  | "docs"
  | "settings"
  | "help"
  | "share"
  | "sparkles";

export type HelpAccent = "coral" | "teal" | "mint" | "amber" | "violet" | "sky";

export type HelpStep = {
  title: string;
  body: string;
  href?: string;
  linkLabel?: string;
};

export type HelpLesson = {
  id: string;
  title: string;
  tagline: string;
  minutes: number;
  level: "Foundation" | "Core" | "Advanced";
  page?: string;
  pageLabel?: string;
  keywords: string;
  why: string;
  steps: HelpStep[];
  success: string[];
  tips?: string[];
  doc?: string;
};

export type HelpLessonEntry = HelpLesson & {
  chapterId: string;
  chapterTitle: string;
  chapterIndex: number;
  chapterIcon: HelpIconName;
  chapterAccent: HelpAccent;
  order: number;
  total: number;
};

export type HelpChapter = {
  id: string;
  index: number;
  title: string;
  subtitle: string;
  icon: HelpIconName;
  accent: HelpAccent;
  outcome: string;
  lessons: HelpLesson[];
};

export type HelpPageGuide = {
  href: string;
  label: string;
  group: "Control" | "Operate" | "System" | "Learn";
  icon: HelpIconName;
  summary: string;
  useWhen: string;
  steps: string[];
  keywords: string;
};

export type HelpPlaybook = {
  id: string;
  title: string;
  tagline: string;
  minutes: number;
  icon: HelpIconName;
  accent: HelpAccent;
  outcome: string;
  steps: HelpStep[];
};

export const HELP_CHAPTERS: HelpChapter[] = [
  {
    id: "start",
    index: 1,
    title: "Start here",
    subtitle: "The mental model and the room you are standing in.",
    icon: "compass",
    accent: "coral",
    outcome: "Understand how profiles, published servers, and leases fit together.",
    lessons: [
      {
        id: "how-it-works",
        title: "How ServerMind thinks",
        tagline: "Three words unlock the whole product: profile, publish, lease.",
        minutes: 4,
        level: "Foundation",
        page: "/command",
        pageLabel: "Command center",
        keywords: "mental model profile publish lease audit ssh agent operator basics",
        why: "ServerMind is a control plane, not a remote desktop. It sits between people, AI agents, and your machines: it owns the SSH connections, hands out temporary permission, and records everything. Once you know three words - profile, published server, and lease - every screen makes sense.",
        steps: [
          {
            title: "A profile is a private door",
            body: "Host, user, and credentials live only in your local data directory. Secrets are encrypted with a key that never leaves this machine. Profiles belong to you; agents never see them.",
            href: "/servers",
            linkLabel: "Open Servers",
          },
          {
            title: "Publishing is the only way in",
            body: "Publishing opens a managed SSH connection and puts the server on the agent board. Agents can request access to a published server, but they can never publish one themselves.",
          },
          {
            title: "A lease is the permission slip",
            body: "Agents and operators work through time-boxed leases. An exclusive lease gives one writer; a shared read lease lets observers watch. Every command, file write, and deployment must present a valid lease.",
            href: "/leases",
            linkLabel: "See leases",
          },
          {
            title: "The audit chain remembers",
            body: "Connections, commands, keys, approvals, and releases append to a SHA-256 hash chain. If a row is changed, verification fails - so 'what happened?' always has a checkable answer.",
            href: "/logs",
            linkLabel: "Open Audit log",
          },
        ],
        success: [
          "You can explain the difference between a profile, a published server, and a lease.",
          "You know that only the operator publishes servers.",
          "You know that the Audit log is the source of truth for past actions.",
        ],
        tips: [
          "Confused by a single screen? The ? button in the topbar opens contextual help for that page. This learning path explains how the pages fit together.",
          "No lab machine yet? Ecosystem can start a loopback-only demo fleet you can safely practise on.",
        ],
        doc: "ARCHITECTURE",
      },
      {
        id: "console-tour",
        title: "A tour of the console",
        tagline: "Find anything in three moves: sidebar, search, command palette.",
        minutes: 4,
        level: "Foundation",
        page: "/dashboard",
        pageLabel: "Overview",
        keywords: "sidebar topbar navigation command palette shortcuts search groups control operate system",
        why: "The console is deliberately quiet. Navigation is grouped by the job you are doing, not by database table. Learning the three navigation layers - sidebar, topbar, palette - removes almost all friction.",
        steps: [
          {
            title: "Control is about permission and inventory",
            body: "Command center, Overview, Servers, Files, Runbooks, Compare, Saved views, Fleet, Sessions, Leases, Access, Approvals, and Agents live here. This is where you decide who may touch what.",
          },
          {
            title: "Operate is about doing the work",
            body: "Terminal, Workflows, Deployments, Automation, Intelligence, Analytics, Observability, and the Audit log live here. This is where changes actually happen and evidence is produced.",
          },
          {
            title: "System is about the plane itself",
            body: "MCP setup, Data, Developers, Integrations, Collaboration, Scale, Reliability, Ecosystem, Docs, and Settings. Use it to connect clients, protect data, and extend the system.",
          },
          {
            title: "Search from anywhere",
            body: "Press Ctrl/Cmd+K (or /) to search actions, servers, releases, and runs. Press ? for shortcuts. Press g then a letter to jump: d overview, c command center, s servers, l leases, w workflows, p deployments, t terminal.",
          },
        ],
        success: [
          "You can reach Servers, Leases, and Settings without hunting.",
          "Ctrl/Cmd+K opens the command palette and finds a published server.",
          "The topbar tells you whether the live event stream is Live, Syncing, or Offline.",
        ],
        tips: [
          "The topbar help button is contextual: it explains the page you are on, and links to this full guide.",
          "The bell collects access requests that still need your decision.",
        ],
        doc: "UX",
      },
      {
        id: "make-it-yours",
        title: "Make the console yours",
        tagline: "Density, motion, palette, language, onboarding, offline.",
        minutes: 3,
        level: "Foundation",
        page: "/settings",
        pageLabel: "Settings",
        keywords: "preferences density compact motion reduced palette language arabic onboarding pwa offline notifications",
        why: "Preferences are stored per browser, not on a server. They are safe to experiment with and easy to reset. Setting them up once makes long sessions much more comfortable.",
        steps: [
          {
            title: "Open Preferences in the topbar",
            body: "Choose comfortable or compact density, full or reduced motion, and one of the three light palettes (warm, cool, sage). The interface stays light by design.",
          },
          {
            title: "Pick your language",
            body: "English, Spanish, and Arabic are available. Arabic switches the layout to right-to-left. Technical names such as lease and agent stay recognisable.",
          },
          {
            title: "Finish the first-run wizard",
            body: "If the onboarding wizard is still open, it walks through profile, publish, agent key, and MCP client. You can skip it and return at any time; this Help page covers the same ground in more depth.",
          },
          {
            title: "Install it and go offline",
            body: "The console is installable as a standalone app and caches its shell. When the backend is unreachable it shows an offline page. API and MCP traffic is never cached.",
          },
        ],
        success: [
          "You can find Preferences and change motion without leaving the current screen.",
          "The interface no longer fights your reading speed or your motion sensitivity.",
        ],
        tips: [
          "Reduced motion is honoured even if you change it in the operating system - both paths are respected.",
          "Every preference is local. Clearing site data resets them but does not touch your servers or leases.",
        ],
        doc: "ACCESSIBILITY",
      },
    ],
  },
  {
    id: "first-server",
    index: 2,
    title: "Your first server",
    subtitle: "From credentials to a first audited command.",
    icon: "server",
    accent: "teal",
    outcome: "Publish one server, create one agent key, and complete one leased command.",
    lessons: [
      {
        id: "create-profile",
        title: "Create a server profile",
        tagline: "Store credentials once, encrypted, and prove the connection works.",
        minutes: 5,
        level: "Core",
        page: "/servers",
        pageLabel: "Servers",
        keywords: "profile credentials ssh host port user key ppk password test connection host key",
        why: "A profile is the only place raw credentials exist. ServerMind encrypts them at rest and never returns them from the API. Getting this right first means every later step is safe by default.",
        steps: [
          {
            title: "Start a new profile",
            body: "Open Servers and press New profile. Give it a display name you will recognise, then enter the hostname or IP, port (22 by default), and username.",
            href: "/servers?new=1",
            linkLabel: "New profile",
          },
          {
            title: "Choose exactly one auth method",
            body: "Select Private key and point to a PPK or OpenSSH key file, or select Password. Add a passphrase or sudo password only if your host needs one. Paths are read by the backend on this machine.",
          },
          {
            title: "Tune the connection policy only if needed",
            body: "Keepalive, heartbeat, timeout, reconnect delay, and max reconnect attempts have sensible defaults. Use a longer timeout for high-latency links, and leave max attempts blank for unlimited retries.",
          },
          {
            title: "Test before you save",
            body: "Use Test connection from the profile menu. A success message shows the remote SSH version. A failure is specific enough to fix: bad key, refused port, timeout, or host key mismatch.",
          },
        ],
        success: [
          "The profile appears in the Servers grid with a connection state.",
          "Test connection succeeds and reports the remote version.",
          "No secret is visible in the API response or the browser.",
        ],
        tips: [
          "Start with a lab or loopback host. Never paste production credentials into a demo environment.",
          "If the host key is unknown, confirm the fingerprint out of band before trusting it. The trust decision is recorded.",
        ],
        doc: "SECURITY",
      },
      {
        id: "publish-server",
        title: "Publish it to agents",
        tagline: "Exposure is a deliberate operator action, never an agent side effect.",
        minutes: 3,
        level: "Core",
        page: "/servers",
        pageLabel: "Servers",
        keywords: "publish alias auto start exposure agent board live connection unpublish offline",
        why: "Publishing is the boundary between 'a credential I keep' and 'a server agents may request'. It creates the live SSH transport and the agent-facing record, with no credential exposure.",
        steps: [
          {
            title: "Press Publish to agents",
            body: "Open the profile menu or the card button and choose Publish to agents. Pick the profile, then set an alias. The alias is what agents see; the real hostname can stay private.",
          },
          {
            title: "Set auto-start",
            body: "Leave Auto-start on so the server reconnects after a backend restart. Leases still expire on restart, so agents must claim again - that is intentional.",
          },
          {
            title: "Confirm the live connection",
            body: "The card switches to Published and the server appears on the Overview exposure board and in Sessions. If the connection fails, the card shows the last error.",
            href: "/dashboard",
            linkLabel: "Check the board",
          },
          {
            title: "Know how to withdraw it",
            body: "Unpublish closes the agent-facing record and the connection. Any active lease ends. The profile and its credentials stay intact for later use.",
          },
        ],
        success: [
          "The server is listed as published with an alias.",
          "A CONNECTED transport appears in Sessions.",
          "You can explain why unpublishing ends active agent access.",
        ],
        tips: [
          "Keep aliases stable and boring: production-web, staging-db, lab-edge. Agents and audit entries reference them.",
          "Publishing is not the same as granting access. An agent still needs a lease.",
        ],
        doc: "ARCHITECTURE",
      },
      {
        id: "create-agent",
        title: "Create your first agent key",
        tagline: "A named identity with scopes, limits, and an expiry.",
        minutes: 4,
        level: "Core",
        page: "/agents",
        pageLabel: "Agents",
        keywords: "agent key api key scopes role profile observer operator deployer incident expiry approval mode concurrency",
        why: "Agents are not anonymous scripts. Each one gets a named key with a role, scopes, concurrency limits, and optionally an expiry. Revoking one agent never affects another.",
        steps: [
          {
            title: "Press Create an agent key",
            body: "Give it a name that identifies the client and machine, for example opencode-laptop. Add a description so future-you knows what it was for.",
            href: "/agents?new=1",
            linkLabel: "Create agent key",
          },
          {
            title: "Pick a role profile",
            body: "Observer is read-only. Operator is the default working profile. Deployer adds files, commands, and services. Incident responder focuses on diagnosis and stabilisation. Custom lets you choose individual scopes.",
          },
          {
            title: "Set limits before you need them",
            body: "An expiry (90 days is a good default), approval mode, concurrent calls, output budget, max active leases, and max queued work are all enforced by the plane.",
          },
          {
            title: "Copy the key once",
            body: "The API key is shown exactly once. Store it in your MCP client configuration or a password manager. ServerMind keeps only a hash and an 8-character prefix.",
          },
        ],
        success: [
          "The agent appears in the Agents list with its role and expiry.",
          "You stored the key somewhere safe before closing the dialog.",
          "You know where Rotate and Revoke live.",
        ],
        tips: [
          "One key per client and machine. Sharing a key blurs audit attribution and lease isolation.",
          "Use review mode for risky commands on production. Auto-approval belongs on disposable lab hosts.",
        ],
        doc: "SECURITY",
      },
      {
        id: "connect-agent",
        title: "Connect an AI client over MCP",
        tagline: "One endpoint, many clients, a snippet for each.",
        minutes: 4,
        level: "Core",
        page: "/connect",
        pageLabel: "MCP setup",
        keywords: "mcp opencode claude code cursor vs code copilot claude desktop stdio streamable http config snippet bearer",
        why: "ServerMind speaks the Model Context Protocol. Connecting a client gives its model a small, auditable set of tools - it still cannot act without a lease. The gateway is stateless, so many agents can connect at once.",
        steps: [
          {
            title: "Choose your client",
            body: "Open MCP setup and select OpenCode, Claude Code, Cursor, VS Code/Copilot, Claude Desktop, or a generic Streamable HTTP client. Each tab shows the exact file and snippet.",
          },
          {
            title: "Paste your agent key",
            body: "Put the key from the previous lesson into the Agent API key field. The snippet re-renders with the key and the correct endpoint. The key stays in this tab and is not saved by the console.",
            href: "/connect",
            linkLabel: "Open MCP setup",
          },
          {
            title: "Copy the configuration",
            body: "Use Copy config, paste it into the client's MCP configuration, and restart the client. The HTTP endpoint is http://127.0.0.1:47831/mcp; a stdio bridge is available for clients that cannot speak HTTP.",
          },
          {
            title: "Verify with a read-only call",
            body: "Ask the client to call list_servers. A successful response proves the key, the endpoint, and the tool catalogue are wired correctly. No lease is needed for listing.",
          },
        ],
        success: [
          "The client lists ServerMind tools.",
          "list_servers returns your published server aliases.",
          "A bad key produces an authentication error, not a silent failure.",
        ],
        tips: [
          "If a client supports both, prefer Streamable HTTP: it is stateless and survives client restarts.",
          "Never put a key in a shared repository or a screenshot. Rotate immediately if one leaks.",
        ],
        doc: "MCP_INTEGRATION",
      },
      {
        id: "first-lease",
        title: "Your first lease and command",
        tagline: "List, request, claim, act, release. In that order.",
        minutes: 5,
        level: "Core",
        page: "/leases",
        pageLabel: "Leases",
        keywords: "first lease claim_server run_command list_servers request access lease id ttl release exclusive wait queue",
        why: "This is the core loop every agent repeats. Seeing it once end to end makes workflow, deployment, and approval behaviour predictable.",
        steps: [
          {
            title: "List what is available",
            body: "Call list_servers. You see published aliases, not hostnames or credentials. If the server advertises a restricted policy, call request_access with a reason and wait for operator approval.",
          },
          {
            title: "Claim an exclusive lease",
            body: "Call claim_server with the alias, mode EXCLUSIVE, and a TTL. If the server is busy, pass wait=true to join the fair queue, or receive a conflict and try later.",
          },
          {
            title: "Act with the lease id",
            body: "Pass the returned lease_id to run_command, file operations, or deployment calls. Commands without a valid lease are rejected, even for an operator-scoped key.",
            href: "/leases",
            linkLabel: "Watch it in Leases",
          },
          {
            title: "Release or let it expire",
            body: "Call release_lease when done. If the agent dies, the lease is reclaimed after the configured dead-agent window. Every claim, command, and release is audited.",
          },
        ],
        success: [
          "A lease row appears with mode EXCLUSIVE, an owner, and a countdown.",
          "The command output returns with the lease's correlation id.",
          "Releasing the lease frees the server for the next agent immediately.",
        ],
        tips: [
          "Keep TTLs short and renew while working. Long leases block other agents for no reason.",
          "Use a shared read lease when you only need to observe; it does not block writers.",
        ],
        doc: "ARCHITECTURE",
      },
    ],
  },
  {
    id: "leases",
    index: 3,
    title: "Leases and safety",
    subtitle: "Exclusive writing, fair queuing, and human approval.",
    icon: "shield",
    accent: "amber",
    outcome: "Choose the right lease mode and know exactly when a human must decide.",
    lessons: [
      {
        id: "lease-modes",
        title: "Exclusive vs shared read",
        tagline: "One writer by default. Many observers when it is safe.",
        minutes: 4,
        level: "Core",
        page: "/leases",
        pageLabel: "Leases",
        keywords: "exclusive shared read mode capabilities commands files deploy terminal observe ttl renew release revoke",
        why: "Concurrent writers on one host are how outages happen. The lease invariant is simple: at most one active EXCLUSIVE lease per server, and any number of SHARED_READ leases. Everything else follows from that rule.",
        steps: [
          {
            title: "Choose the mode from the work",
            body: "Use EXCLUSIVE for commands that mutate, deploys, restarts, and file writes. Use SHARED_READ for inspection, metrics, logs, and read-only file access.",
          },
          {
            title: "Ask only for the capabilities you need",
            body: "Leases carry commands, files, deploy, terminal, and observe capabilities. A narrower lease is easier to approve and safer if a key leaks.",
          },
          {
            title: "Renew while working, release when done",
            body: "Renew before the TTL expires. Release explicitly so the queue moves. If the agent disappears, dead-agent reclaim protects the server after the configured window.",
            href: "/settings",
            linkLabel: "Lease policy settings",
          },
          {
            title: "Operators can always intervene",
            body: "From Leases you can revoke, hand off, or inspect any active lease. Revocation is immediate for new work; an in-flight remote command may still finish.",
          },
        ],
        success: [
          "You can predict whether a claim will conflict before you make it.",
          "You know which capability set your normal work actually needs.",
          "You know how to revoke a lease during an incident.",
        ],
        tips: [
          "If two agents must cooperate, hand off the lease instead of sharing the same key.",
          "A shared read lease does not grant command execution, even for read-only commands.",
        ],
        doc: "SECURITY",
      },
      {
        id: "lease-queue",
        title: "Queues, reservations, and pools",
        tagline: "Waiting should be fair, visible, and schedulable.",
        minutes: 5,
        level: "Core",
        page: "/leases",
        pageLabel: "Leases",
        keywords: "queue priority fair share reservations windows pools preemption handoff wait ttl analytics",
        why: "A control plane is most valuable when the host is busy. Instead of agents retrying in a loop, ServerMind makes waiting explicit and ordered, and lets you reserve capacity in advance.",
        steps: [
          {
            title: "Join the queue with wait=true",
            body: "A claim on a busy server returns a conflict. Passing wait=true places the agent in the queue, ordered by priority, then recent grant count, then arrival time.",
          },
          {
            title: "Reserve a window for planned work",
            body: "Create a reservation for a maintenance window. When it starts, the lease activates and can preempt lower-priority work. New claims are blocked before the window by the reservation lead time.",
            href: "/leases",
            linkLabel: "Open Leases",
          },
          {
            title: "Group identical hosts into a pool",
            body: "A pool is one unit of capacity. An agent claims the pool and ServerMind chooses an eligible member, which is useful for fleets of interchangeable web nodes.",
          },
          {
            title: "Hand off instead of duplicating",
            body: "To pass work to another agent, hand off the active lease. The old owner's tunnels close immediately and the new owner continues with a clean audit trail.",
          },
        ],
        success: [
          "A waiting agent appears in the Queue tab with its position and estimate.",
          "A reservation activates at the scheduled time and preempts lower priority work.",
          "A pool claim lands on exactly one member.",
        ],
        tips: [
          "Priority is a tool, not a habit. Fair share exists so one agent cannot monopolise a host.",
          "Check Lease analytics for hold time and wait time before changing policy.",
        ],
        doc: "ARCHITECTURE",
      },
      {
        id: "approvals-safety",
        title: "Approvals, safe hours, and break-glass",
        tagline: "Humans decide the risky things. The plane enforces the decision.",
        minutes: 6,
        level: "Core",
        page: "/approvals",
        pageLabel: "Approvals",
        keywords: "access request approve reject risky command risk score quorum break glass justification safe hours blackout quotas approval mode",
        why: "Autonomy is useful until it is not. ServerMind separates routine work from decisions that deserve a human: access to a server, a risky command, a break-glass lease, and a production deployment.",
        steps: [
          {
            title: "Approve access, not credentials",
            body: "When an agent calls request_access, the request lands in Access with the reason. Approving creates an alias and grants the ability to claim; the agent still never sees the profile credentials.",
            href: "/access",
            linkLabel: "Open Access",
          },
          {
            title: "Review risky commands by exact content",
            body: "In review mode, a risky command pauses in Approvals with its exact command, args, risk score, and remediation. Approvals are single-use and bound to the agent and exact command.",
          },
          {
            title: "Use safe hours deliberately",
            body: "Safe hours and blackout windows are disabled until you configure a window. Quotas are unlimited by default (zero means unlimited). Both are opt-in, so nothing changes silently.",
            href: "/settings",
            linkLabel: "Scheduling settings",
          },
          {
            title: "Reserve break-glass for the real thing",
            body: "Break-glass needs a 20+ character justification, has a capped TTL, and is always audited. Use it to restore service, then write down what happened.",
          },
        ],
        success: [
          "You can tell the difference between an access request and a lease claim.",
          "You know where a risky command waits and what evidence it carries.",
          "You can explain why break-glass is audited even when it is justified.",
        ],
        tips: [
          "A quorum approval needs distinct operators. Duplicate votes by the same operator are idempotent, not extra weight.",
          "Automatic approval is a deliberate choice per agent key. Never enable it globally just to reduce clicks.",
        ],
        doc: "SECURITY",
      },
    ],
  },
  {
    id: "daily-work",
    index: 4,
    title: "Daily operations",
    subtitle: "The screens you will open every day.",
    icon: "terminal",
    accent: "sky",
    outcome: "Run a session, edit a file, execute a runbook, and compare two hosts.",
    lessons: [
      {
        id: "command-dashboard",
        title: "Command center and Overview",
        tagline: "Start from intent, then watch the plane breathe.",
        minutes: 4,
        level: "Core",
        page: "/command",
        pageLabel: "Command center",
        keywords: "command center overview dashboard widgets kpi exposure board access requests live connections activity pressure notifications",
        why: "The Command center is the front door for doing; the Overview is the front door for knowing. Both are composed from the same live data, so they never disagree.",
        steps: [
          {
            title: "Start from an intent",
            body: "Command center offers claim a server, run automation, ship a release, or connect an agent. Widgets such as key signals, activity heatmap, active leases, release timeline, and fleet topology can be toggled from the top-right menu.",
          },
          {
            title: "Read the Overview in one pass",
            body: "The exposure board shows published servers and their lease state. Below it: access requests, live connections, recent activity, server pressure, and command volume.",
            href: "/dashboard",
            linkLabel: "Open Overview",
          },
          {
            title: "Clear decisions from the bell",
            body: "Unread access requests appear in the notification center. Acknowledge them after acting; acknowledgement is per browser and does not change server state.",
          },
          {
            title: "Use saved views for repeat questions",
            body: "If you check the same filter every morning, save it as a view instead of rebuilding it. Views are stored server-side and survive restarts.",
            href: "/views",
            linkLabel: "Saved views",
          },
        ],
        success: [
          "You can name which server is under pressure without opening Servers.",
          "You can reach the pending access decision in two clicks.",
          "Your dashboard shows the widgets you actually use.",
        ],
        tips: [
          "A quiet board is a valid result. Empty states explain the next action rather than pretending there is data.",
          "If the backend is unreachable, the Overview says so directly instead of showing stale numbers.",
        ],
        doc: "UX",
      },
      {
        id: "sessions-terminal",
        title: "Sessions and the terminal",
        tagline: "A real PTY, clearly separated from agent execution.",
        minutes: 4,
        level: "Core",
        page: "/terminal",
        pageLabel: "Terminal",
        keywords: "sessions connection transport keepalive reconnect tunnels terminal pty tiles layouts parallel",
        why: "Not every task should be automated. Sometimes you need to look at a prompt. ServerMind gives you a first-class PTY without weakening the agent boundary.",
        steps: [
          {
            title: "Find the transport",
            body: "Sessions lists every live SSH transport, its keep-alive health, and any tunnels. Published servers appear here after publishing; workflow connections can also create transports.",
            href: "/sessions",
            linkLabel: "Open Sessions",
          },
          {
            title: "Open a terminal",
            body: "Pick a connected session and open Terminal. This is a live PTY, separate from agent command execution. Agent commands still require leases; your shell does not consume an agent lease.",
            href: "/terminal",
            linkLabel: "Open Terminal",
          },
          {
            title: "Work in tiles when context matters",
            body: "Tiled terminal runs one or two columns of full PTYs, each with its own connection. Name and save a layout locally for the next incident.",
            href: "/terminal/tiles",
            linkLabel: "Tiled terminal",
          },
          {
            title: "Create tunnels without a second tool",
            body: "From Sessions, forward a local port through a connected transport to a remote endpoint. Tunnels close with the transport; revoke or disconnect to clean up.",
          },
        ],
        success: [
          "You can tell an agent command apart from a terminal command.",
          "A tile layout survives a page reload.",
          "A tunnel forwards to the expected remote port and closes cleanly.",
        ],
        tips: [
          "If a published server drops, reconnect from Sessions instead of republishing it.",
          "Disconnecting a transport ends attached shells and tunnels. Agents lose their lease access immediately.",
        ],
        doc: "UX",
      },
      {
        id: "files-runbooks",
        title: "Files and runbooks",
        tagline: "Edit with a diff, execute with typed inputs.",
        minutes: 5,
        level: "Core",
        page: "/files",
        pageLabel: "Files",
        keywords: "files browser editor unified diff upload audited writes runbooks placeholders procedure inputs execute output",
        why: "Two daily jobs deserve guardrails: changing a remote file, and running a known procedure. Both should leave evidence and ask for the values that vary.",
        steps: [
          {
            title: "Browse and open a file",
            body: "Files is a master-detail browser. Pick a connected session, navigate, and open a text file. The editor loads the current content and shows the path before you touch it.",
            href: "/files",
            linkLabel: "Open Files",
          },
          {
            title: "Review the unified diff before saving",
            body: "Edits render as a unified diff. Saving writes through the audited path and records the actor and session. Uploads are bounded by the configured upload roots and size limits.",
          },
          {
            title: "Turn a procedure into a runbook",
            body: "Runbooks use typed {{placeholder}} inputs. Define the procedure once, then fill the values at run time. Execution stays on the selected connected session and the output is kept.",
            href: "/runbooks",
            linkLabel: "Open Runbooks",
          },
          {
            title: "Keep dangerous details explicit",
            body: "Put the risky command in the runbook, not in an agent prompt. Typed inputs make the variable parts visible in the audit entry.",
          },
        ],
        success: [
          "A file save shows a diff first and appears in the audit log.",
          "A runbook asks only for its declared placeholders.",
          "You can reproduce the runbook output from its recorded result.",
        ],
        tips: [
          "Do not paste secrets into a runbook. Use workflow secrets for values that must stay hidden.",
          "If a path is outside the configured roots, ServerMind refuses it. That is a feature, not a bug.",
        ],
        doc: "UX",
      },
      {
        id: "compare-views",
        title: "Compare and saved views",
        tagline: "See differences, then keep the lens that found them.",
        minutes: 3,
        level: "Core",
        page: "/compare",
        pageLabel: "Compare",
        keywords: "compare diff side by side servers releases changed fields saved views filters pin run server-side",
        why: "Drift usually hides in a difference you did not think to check. Compare makes the difference explicit, and views make the check repeatable.",
        steps: [
          {
            title: "Compare two servers",
            body: "Choose two profiles to see connection policy, credentials metadata, environment, tags, and lease class side by side. Changed fields are highlighted; missing values stay visible.",
            href: "/compare",
            linkLabel: "Open Compare",
          },
          {
            title: "Compare two releases",
            body: "The same surface works for releases: files, migrations, dependencies, and environment keys between builds. Use it before promoting a release.",
          },
          {
            title: "Save the question, not the answer",
            body: "Views store a filter set server-side. Pin the ones you use daily, run them from anywhere, and inspect the result without rebuilding the query.",
            href: "/views",
            linkLabel: "Open Saved views",
          },
        ],
        success: [
          "A drift or release difference is visible without opening two tabs.",
          "A saved view reopens with the same filters after a restart.",
        ],
        tips: [
          "A view is not a permission boundary. It filters what you can already see.",
          "Name views after the question: 'prod web drift', not 'view 3'.",
        ],
        doc: "UX",
      },
    ],
  },
  {
    id: "automation",
    index: 5,
    title: "Workflow automation",
    subtitle: "Repeatable work, with gates where it matters.",
    icon: "git",
    accent: "violet",
    outcome: "Build, run, and debug a workflow before deploying it.",
    lessons: [
      {
        id: "build-workflow",
        title: "Build your first workflow",
        tagline: "A graph of small, inspectable steps beats a giant script.",
        minutes: 7,
        level: "Core",
        page: "/workflows",
        pageLabel: "Workflows",
        keywords: "workflow builder nodes edges dag variables validate templates command upload condition approval parallel",
        why: "Workflows make operational work repeatable without hiding it. Each node is a small step with typed inputs, and the graph shows what runs before what.",
        steps: [
          {
            title: "Start from a template or a blank graph",
            body: "Open Workflows and press New workflow, or install a template from the gallery. Templates become editable copies; the originals stay untouched.",
            href: "/workflows",
            linkLabel: "Open Workflows",
          },
          {
            title: "Add nodes, then connect them",
            body: "Use command, upload, condition, approval, wait, and integration nodes. Edges define order. Conditional edges choose a branch; parallel branches run where the graph allows it.",
          },
          {
            title: "Declare inputs and variables",
            body: "Promote values that change into variables. Downstream nodes reference them instead of hard-coding. Secrets use {{secret.NAME}} and are never stored in the graph.",
          },
          {
            title: "Validate before you save",
            body: "Validation catches missing connections, unknown variables, and unreachable nodes. Fix those before the first run; a valid graph is also easier to review.",
          },
        ],
        success: [
          "The graph validates without errors.",
          "Every variable is defined before use.",
          "You can point to the exact node that performs the risky action.",
        ],
        tips: [
          "Prefer two clear nodes over one clever node.",
          "Keep the blast radius small: one host or one group per workflow unless the graph is designed for fan-out.",
        ],
        doc: "ARCHITECTURE",
      },
      {
        id: "run-workflow",
        title: "Run, pause, and debug a workflow",
        tagline: "Dry-run first. Then watch every node tell its story.",
        minutes: 5,
        level: "Core",
        page: "/workflows/run",
        pageLabel: "Run a workflow",
        keywords: "run workflow dry run mock validate execute logs retries timeouts checkpoints resume replay approvals output",
        why: "A failed automation should explain itself. The runner records per-node status, output, timing, and errors, so recovery is a decision rather than a guess.",
        steps: [
          {
            title: "Choose the workflow and target",
            body: "Open Run a workflow, pick the graph, and choose a published server or workflow connection. Inputs come from the declared contract, not a free-form text box.",
            href: "/workflows/run",
            linkLabel: "Open runner",
          },
          {
            title: "Dry-run when the graph is new",
            body: "Dry-run mocks the side effects and walks the graph. Use it to prove branches and variable mappings before touching a real host.",
          },
          {
            title: "Run and follow the live log",
            body: "Each node reports running, succeeded, failed, or skipped. Retries and timeouts are per node. Approval nodes pause the run until a human decides.",
          },
          {
            title: "Resume from a checkpoint, or replay",
            body: "Failed runs can resume from the last checkpoint instead of repeating safe work. Replay reuses recorded node outputs with side effects disabled, which is ideal for debugging.",
            href: "/workflows/automation",
            linkLabel: "Replay & diff",
          },
        ],
        success: [
          "A dry-run completes without touching the remote host.",
          "A failure names the node, the error, and the attempted action.",
          "A resumed run skips already-completed nodes.",
        ],
        tips: [
          "If a run is waiting on approval, the decision appears in Approvals and in the workflow automation page.",
          "Execution diff is the fastest way to see what changed between a good run and a bad one.",
        ],
        doc: "ARCHITECTURE",
      },
      {
        id: "workflow-triggers",
        title: "Triggers, versions, and secrets",
        tagline: "Make automation start itself, deterministically.",
        minutes: 5,
        level: "Advanced",
        page: "/workflows/automation",
        pageLabel: "Automation",
        keywords: "trigger webhook cron git file mcp cli versions publish draft contract approvals secrets snippets replay diff parallel",
        why: "A workflow that only runs by hand is a procedure, not automation. Triggers add entry points; versions make runs reproducible; secrets keep credentials out of the graph.",
        steps: [
          {
            title: "Add a trigger",
            body: "Automation supports webhook, cron, git, file, MCP, and CLI entry points. A webhook trigger generates a secret token. Copy it once and treat it like a password.",
          },
          {
            title: "Publish a version before relying on it",
            body: "Runs can pin a published version for deterministic execution. Publishing freezes the current draft; later edits do not silently change scheduled work.",
            href: "/workflows/automation",
            linkLabel: "Open Automation",
          },
          {
            title: "Store secrets as secrets",
            body: "Add values under Workflow secrets and reference them as {{secret.NAME}}. Values are encrypted at rest and never returned. HTTP auth profiles keep headers out of the graph too.",
          },
          {
            title: "Fan out deliberately",
            body: "The parallel launcher runs one workflow across many published servers or connections. Use bounded concurrency and a halt policy; do not turn a safe single-host procedure into an unbounded fleet action by accident.",
            href: "/workflows/parallel",
            linkLabel: "Parallel launcher",
          },
        ],
        success: [
          "A trigger fires the workflow exactly once per event.",
          "A scheduled run uses the pinned version, not an unpublished draft.",
          "No secret value appears in logs, exports, or the graph.",
        ],
        tips: [
          "Rotate webhook tokens on the same schedule as agent keys.",
          "If a trigger misbehaves, disable it before editing the graph. Investigating with the trigger live usually creates more evidence than you need.",
        ],
        doc: "ARCHITECTURE",
      },
    ],
  },
  {
    id: "deploy",
    index: 6,
    title: "Deployments",
    subtitle: "One artifact, one switch, one rollback.",
    icon: "rocket",
    accent: "mint",
    outcome: "Ship a health-gated release and return to the previous one in seconds.",
    lessons: [
      {
        id: "deploy-target",
        title: "Register a deployment target",
        tagline: "Describe the app once: root, supervisor, health, retention.",
        minutes: 5,
        level: "Core",
        page: "/deployments",
        pageLabel: "Deployments",
        keywords: "deployment target app root supervisor health url retention channel policy freeze lock environment parity",
        why: "A deployment target is the contract between ServerMind and your application. When the target is accurate, the deploy is boring - which is the goal.",
        steps: [
          {
            title: "Create the target",
            body: "Open Deployments and add a target: application root, supervisor unit, health URL, retention count, and channel. One application, one server, one policy.",
            href: "/deployments",
            linkLabel: "Open Deployments",
          },
          {
            title: "Declare the safety policy",
            body: "Choose approval requirements, freeze rules, smoke checks, and whether migrations are reversible. The health gate uses the declared URL after the switch.",
          },
          {
            title: "Learn the freeze and lock controls",
            body: "A freeze blocks deployments during a change window. A lock protects mutation independently of lease TTL. Both are visible on the target so nobody guesses why a deploy is refused.",
          },
          {
            title: "Check parity before the first release",
            body: "Environment parity compares variables and services between the source and target. Catch a missing key before a health check does.",
          },
        ],
        success: [
          "The target shows its supervisor, health endpoint, retention, and policy.",
          "A frozen target refuses to deploy with a clear reason.",
          "Parity reports the missing variables you expected.",
        ],
        tips: [
          "Use a health endpoint that actually exercises the app, not a static 200 page.",
          "Keep retention high enough to roll back past the previous release. Two is a minimum, three is comfortable.",
        ],
        doc: "ARCHITECTURE",
      },
      {
        id: "deploy-release",
        title: "Build, ship, and roll back",
        tagline: "Local build, signed artifact, atomic switch, automatic recovery.",
        minutes: 6,
        level: "Core",
        page: "/deployments",
        pageLabel: "Deployments",
        keywords: "build release artifact hash signed checksum manifest secret scan upload phases switch current previous health rollback migrations",
        why: "ServerMind builds locally and ships one immutable artifact. The remote host never compiles your code, and the switch is a pointer change, so rollback does not need a rebuild.",
        steps: [
          {
            title: "Build a release",
            body: "Point at a local source directory. ServerMind packages it, scans for secrets, computes a checksum, signs the manifest, and records the release as immutable.",
          },
          {
            title: "Deploy through typed phases",
            body: "The pipeline uploads the artifact over SFTP, prepares the release directory, runs declared migrations, switches current, reloads the supervisor, and gates on health.",
            href: "/deployments",
            linkLabel: "Start a deployment",
          },
          {
            title: "Watch the health gate",
            body: "If health fails, ServerMind switches back automatically and reports the failed phase. Automatic rollback only reverses migrations that were declared reversible.",
          },
          {
            title: "Roll back on purpose",
            body: "Current and previous are explicit pointers. Rolling back is a one-click switch to a retained release, followed by the same health gate and audit record.",
          },
        ],
        success: [
          "The release manifest shows a checksum and a signature.",
          "A successful deploy moves current and leaves previous intact.",
          "A failed health gate restores the previous pointer without a rebuild.",
        ],
        tips: [
          "Never edit a release directory after it is built. The identity is the artifact.",
          "If a migration is not reversible, say so in the target policy. Silent assumptions cause the worst rollbacks.",
        ],
        doc: "ARCHITECTURE",
      },
      {
        id: "deploy-fleet",
        title: "Roll out safely across a fleet",
        tagline: "Canary first, bounded fan-out, halt on evidence.",
        minutes: 4,
        level: "Advanced",
        page: "/deployments",
        pageLabel: "Deployments",
        keywords: "fleet rollout canary parallel halt policy calendar off peak webhook approvals two person parity drift",
        why: "The same artifact can go to many hosts, but not all at once. A rollout is a controlled experiment: start small, watch, then widen.",
        steps: [
          {
            title: "Start with a canary",
            body: "A fleet rollout deploys to one target first, waits for the health gate, then fans out with bounded parallelism. The halt policy stops the rollout on failure instead of racing to the end.",
          },
          {
            title: "Schedule the window",
            body: "Deployment calendars support daily windows, cron expressions, and one-time deployments. Use them for off-peak changes and for changes that need a human awake.",
            href: "/deployments",
            linkLabel: "Deployment calendars",
          },
          {
            title: "Gate the risky targets",
            body: "High-risk targets can require one operator or a two-person rule. Approval is recorded against the exact release and target.",
          },
          {
            title: "Trigger from your normal workflow",
            body: "Signed deployment webhooks start a deploy on a merge or tag. Verify the signature and keep the secret out of the repository.",
          },
        ],
        success: [
          "A canary failure halts the rollout before the rest of the fleet changes.",
          "A scheduled deployment starts inside its window.",
          "A webhook delivery is recorded with its signature result.",
        ],
        tips: [
          "Do not combine a fleet rollout with a migration you have never run. Prove the release on one host first.",
          "Drift checks belong after the rollout, not only before it.",
        ],
        doc: "ARCHITECTURE",
      },
    ],
  },
  {
    id: "observe",
    index: 7,
    title: "Observe and collaborate",
    subtitle: "Evidence, assistance, and the handoff to the next human.",
    icon: "radar",
    accent: "coral",
    outcome: "Find the cause of a change and leave a trail another operator can follow.",
    lessons: [
      {
        id: "dashboards-audit",
        title: "Dashboards, traces, and the audit chain",
        tagline: "From a spike to the exact command in a few steps.",
        minutes: 5,
        level: "Core",
        page: "/observability",
        pageLabel: "Observability",
        keywords: "analytics observability traces timeline slo anomaly capacity metrics prometheus audit hash chain integrity verify correlation",
        why: "Monitoring without evidence turns into archaeology. ServerMind builds traces from the work it already performs, so a spike, a request id, and an audit entry point at the same event.",
        steps: [
          {
            title: "Start with the shape of the problem",
            body: "Analytics shows command volume, agent pressure, lease utilisation, and host health. Use it to decide whether the issue is load, contention, or a specific host.",
            href: "/analytics",
            linkLabel: "Open Analytics",
          },
          {
            title: "Follow one correlation id",
            body: "Observability correlates HTTP, MCP, SSH, lease, and workflow activity. Search a request id, then read the waterfall to find the slow or failed step.",
            href: "/observability",
            linkLabel: "Open Observability",
          },
          {
            title: "Confirm the story in the audit log",
            body: "The Audit log records the actor, action, target, and correlation id. The same page verifies the SHA-256 hash chain and compares operator anchors.",
            href: "/logs",
            linkLabel: "Open Audit log",
          },
          {
            title: "Set the objective, not just the alarm",
            body: "SLOs and error budgets on the Reliability tab turn 'is it healthy?' into a measurable question. Alerts then fire on budget burn, not on a single scary number.",
          },
        ],
        success: [
          "You can trace one request from HTTP to SSH.",
          "Audit integrity verification returns true.",
          "You can name the SLO that would have caught the problem.",
        ],
        tips: [
          "/metrics is loopback-only and unauthenticated for local Prometheus scrapes. The API metrics route uses the operator token.",
          "Traces are sampled. If a rare path is missing, raise the sample rate temporarily rather than permanently.",
        ],
        doc: "SECURITY",
      },
      {
        id: "intelligence",
        title: "Ask Intelligence for a second pair of eyes",
        tagline: "Grounded suggestions with the evidence attached.",
        minutes: 4,
        level: "Core",
        page: "/intelligence",
        pageLabel: "Intelligence",
        keywords: "intelligence ai explain command triage incident risk score draft workflow runbook evidence decision trace local grounded",
        why: "AI is useful for explaining and drafting, not for silently deciding. Intelligence keeps assistance local and evidence-first: every suggestion points at the data that produced it.",
        steps: [
          {
            title: "Explain before you run",
            body: "Paste a command or select one and ask for an explanation: what it changes, what it reads, and what could go wrong. The answer is grounded in the plane's context.",
            href: "/intelligence",
            linkLabel: "Open Intelligence",
          },
          {
            title: "Triage an incident with evidence",
            body: "Triage pulls the recent timeline, correlated events, and health signals into one narrative. Treat it as a starting point and verify the links.",
          },
          {
            title: "Draft, then review",
            body: "Draft a workflow, runbook, or postmortem, then read it as if a colleague wrote it. Nothing is executed because it was drafted.",
          },
          {
            title: "Score deployment risk",
            body: "Risk scoring looks at the target, release, and recent history. A high score is a reason to add an approval, not a reason to cancel automatically.",
          },
        ],
        success: [
          "Every suggestion links to the evidence it used.",
          "A drafted workflow still needs validation and a deliberate run.",
          "The decision trace records who accepted or rejected the suggestion.",
        ],
        tips: [
          "Ask for the smallest next step. Broad questions produce broad answers.",
          "If the evidence is thin, Intelligence should say so. Treat confident prose without evidence as a warning sign.",
        ],
        doc: "AI",
      },
      {
        id: "collaboration",
        title: "Collaboration and handoffs",
        tagline: "Attach context to evidence, not to a chat thread.",
        minutes: 4,
        level: "Core",
        page: "/collaboration",
        pageLabel: "Collaboration",
        keywords: "comments handoff share link token ttl on call incident channel quorum approval audit review postmortem team workspace",
        why: "The next operator should not have to reconstruct your reasoning from memory. Collaboration attaches comments, handoffs, and decisions to the run, release, or incident they belong to.",
        steps: [
          {
            title: "Comment on the evidence",
            body: "Comments attach to a run, release, incident, session, or deployment by id. Resolve them when the question is answered; do not delete the context.",
            href: "/collaboration",
            linkLabel: "Open Collaboration",
          },
          {
            title: "Leave a handoff",
            body: "A handoff note targets the plane or a specific server, run, release, or incident. The next operator acknowledges it, which is a real signal that the context landed.",
          },
          {
            title: "Share read-only, with an expiry",
            body: "A scoped share link has a scope, TTL, permission, and optional max uses. The token is shown once; only its hash and prefix are stored. Revoke it when the conversation ends.",
          },
          {
            title: "Close the loop",
            body: "On-call schedules, incident channels, audit review sign-off, and postmortems turn an incident into a record. A postmortem can start from the AI timeline and is signed off like any other decision.",
          },
        ],
        success: [
          "A handoff is acknowledged by the next operator.",
          "A share link expires and cannot be reused.",
          "A postmortem links back to the run or incident that caused it.",
        ],
        tips: [
          "Never put a secret in a comment or handoff. Use a secret reference.",
          "Share links are read-only by design. There is no 'edit' permission for a link.",
        ],
        doc: "COLLABORATION",
      },
    ],
  },
  {
    id: "protect",
    index: 8,
    title: "Protect and recover",
    subtitle: "Backups, reliability drills, and the security habits that matter.",
    icon: "database",
    accent: "amber",
    outcome: "Know that you can restore, restart, and explain what happened.",
    lessons: [
      {
        id: "backup-restore",
        title: "Backups, restores, and retention",
        tagline: "A backup you have never restored is a hope.",
        minutes: 5,
        level: "Core",
        page: "/data",
        pageLabel: "Data & recovery",
        keywords: "backup verify restore point in time wal retention archive workspace outbox encryption key rotate schema",
        why: "Local-first does not mean loss-proof. The database, keys, audit log, and artifacts all live in one data directory. Backups are verified, restores are explicit, and retention keeps history bounded.",
        steps: [
          {
            title: "Create a verified snapshot",
            body: "In Data & recovery, create a backup. ServerMind takes a WAL-safe SQLite snapshot and verifies its integrity before listing it as usable.",
            href: "/data",
            linkLabel: "Open Data",
          },
          {
            title: "Restore deliberately",
            body: "Restoring creates a safety backup first, replaces the live database, and requires dependent connections to restart. Do it in a maintenance window.",
          },
          {
            title: "Use point-in-time recovery for the in-between",
            body: "WAL snapshots and frames let you reconstruct a point in time. Restore drills run against a staging copy, never against production.",
          },
          {
            title: "Bound growth without losing history",
            body: "Retention policies archive rows before deletion. Cold archives are compressed JSONL with checksums. Workspaces keep separate contexts with independent databases and keys.",
          },
        ],
        success: [
          "A backup is listed with a verified status.",
          "A restore drill completes against staging and reports its result.",
          "Retention runs appear in Recent runs with counts, not just a timestamp.",
        ],
        tips: [
          "Rotate the encryption key ring on a schedule. Old keys stay available so old ciphertext remains readable.",
          "Copy backups outside the data directory. A snapshot on the same disk is not disaster recovery.",
        ],
        doc: "SECURITY",
      },
      {
        id: "reliability",
        title: "Reliability and drills",
        tagline: "Reconcile after a crash, isolate a bad host, prove a restore.",
        minutes: 5,
        level: "Advanced",
        page: "/reliability",
        pageLabel: "Reliability",
        keywords: "supervisor restart backoff reconciliation orphaned jobs circuit breaker degradation chaos runbook restore drill synthetic health dependency error budget",
        why: "Things fail in boring ways: a sidecar stops, a worker dies mid-job, one host starts timing out. Reliability makes those failures visible and recoverable without restarting everything.",
        steps: [
          {
            title: "Let the supervisor do its job",
            body: "The desktop shell restarts a stopped backend with 2s, 5s, and 10s backoff and shows a tray action. The console reconnects to the live event stream automatically.",
          },
          {
            title: "Reconcile at boot",
            body: "Orphaned background jobs are requeued or failed, interrupted workflows are marked, and checkpoints can resume. Auto-resume is off by default; turn it on only when you trust the graph.",
            href: "/reliability",
            linkLabel: "Open Reliability",
          },
          {
            title: "Isolate the bad host",
            body: "Per-host circuit breakers open after repeated failures and fail fast instead of piling on. Reset a breaker after the host is healthy. Degradations are surfaced, not hidden.",
          },
          {
            title: "Practise the failure",
            body: "The chaos harness injects real local faults: orphaned job, open circuit, queue overflow, tampered backup. Restore drills and automated runbooks turn the surprise into a checklist.",
          },
        ],
        success: [
          "Killing the sidecar recovers without a manual restart.",
          "An open breaker stops traffic to the bad host and names it.",
          "A restore drill leaves a result you can attach to a review.",
        ],
        tips: [
          "Error budgets are one-shot alerts, not a permanent pager. Reset them after the incident review.",
          "Run chaos on a lab data directory, not on the instance you are using for a live change.",
        ],
        doc: "RELIABILITY",
      },
      {
        id: "security-habits",
        title: "Security habits that scale",
        tagline: "Least privilege, short leases, rotated keys, verified evidence.",
        minutes: 5,
        level: "Core",
        page: "/settings",
        pageLabel: "Settings",
        keywords: "security least privilege scopes approval mode rotation host key break glass audit integrity loopback secrets encryption",
        why: "Most incidents are not exotic. They are a shared key, a long lease, an over-broad scope, or a decision nobody wrote down. A few habits prevent the majority of them.",
        steps: [
          {
            title: "Give every agent its own identity",
            body: "One key per client and machine, with the narrowest role that works. Observer for reporting, Operator for normal work, Deployer only where releases actually happen.",
          },
          {
            title: "Keep review mode on by default",
            body: "Risky commands wait for a human who sees the exact command, args, risk score, and remediation. Automatic approval is a per-key exception, not a global convenience.",
          },
          {
            title: "Rotate and revoke on a schedule",
            body: "Set expiries on keys, rotate webhook tokens, and revoke a key the moment a laptop is lost. Revocation does not touch other agents.",
            href: "/agents",
            linkLabel: "Review agents",
          },
          {
            title: "Verify the evidence",
            body: "The audit chain is tamper-evident. Verify it after a restore and before a compliance export. A failed verification is an incident, not a UI glitch.",
            href: "/logs",
            linkLabel: "Verify audit chain",
          },
        ],
        success: [
          "Every agent has a distinct key and an expiry.",
          "A risky command waits for review in production.",
          "Audit verification runs successfully after a restore.",
        ],
        tips: [
          "Never weaken the boundary to make a demo easier. Use the loopback demo fleet instead.",
          "Break-glass is for restoring service, not for skipping a review you find inconvenient.",
        ],
        doc: "SECURITY",
      },
    ],
  },
  {
    id: "extend",
    index: 9,
    title: "Scale, integrate, extend",
    subtitle: "From one laptop to a fleet, and from the console to your tools.",
    icon: "gauge",
    accent: "teal",
    outcome: "Operate many agents, connect external tools, and extend the plane safely.",
    lessons: [
      {
        id: "scale-runtime",
        title: "Run at scale",
        tagline: "Bounded concurrency beats unbounded enthusiasm.",
        minutes: 4,
        level: "Advanced",
        page: "/scale",
        pageLabel: "Scale",
        keywords: "scale workers jobs queue cache admission output spill event bus metrics fair scheduling rollups load harness partitions postgres",
        why: "ServerMind is designed for 100+ concurrent agents. The Scale page makes the runtime honest: workers, durable jobs, admission, cache, and output limits are observable rather than theoretical.",
        steps: [
          {
            title: "Watch the runtime",
            body: "Use Scale to see workers, event-bus health, cache hit rate, and admission decisions. Per-agent concurrency is bounded by the budget manager, so one agent cannot starve the rest.",
            href: "/scale",
            linkLabel: "Open Scale",
          },
          {
            title: "Let durable jobs survive restarts",
            body: "Long work becomes a durable job claimed by the worker pool in priority order. Jobs survive an API restart; orphaned jobs are reconciled at boot.",
          },
          {
            title: "Bound the output",
            body: "Large command output spills to disk instead of living forever in memory. Per-agent output budgets and file-read limits are enforced before they become an outage.",
          },
          {
            title: "Prove it with the harness",
            body: "The built-in 100-agent load harness runs against loopback or an injected task. Use the separate benchmark suite for publishable numbers, not the UI page.",
          },
        ],
        success: [
          "You can explain which component is the bottleneck from one screen.",
          "A job survives an API restart and completes.",
          "A load run produces percentiles you can compare over time.",
        ],
        tips: [
          "SQLite is a single-writer database by design. For write-heavy fleets, point ServerMind at PostgreSQL with SERVERMIND_DATABASE_URL.",
          "Raise the SQLite pool size deliberately (SERVERMIND_DB_POOL_SIZE) and measure; do not tune by vibes.",
        ],
        doc: "SCALE",
      },
      {
        id: "integrations",
        title: "Integrations and federation",
        tagline: "Meet your tools where they are, without leaking secrets.",
        minutes: 4,
        level: "Advanced",
        page: "/integrations",
        pageLabel: "Integrations",
        keywords: "integrations slack teams discord telegram jira linear s3 vault ansible terraform grafana cloudflare kafka nats test enable webhook federation peers",
        why: "A control plane that cannot talk to the rest of your stack becomes another tab. Integrations are operator-configured, tested before enabling, and use secret references rather than inline values.",
        steps: [
          {
            title: "Configure a provider",
            body: "Open Integrations and choose a provider family: repositories, chat, incidents, artifacts, secrets, operations, or event buses. Provider credentials are workflow secret names, never inline values.",
            href: "/integrations",
            linkLabel: "Open Integrations",
          },
          {
            title: "Test before you enable",
            body: "Each provider has a test action. Enabling without a successful test is how silent notification failures happen.",
          },
          {
            title: "Inspect delivery, do not assume it",
            body: "The activity list shows success and failure. Signed webhook deliveries include a signature result so you can tell a payload problem from a secret mismatch.",
          },
          {
            title: "Federate only on purpose",
            body: "Federation is opt-in through peers.json in the data directory. Peers call privileged gateway tools, so trust them like you trust an operator machine.",
            href: "/settings",
            linkLabel: "Settings",
          },
        ],
        success: [
          "A test provider returns success before it is enabled.",
          "A failed delivery is visible with enough detail to fix it.",
          "Federation is empty unless you deliberately added a peer.",
        ],
        tips: [
          "Start with one provider and one event. Fan-out across ten tools is hard to debug.",
          "Treat webhook secrets and federation peers as production credentials.",
        ],
        doc: "INTEGRATIONS",
      },
      {
        id: "ecosystem",
        title: "Adopt faster with the Ecosystem",
        tagline: "Templates, imports, demos, docs, and a verified registry.",
        minutes: 5,
        level: "Core",
        page: "/ecosystem",
        pageLabel: "Ecosystem",
        keywords: "ecosystem templates gallery v1 import preview demo fleet loopback docs walkthroughs registry checksum certification benchmarks showcase",
        why: "You do not have to start from a blank page. The Ecosystem packages proven starting points and makes the safe path the fast path.",
        steps: [
          {
            title: "Install a template",
            body: "The gallery spans workflows, deployment recipes, runbooks, and examples. Installing creates an editable copy through the existing services; the original stays untouched.",
            href: "/ecosystem",
            linkLabel: "Open Ecosystem",
          },
          {
            title: "Import v1.0 without surprises",
            body: "The guided import validates the old config, previews every profile with secrets redacted, warns about unsupported combinations, and only writes when you confirm.",
          },
          {
            title: "Practise on the demo fleet",
            body: "Start a loopback-only demo fleet to try leases, commands, and workflows without a real host. The hosts are marked and cleaned up on stop or restart.",
          },
          {
            title: "Trust the checksum, then enable",
            body: "Community registry entries require a SHA-256 checksum and explicit enablement. Installed plugins load from the data directory. Benchmarks and the certification checklist close the loop.",
          },
        ],
        success: [
          "A template installs and appears in its normal workspace.",
          "A v1.0 preview shows redacted secrets before any write.",
          "A registry entry is rejected when its checksum does not match.",
        ],
        tips: [
          "The demo fleet binds to loopback only. Never change it to a public interface.",
          "Read the packaged docs offline; they are served from the same installation.",
        ],
        doc: "ECOSYSTEM",
      },
      {
        id: "developers-settings",
        title: "Extend it, then tune it",
        tagline: "SDK, plugins, custom nodes, and the settings that change behaviour.",
        minutes: 4,
        level: "Advanced",
        page: "/developers",
        pageLabel: "Developers",
        keywords: "developers sdk plugins custom workflow nodes mcp tools signed webhooks github sandbox settings limits retention upload roots gateway",
        why: "ServerMind is meant to be extended without forking it. The developer surface adds SDKs, plugins, custom nodes, and scoped tools; Settings changes policy rather than code.",
        steps: [
          {
            title: "Build against a typed surface",
            body: "The Developers page links the SDKs, API reference, and local sandbox. Generate a client or call the REST API directly; contracts are versioned.",
            href: "/developers",
            linkLabel: "Open Developers",
          },
          {
            title: "Add a plugin or a custom node",
            body: "Plugins are local, checksum-verified, and disabled by default. Custom workflow nodes and scoped MCP tools extend behaviour without widening every agent's access.",
          },
          {
            title: "Tune policy, not magic",
            body: "Settings covers execution limits, lease policy, scheduling, fleet governance, retention, observability, and the MCP gateway. Blank or zero usually means unlimited or disabled.",
            href: "/settings",
            linkLabel: "Open Settings",
          },
          {
            title: "Know where the docs live",
            body: "Docs reads Markdown from configurable roots and ships with the app. Search it in the console or open the packaged copy offline.",
            href: "/docs",
            linkLabel: "Open Docs",
          },
        ],
        success: [
          "The SDK typechecks against the generated contract.",
          "A plugin stays disabled until its checksum and enablement are explicit.",
          "A settings change has a visible effect on the next operation.",
        ],
        tips: [
          "Change one policy at a time and note it in the audit trail. Bundled changes are hard to attribute.",
          "Reset settings restores documented defaults for policy only; profiles, agents, and workflows are untouched.",
        ],
        doc: "DEVELOPER_PLATFORM",
      },
    ],
  },
];

const allLessons = HELP_CHAPTERS.flatMap((chapter) =>
  chapter.lessons.map((lesson) => ({
    ...lesson,
    chapterId: chapter.id,
    chapterTitle: chapter.title,
    chapterIndex: chapter.index,
    chapterIcon: chapter.icon,
    chapterAccent: chapter.accent,
  })),
);

export const HELP_LESSONS: HelpLessonEntry[] = allLessons.map((lesson, index) => ({
  ...lesson,
  order: index + 1,
  total: allLessons.length,
}));

export const HELP_TOTAL_LESSONS = HELP_LESSONS.length;

export const HELP_PAGES: HelpPageGuide[] = [
  {
    href: "/command",
    label: "Command center",
    group: "Control",
    icon: "command",
    summary: "An intent-first launchpad: claim a server, run automation, ship a release, or connect an agent.",
    useWhen: "You know the outcome you want and need the right workspace quickly.",
    steps: ["Pick an intent card.", "Toggle widgets from the top-right menu.", "Follow the resulting workspace."],
    keywords: "command start intent widgets launchpad",
  },
  {
    href: "/dashboard",
    label: "Overview",
    group: "Control",
    icon: "dashboard",
    summary: "Live exposure board, access requests, connections, activity, server pressure, and command volume.",
    useWhen: "You want to know whether anything needs attention right now.",
    steps: ["Read the exposure board.", "Clear pending access requests.", "Open a pressure spike in Analytics."],
    keywords: "dashboard overview kpi exposure activity pressure",
  },
  {
    href: "/servers",
    label: "Servers",
    group: "Control",
    icon: "server",
    summary: "Private profiles, encrypted credentials, connection policy, and publishing state.",
    useWhen: "You need to add a host, edit credentials, test a connection, or publish a server.",
    steps: ["Create a profile and test it.", "Publish it with a stable alias.", "Use Edit or Unpublish when the boundary changes."],
    keywords: "servers profiles credentials publish ssh test",
  },
  {
    href: "/files",
    label: "Files",
    group: "Control",
    icon: "files",
    summary: "Browse, inspect, edit, and diff a remote file with audited writes.",
    useWhen: "You need to change a config or read a remote file without opening a shell.",
    steps: ["Pick a connected session.", "Open a file and review the diff.", "Save through the audited path."],
    keywords: "files browser editor diff upload write",
  },
  {
    href: "/runbooks",
    label: "Runbooks",
    group: "Control",
    icon: "runbooks",
    summary: "Turn a procedure into a button with typed placeholders and recorded output.",
    useWhen: "A task is repeated often enough to standardise and review.",
    steps: ["Create or open a runbook.", "Fill the declared placeholders.", "Execute on a connected session and keep the output."],
    keywords: "runbooks procedure placeholders execute output",
  },
  {
    href: "/compare",
    label: "Compare",
    group: "Control",
    icon: "compare",
    summary: "Put two servers or two releases side by side with changed fields highlighted.",
    useWhen: "You suspect drift or want to review a release before promotion.",
    steps: ["Choose two items.", "Read changed fields, including missing values.", "Open the underlying record to fix it."],
    keywords: "compare diff servers releases drift fields",
  },
  {
    href: "/views",
    label: "Saved views",
    group: "Control",
    icon: "views",
    summary: "Server-side filter sets you can pin and rerun from anywhere.",
    useWhen: "You ask the same question every day and want the answer one click away.",
    steps: ["Build a filter set.", "Save and name it after the question.", "Pin it and run it later."],
    keywords: "views saved filters lenses pin",
  },
  {
    href: "/fleet",
    label: "Fleet",
    group: "Control",
    icon: "fleet",
    summary: "Inventory onboarding, groups, discovery, blueprints, topology, trust, drift, and lifecycle.",
    useWhen: "You manage more than a few hosts and need bulk, reviewable operations.",
    steps: ["Import an inventory and review duplicates.", "Create a group for bulk operations.", "Add topology edges to expose blast radius."],
    keywords: "fleet inventory groups discovery topology trust drift lifecycle blueprints",
  },
  {
    href: "/sessions",
    label: "Sessions",
    group: "Control",
    icon: "sessions",
    summary: "Every live SSH transport, its keep-alive health, and the tunnels built on it.",
    useWhen: "A connection dropped, you need a tunnel, or you want to see what is actually connected.",
    steps: ["Find the transport and its health.", "Reconnect or open a terminal.", "Add a tunnel if needed."],
    keywords: "sessions connections transports keepalive tunnels reconnect",
  },
  {
    href: "/leases",
    label: "Leases",
    group: "Control",
    icon: "leases",
    summary: "Active leases, wait queue, reservations, pools, analytics, and history.",
    useWhen: "A server is busy, you need to reserve a window, or you must revoke access.",
    steps: ["Check Active for the current owner.", "Use Queue and Reservations for planned work.", "Revoke or hand off during an incident."],
    keywords: "leases active queue reservations pools analytics revoke handoff",
  },
  {
    href: "/access",
    label: "Access",
    group: "Control",
    icon: "access",
    summary: "Access requests from agents with their stated reason, awaiting a human decision.",
    useWhen: "An agent asks for a server that is not open to it yet.",
    steps: ["Read the reason and the requested server.", "Approve with an alias or reject.", "Confirm the agent can now claim."],
    keywords: "access requests approve reject alias agent",
  },
  {
    href: "/approvals",
    label: "Approvals",
    group: "Control",
    icon: "approvals",
    summary: "Risky actions waiting for review, with exact command, risk score, and remediation.",
    useWhen: "An agent's command crossed the configured risk threshold.",
    steps: ["Inspect the exact action and risk.", "Approve once or reject with a reason.", "Let the agent retry only if approved."],
    keywords: "approvals risky commands risk score quorum reject",
  },
  {
    href: "/agents",
    label: "Agents",
    group: "Control",
    icon: "agents",
    summary: "Named API keys with roles, scopes, limits, expiry, and client snippets.",
    useWhen: "You connect a new client, rotate a key, or narrow an agent's permissions.",
    steps: ["Create a key with the smallest role.", "Copy it once into the client.", "Set an expiry and review it later."],
    keywords: "agents keys scopes roles limits expiry rotate revoke",
  },
  {
    href: "/terminal",
    label: "Terminal",
    group: "Operate",
    icon: "terminal",
    summary: "A live PTY over a selected SSH session, separate from agent command execution.",
    useWhen: "You need an interactive shell rather than an automated step.",
    steps: ["Choose a connected session.", "Open the PTY.", "Close the shell when finished."],
    keywords: "terminal pty shell interactive session",
  },
  {
    href: "/terminal/tiles",
    label: "Tiled terminal",
    group: "Operate",
    icon: "tiles",
    summary: "One or two columns of full PTYs with locally saved named layouts.",
    useWhen: "An incident needs several shells visible at once.",
    steps: ["Add tiles and bind each to a connection.", "Save the layout with a name.", "Reopen it during the next incident."],
    keywords: "terminal tiles layouts parallel panes",
  },
  {
    href: "/workflows",
    label: "Workflows",
    group: "Operate",
    icon: "workflow",
    summary: "Visual server pipelines with variables, validation, uploads, and live execution.",
    useWhen: "A procedure should be repeatable, reviewable, and observable.",
    steps: ["Start blank or from a template.", "Add and connect nodes.", "Validate, then run."],
    keywords: "workflows pipelines graphs templates validate",
  },
  {
    href: "/workflows/builder",
    label: "Workflow builder",
    group: "Operate",
    icon: "builder",
    summary: "The graph editor for nodes, edges, conditions, and variables.",
    useWhen: "You are changing the shape of an automation.",
    steps: ["Drag a node and connect an edge.", "Declare variables and conditions.", "Validate before saving."],
    keywords: "workflow builder graph nodes edges conditions variables",
  },
  {
    href: "/workflows/run",
    label: "Run a workflow",
    group: "Operate",
    icon: "play",
    summary: "Pick a graph and a target, fill the contract, and watch each node live.",
    useWhen: "You want to execute a workflow and see exactly where it stops.",
    steps: ["Choose the workflow and target.", "Fill the declared inputs.", "Run, or dry-run first."],
    keywords: "run workflow target inputs dry run live logs",
  },
  {
    href: "/workflows/parallel",
    label: "Parallel launcher",
    group: "Operate",
    icon: "parallel",
    summary: "Run one workflow across many published servers or connections at once.",
    useWhen: "The same safe action must reach a group of hosts.",
    steps: ["Choose the workflow and a bounded target set.", "Set concurrency and halt behaviour.", "Watch per-target results."],
    keywords: "parallel fan out fleet workflow targets",
  },
  {
    href: "/workflows/automation",
    label: "Automation",
    group: "Operate",
    icon: "automation",
    summary: "Triggers, published versions, approvals, secrets, snippets, replay, and execution diff.",
    useWhen: "A workflow should start itself or needs deterministic versioning.",
    steps: ["Add a trigger and store its token.", "Publish a version.", "Replay or diff a run when debugging."],
    keywords: "automation triggers webhook cron versions secrets replay diff",
  },
  {
    href: "/deployments",
    label: "Deployments",
    group: "Operate",
    icon: "deploy",
    summary: "Targets, releases, runs, approvals, calendars, rollouts, webhooks, locks, and parity.",
    useWhen: "You are shipping, rolling back, or reviewing a release.",
    steps: ["Register or inspect a target.", "Build and deploy one artifact.", "Use the health gate and rollback if needed."],
    keywords: "deployments releases targets rollback health canary rollout",
  },
  {
    href: "/intelligence",
    label: "Intelligence",
    group: "Operate",
    icon: "brain",
    summary: "Local, evidence-first assistance: explain, triage, draft, score risk, and keep decision traces.",
    useWhen: "You want a second opinion grounded in the plane's own evidence.",
    steps: ["Ask for an explanation or triage.", "Check the evidence links.", "Accept or reject explicitly."],
    keywords: "intelligence ai explain triage risk draft decision trace",
  },
  {
    href: "/analytics",
    label: "Analytics",
    group: "Operate",
    icon: "analytics",
    summary: "Command volume, agent pressure, lease utilisation, and host health in one view.",
    useWhen: "You need the shape of the problem before the detail.",
    steps: ["Read the top-line trend.", "Segment by server or agent.", "Open the affected record."],
    keywords: "analytics metrics volume utilization host health",
  },
  {
    href: "/observability",
    label: "Observability",
    group: "Operate",
    icon: "observability",
    summary: "Pulse, traces, timeline, reliability SLOs, anomalies, forecasts, and audit evidence.",
    useWhen: "You are following a correlation id or proving a service objective.",
    steps: ["Search a correlation id or host.", "Read the waterfall and timeline.", "Verify evidence when it matters."],
    keywords: "observability traces timeline slo anomalies forecast evidence",
  },
  {
    href: "/logs",
    label: "Audit log",
    group: "Operate",
    icon: "logs",
    summary: "Every connection, command, lease, key, and workflow transition with actor and correlation id.",
    useWhen: "You need to know who did what, when, and from where.",
    steps: ["Filter by actor, server, or action.", "Follow the correlation id.", "Verify the hash chain."],
    keywords: "audit logs history hash chain actor correlation",
  },
  {
    href: "/connect",
    label: "MCP setup",
    group: "System",
    icon: "connect",
    summary: "The MCP gateway, tool catalogue, and copy-ready configuration for every supported client.",
    useWhen: "You are connecting OpenCode, Claude Code, Cursor, VS Code, or another MCP client.",
    steps: ["Choose the client.", "Paste an agent key to render the snippet.", "Copy the config and restart the client."],
    keywords: "mcp setup clients opencode claude cursor vscode config stdio http",
  },
  {
    href: "/data",
    label: "Data & recovery",
    group: "System",
    icon: "data",
    summary: "Backups, point-in-time recovery, retention, event outbox, workspaces, keys, and schema.",
    useWhen: "You are protecting, restoring, or inspecting the local data plane.",
    steps: ["Create a verified backup.", "Restore only in a window.", "Check retention and key rotation."],
    keywords: "data backup restore wal retention outbox workspaces encryption schema",
  },
  {
    href: "/developers",
    label: "Developers",
    group: "System",
    icon: "code",
    summary: "SDKs, plugins, custom workflow nodes, scoped MCP tools, signed webhooks, GitHub, and sandbox.",
    useWhen: "You are extending ServerMind or integrating a service.",
    steps: ["Read the API and SDK surface.", "Register a local plugin or node.", "Test in the sandbox before enabling."],
    keywords: "developers sdk plugins custom nodes webhooks github sandbox",
  },
  {
    href: "/integrations",
    label: "Integrations",
    group: "System",
    icon: "integrations",
    summary: "Repositories, chat, incidents, artifacts, secrets, operations, and event buses.",
    useWhen: "You need ServerMind to notify or act through another tool.",
    steps: ["Configure a provider with a secret reference.", "Run the test action.", "Enable only after success."],
    keywords: "integrations slack teams jira s3 vault terraform grafana kafka",
  },
  {
    href: "/collaboration",
    label: "Collaboration",
    group: "System",
    icon: "collab",
    summary: "Comments, handoffs, scoped shares, on-call, incidents, teams, audit review, and postmortems.",
    useWhen: "Another human needs your context, or you need theirs.",
    steps: ["Comment on the evidence.", "Leave a handoff and get acknowledgement.", "Close with a review or postmortem."],
    keywords: "collaboration comments handoff share on call incidents teams postmortem",
  },
  {
    href: "/scale",
    label: "Scale",
    group: "System",
    icon: "scale",
    summary: "Workers, durable jobs, cache, admission, output spill, event health, partitions, and load harness.",
    useWhen: "You are operating many agents or diagnosing throughput.",
    steps: ["Read runtime and admission.", "Inspect jobs and partitions.", "Run the loopback load harness."],
    keywords: "scale workers jobs queue cache admission spill load harness partitions",
  },
  {
    href: "/reliability",
    label: "Reliability",
    group: "System",
    icon: "reliability",
    summary: "Status, breakers, runbooks, chaos, drills, dependencies, synthetic health, and error budgets.",
    useWhen: "Something failed, or you are practising for when it does.",
    steps: ["Check dependencies and breakers.", "Reconcile after a restart.", "Run a chaos scenario or restore drill."],
    keywords: "reliability supervisor reconciliation breakers chaos drills error budget",
  },
  {
    href: "/ecosystem",
    label: "Ecosystem",
    group: "System",
    icon: "ecosystem",
    summary: "Templates, guided v1.0 import, demo fleet, docs, walkthroughs, registry, benchmarks, certification.",
    useWhen: "You want a proven starting point or a safe place to practise.",
    steps: ["Install a template.", "Start the loopback demo fleet.", "Verify a registry checksum before enabling."],
    keywords: "ecosystem templates gallery import demo docs registry certification benchmarks",
  },
  {
    href: "/docs",
    label: "Docs",
    group: "System",
    icon: "docs",
    summary: "Searchable Markdown documentation that ships with the app and works offline.",
    useWhen: "You need exact reference detail beyond the guided path.",
    steps: ["Search the index.", "Open a page.", "Use the packaged copy when offline."],
    keywords: "docs documentation search markdown offline reference",
  },
  {
    href: "/settings",
    label: "Settings",
    group: "System",
    icon: "settings",
    summary: "Execution limits, lease policy, scheduling, fleet governance, retention, and observability.",
    useWhen: "You are changing how the plane behaves, not what it contains.",
    steps: ["Change one policy at a time.", "Save and observe the next operation.", "Reset only if you mean to restore defaults."],
    keywords: "settings limits lease policy scheduling retention observability gateway",
  },
  {
    href: "/help",
    label: "Help",
    group: "Learn",
    icon: "help",
    summary: "This guided learning path, page-by-page reference, and step-by-step playbooks.",
    useWhen: "You are learning the system or need a worked sequence.",
    steps: ["Follow the learning path in order.", "Search for a page when you are stuck.", "Use a playbook for a real task."],
    keywords: "help learning tutorial guide roadmap playbooks",
  },
  {
    href: "/share",
    label: "Shared view",
    group: "Learn",
    icon: "share",
    summary: "A read-only summary rendered from an expiring, revocable share token.",
    useWhen: "Someone sent you a scoped link and you need context without an account.",
    steps: ["Open the link before it expires.", "Read the scoped summary.", "Ask the operator for a new link if needed."],
    keywords: "share link token read only expiring revocable",
  },
];

export const HELP_PLAYBOOKS: HelpPlaybook[] = [
  {
    id: "first-server",
    title: "Your first server in 10 minutes",
    tagline: "Profile, publish, key, connect, claim.",
    minutes: 10,
    icon: "server",
    accent: "teal",
    outcome: "One published server and one successful leased command from an AI client.",
    steps: [
      { title: "Open Servers and press New profile", body: "Enter a display name, host, port, and username. Choose private key or password.", href: "/servers?new=1", linkLabel: "Servers" },
      { title: "Test the connection", body: "Use the profile menu and choose Test connection. Fix any host-key or credential error before continuing." },
      { title: "Publish with an alias", body: "Press Publish to agents, set a stable alias, and leave Auto-start on.", href: "/servers", linkLabel: "Publish" },
      { title: "Create an agent key", body: "Open Agents, press Create an agent key, pick the Operator role, set a 90-day expiry, and copy the key once.", href: "/agents?new=1", linkLabel: "Agents" },
      { title: "Connect your MCP client", body: "Open MCP setup, choose your client, paste the key, copy the configuration, and restart the client.", href: "/connect", linkLabel: "MCP setup" },
      { title: "Verify and claim", body: "Ask the client to call list_servers, then claim_server with mode EXCLUSIVE and a short TTL." },
      { title: "Run one command and release", body: "Call run_command with the lease_id, inspect the output, then release_lease. Check Leases and Audit log to see the trail.", href: "/leases", linkLabel: "Leases" },
    ],
  },
  {
    id: "connect-client",
    title: "Connect an AI client safely",
    tagline: "A named key, the right transport, a read-only test.",
    minutes: 7,
    icon: "connect",
    accent: "coral",
    outcome: "A client that can list published servers but cannot act without a lease.",
    steps: [
      { title: "Choose the client", body: "Open MCP setup and select OpenCode, Claude Code, Cursor, VS Code, Claude Desktop, or a generic client.", href: "/connect", linkLabel: "MCP setup" },
      { title: "Create a dedicated key", body: "In Agents, create one key for this client and machine. Do not reuse another client's key.", href: "/agents?new=1", linkLabel: "Agents" },
      { title: "Prefer Streamable HTTP", body: "Use http://127.0.0.1:47831/mcp when the client supports it. Use the stdio bridge only when HTTP is unavailable." },
      { title: "Paste the key and copy the config", body: "The key is rendered into the snippet but not saved by the console. Copy the exact file and command shown." },
      { title: "Restart and list", body: "Restart the client and call list_servers. Listing requires no lease and proves authentication." },
      { title: "Prove the boundary", body: "Try a command without a lease. It must be rejected. Then claim a short lease and run a harmless read-only command." },
    ],
  },
  {
    id: "first-lease",
    title: "Claim, work, release a lease",
    tagline: "The loop every agent repeats.",
    minutes: 5,
    icon: "leases",
    accent: "amber",
    outcome: "A clean lease lifecycle with an audit trail you can point at.",
    steps: [
      { title: "List published servers", body: "Call list_servers. Only aliases are visible; credentials stay with the operator." },
      { title: "Request access if restricted", body: "Call request_access with a reason if the server is not open to this agent. Wait for an operator decision.", href: "/access", linkLabel: "Access" },
      { title: "Claim with wait=true", body: "Call claim_server with mode EXCLUSIVE and a short TTL. If busy, wait=true joins the fair queue." },
      { title: "Do the work with the lease_id", body: "Pass lease_id to run_command, file operations, or deployment calls. Keep the command scoped to the lease capability." },
      { title: "Renew or release", body: "Renew before the TTL expires. Release explicitly when done so the queue moves.", href: "/leases", linkLabel: "Leases" },
      { title: "Check the evidence", body: "Open Audit log and find the claim, command, and release under one correlation id.", href: "/logs", linkLabel: "Audit log" },
    ],
  },
  {
    id: "first-workflow",
    title: "Build and run a safe workflow",
    tagline: "Small graph, dry-run, then a real run.",
    minutes: 12,
    icon: "git",
    accent: "violet",
    outcome: "A validated workflow that performs one useful action and explains any failure.",
    steps: [
      { title: "Start from a template", body: "Open Workflows, choose a template close to your task, and install an editable copy.", href: "/workflows", linkLabel: "Workflows" },
      { title: "Turn changing values into variables", body: "Promote host, service, and path values into typed variables. Reference them downstream." },
      { title: "Add an approval before risk", body: "If a node mutates production, add an approval node immediately before it." },
      { title: "Validate the graph", body: "Fix unknown variables, unreachable nodes, and empty connections before the first run." },
      { title: "Dry-run", body: "Use the runner with dry-run enabled. Side effects are mocked; branches and mappings are still exercised.", href: "/workflows/run", linkLabel: "Runner" },
      { title: "Run on one target", body: "Choose one published server, watch each node, and keep the output." },
      { title: "Make it repeatable", body: "Publish a version and, if needed, add a trigger. Rotate the webhook token like a password.", href: "/workflows/automation", linkLabel: "Automation" },
    ],
  },
  {
    id: "safe-deploy",
    title: "Ship a release and roll it back",
    tagline: "Artifact, health gate, pointer, evidence.",
    minutes: 12,
    icon: "rocket",
    accent: "mint",
    outcome: "A health-gated deployment and a verified rollback path.",
    steps: [
      { title: "Register the target", body: "Set the app root, supervisor, health URL, retention, channel, and approval policy.", href: "/deployments", linkLabel: "Deployments" },
      { title: "Check environment parity", body: "Compare required variables and services before the first build." },
      { title: "Build from a local source directory", body: "ServerMind packages, scans, signs, and records the manifest. The remote host never compiles." },
      { title: "Deploy through the health gate", body: "Watch each typed phase. A failed health check switches back automatically." },
      { title: "Verify current and previous", body: "Confirm the pointers and the release manifest before walking away." },
      { title: "Practise the rollback", body: "Roll back to the previous retained release and confirm health. A rollback you have tested is a real option." },
      { title: "Record the change", body: "Add a comment or handoff with the release id and the reason. Link the run in the audit trail.", href: "/collaboration", linkLabel: "Collaboration" },
    ],
  },
  {
    id: "recover",
    title: "Recover from a bad change",
    tagline: "Stop the bleeding, restore service, keep the evidence.",
    minutes: 10,
    icon: "reliability",
    accent: "amber",
    outcome: "A restored service and a reviewable record of what happened.",
    steps: [
      { title: "Stop new work", body: "Freeze the deployment target, pause the failing trigger, and revoke the lease if an agent is still writing.", href: "/leases", linkLabel: "Leases" },
      { title: "Find the change", body: "Use Observability and the Audit log to follow the correlation id to the first failing step.", href: "/logs", linkLabel: "Audit log" },
      { title: "Roll back the obvious layer", body: "If a release caused it, switch current back to the previous verified release.", href: "/deployments", linkLabel: "Deployments" },
      { title: "Restore data only if needed", body: "Choose the newest verified backup or a WAL point in time. Take a safety backup first.", href: "/data", linkLabel: "Data" },
      { title: "Prove health", body: "Run dependency checks and a restore drill or synthetic sample. Do not trust a single green status.", href: "/reliability", linkLabel: "Reliability" },
      { title: "Write it down", body: "Record a handoff, then a postmortem with the timeline and the decision. Sign it off." },
    ],
  },
  {
    id: "approve-access",
    title: "Approve an agent request",
    tagline: "Read the reason, grant the minimum, confirm.",
    minutes: 4,
    icon: "approvals",
    accent: "coral",
    outcome: "A scoped grant you can explain later.",
    steps: [
      { title: "Open the request", body: "Use the bell or Access. Read the requested server and the agent's stated reason.", href: "/access", linkLabel: "Access" },
      { title: "Check the agent", body: "Confirm the agent key, role, and expiry are appropriate for the request.", href: "/agents", linkLabel: "Agents" },
      { title: "Approve with a narrow alias", body: "Approve with an alias that names the purpose. The agent still cannot see credentials.", href: "/access", linkLabel: "Access" },
      { title: "Watch the first lease", body: "Confirm the agent claims with a sensible TTL and capability set.", href: "/leases", linkLabel: "Leases" },
      { title: "Review or revoke", body: "If the work changes, revoke the lease or key and record why in the audit trail." },
    ],
  },
];

import * as vscode from "vscode";

interface Lease {
  id: string;
  status: string;
  mode?: string;
  expires_at?: string;
  agent?: { name?: string };
  published_server?: { alias?: string };
}

interface Execution {
  id: string;
  status: string;
  workflow_name?: string;
  workflow_id?: string;
  started_at?: string;
}

class Api {
  constructor(private readonly context: vscode.ExtensionContext) {}

  private baseUrl(): string {
    const config = vscode.workspace.getConfiguration("servermind");
    return (config.get<string>("baseUrl") || "http://127.0.0.1:47831").replace(/\/$/, "");
  }

  private async token(): Promise<string> {
    const config = vscode.workspace.getConfiguration("servermind");
    const configured = config.get<string>("token") || process.env.SERVERMIND_OPERATOR_TOKEN || "";
    if (configured) return configured;
    const response = await fetch(`${this.baseUrl()}/api/v1/auth/session`);
    if (!response.ok) throw new Error("ServerMind is not reachable");
    const session = (await response.json()) as { token?: string };
    return session.token || "";
  }

  async json<T>(path: string): Promise<T> {
    const token = await this.token();
    const response = await fetch(`${this.baseUrl()}${path}`, {
      headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
    });
    if (!response.ok) throw new Error(`ServerMind ${path}: HTTP ${response.status}`);
    return (await response.json()) as T;
  }

  dashboardUrl(): string {
    return this.baseUrl();
  }

  mcpUrl(): string {
    return `${this.baseUrl()}/mcp`;
  }
}

class LeasesProvider implements vscode.TreeDataProvider<Lease> {
  private readonly changed = new vscode.EventEmitter<void>();
  readonly onDidChangeTreeData = this.changed.event;

  constructor(private readonly api: Api) {}

  refresh(): void {
    this.changed.fire();
  }

  getTreeItem(element: Lease): vscode.TreeItem {
    const label = `${element.published_server?.alias || "server"} · ${element.mode || "EXCLUSIVE"}`;
    const item = new vscode.TreeItem(label, vscode.TreeItemCollapsibleState.None);
    item.description = `${element.agent?.name || "agent"} · ${element.status}`;
    item.tooltip = `${element.id}\nexpires ${element.expires_at || "unknown"}`;
    item.contextValue = "servermind.lease";
    return item;
  }

  async getChildren(): Promise<Lease[]> {
    try {
      return await this.api.json<Lease[]>("/api/v1/leases?status=ACTIVE");
    } catch {
      return [];
    }
  }
}

class RunsProvider implements vscode.TreeDataProvider<Execution> {
  private readonly changed = new vscode.EventEmitter<void>();
  readonly onDidChangeTreeData = this.changed.event;

  constructor(private readonly api: Api) {}

  refresh(): void {
    this.changed.fire();
  }

  getTreeItem(element: Execution): vscode.TreeItem {
    const item = new vscode.TreeItem(
      element.workflow_name || element.workflow_id || "workflow",
      vscode.TreeItemCollapsibleState.None,
    );
    item.description = `${element.status} · ${element.started_at || ""}`;
    item.tooltip = element.id;
    item.contextValue = "servermind.run";
    return item;
  }

  async getChildren(): Promise<Execution[]> {
    try {
      return await this.api.json<Execution[]>("/api/v1/executions?limit=10");
    } catch {
      return [];
    }
  }
}

export function activate(context: vscode.ExtensionContext): void {
  const api = new Api(context);
  const leases = new LeasesProvider(api);
  const runs = new RunsProvider(api);
  const status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 20);
  status.command = "servermind.refresh";
  status.show();

  const refresh = () => {
    leases.refresh();
    runs.refresh();
    void updateStatus();
  };

  const updateStatus = async () => {
    try {
      const active = await api.json<Lease[]>("/api/v1/leases?status=ACTIVE");
      status.text = `$(server) ServerMind ${active.length} active`;
      status.tooltip = "Active ServerMind leases";
      status.backgroundColor = undefined;
    } catch {
      status.text = "$(server) ServerMind offline";
      status.tooltip = "Cannot reach the ServerMind backend";
    }
  };

  context.subscriptions.push(
    vscode.window.registerTreeDataProvider("servermind.leases", leases),
    vscode.window.registerTreeDataProvider("servermind.runs", runs),
    vscode.commands.registerCommand("servermind.refresh", refresh),
    vscode.commands.registerCommand("servermind.openDashboard", () =>
      vscode.env.openExternal(vscode.Uri.parse(api.dashboardUrl())),
    ),
    vscode.commands.registerCommand("servermind.copyMcpUrl", async () => {
      await vscode.env.clipboard.writeText(api.mcpUrl());
      void vscode.window.showInformationMessage("ServerMind MCP URL copied");
    }),
    status,
  );

  const timer = setInterval(refresh, 30_000);
  context.subscriptions.push({ dispose: () => clearInterval(timer) });
  refresh();
}

export function deactivate(): void {
  // No global resources to release.
}

import * as vscode from "vscode";
import { dashboardSummary, DashboardState, describeFinding } from "./dashboard-state";

interface Row {
  label: string;
  description?: string;
  detail?: string;
  icon?: string;
  action?: vscode.Command;
  children?: Row[];
}

const detailsPerCategory = 100;
const analyze = { title: "Analyze Project", command: "codalume.analyze" };
const setup = { title: "Set Up Project Tools", command: "codalume.setup" };

function findingRow(uri: vscode.Uri, problem: vscode.Diagnostic, relativePath: string): Row {
  const code = String(problem.code ?? "");
  const details = describeFinding(code, relativePath);
  const kind = vscode.DiagnosticSeverity[problem.severity];
  const location = `${relativePath}, line ${problem.range.start.line + 1}`;
  return {
    label: problem.message,
    description: `${code} · ${location}`,
    detail: `${kind}. ${details.title}. ${problem.message}\n${details.reason}\n${details.action}\n${details.fix}\n${location}`,
    icon: problem.severity === vscode.DiagnosticSeverity.Error ? "error" : "symbol-misc",
    action: {
      title: "Open source location", command: "vscode.open", arguments: [uri, { selection: problem.range }],
    },
    children: [
      { label: details.title },
      { label: details.reason },
      { label: details.action },
      { label: details.fix },
    ],
  };
}

function resultRows(folder: vscode.WorkspaceFolder, diagnostics: vscode.DiagnosticCollection) {
  const key = folder.uri.toString();
  const groups = new Map<string, { count: number; entries: Row[] }>();
  let count = 0;
  diagnostics.forEach((uri, problems) => {
    if (vscode.workspace.getWorkspaceFolder(uri)?.uri.toString() !== key) return;
    const relativePath = vscode.workspace.asRelativePath(uri, false).replaceAll("\\", "/");
    for (const problem of problems) {
      const { category } = describeFinding(String(problem.code ?? ""), relativePath);
      const group = groups.get(category) ?? { count: 0, entries: [] };
      group.count++;
      count++;
      if (group.entries.length < detailsPerCategory) group.entries.push(findingRow(uri, problem, relativePath));
      groups.set(category, group);
    }
  });
  const rows: Row[] = [];
  for (const [label, group] of groups) {
    const remaining = group.count - group.entries.length;
    if (remaining) group.entries.push({ label: `${remaining} more in Problems`, action: {
      title: "Show Problems", command: "workbench.actions.view.problems",
    } });
    rows.push({ label, description: String(group.count), children: group.entries, icon: "list-tree" });
  }
  return { rows, count };
}

export function registerDashboard(
  context: vscode.ExtensionContext,
  diagnostics: vscode.DiagnosticCollection,
  selectedFolder: () => vscode.WorkspaceFolder | undefined,
): (folder: vscode.WorkspaceFolder, snapshot: DashboardState) => void {
  const changed = new vscode.EventEmitter<void>();
  const states = new Map<string, DashboardState>();
  const tree = vscode.window.createTreeView<Row>("codalume.project", {
    treeDataProvider: {
      onDidChangeTreeData: changed.event,
      getChildren(row) {
        if (row) return row.children ?? [];
        if (!vscode.workspace.isTrusted) return [{ label: "Trust this workspace to analyze its files", icon: "lock" }];
        const folder = selectedFolder();
        if (!folder) {
          return [{ label: "Choose a project folder to analyze", action: analyze, icon: "folder-opened" }];
        }
        const state = states.get(folder.uri.toString());
        const { rows, count } = resultRows(folder, diagnostics);
        const coverage: Row[] = (state?.coverage ?? []).map((scope) => ({
          label: scope.id.replace(":", " "), description: scope.state, detail: scope.message,
          icon: scope.state === "analyzed" ? "check" : "info",
        }));
        const setupRow = { label: "Set Up Project Tools", action: setup, icon: "tools" };
        const automated = coverage.filter(({ description }) => description === "analyzed").length;
        return [
          { label: folder.name, icon: "folder" },
          { label: dashboardSummary(state, count), icon: state?.state === "partial" ? "warning" : "info" },
          { label: "Analyze Project", action: analyze, icon: "play" },
          ...(coverage.length ? [{
            label: `${automated} of ${coverage.length} checks analyzed`, detail: "Check coverage",
            children: [...coverage, ...(automated < coverage.length ? [setupRow] : [])], icon: "checklist",
          }] : [setupRow]),
          ...rows,
        ];
      },
      getTreeItem(row) {
        const item = new vscode.TreeItem(row.label, row.children?.length
          ? vscode.TreeItemCollapsibleState.Collapsed : vscode.TreeItemCollapsibleState.None);
        item.description = row.description;
        item.tooltip = row.detail ?? row.label;
        item.command = row.action;
        item.accessibilityInformation = { label: [row.label, row.description, row.action?.title].filter(Boolean).join(". ") };
        if (row.icon) item.iconPath = new vscode.ThemeIcon(row.icon);
        return item;
      },
    },
  });
  context.subscriptions.push(changed, tree,
    vscode.window.onDidChangeActiveTextEditor(() => changed.fire()),
    vscode.languages.onDidChangeDiagnostics(() => changed.fire()),
    vscode.workspace.onDidGrantWorkspaceTrust(() => changed.fire()),
    vscode.workspace.onDidChangeWorkspaceFolders(({ removed }) => {
      for (const folder of removed) states.delete(folder.uri.toString());
      changed.fire();
    }),
  );
  return (folder, snapshot) => {
    states.set(folder.uri.toString(), snapshot);
    changed.fire();
  };
}

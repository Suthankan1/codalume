import { realpath } from "node:fs/promises";
import * as vscode from "vscode";
import { AnalysisReport, parseAnalysis, resolveFindingPath } from "./analysis";
import { CoreEnvironment, resolveCore, runVersion } from "./core";
import { CoreCancelled, invokeCore } from "./process";
import { DashboardState } from "./dashboard-state";

const severity = {
  error: vscode.DiagnosticSeverity.Error,
  warning: vscode.DiagnosticSeverity.Warning,
  info: vscode.DiagnosticSeverity.Information,
  hint: vscode.DiagnosticSeverity.Hint,
};

function workspaceKey(folder: vscode.WorkspaceFolder): string {
  return folder.uri.toString();
}

function summarize(report: AnalysisReport, published: number, omitted: number): string {
  const findings = published === 1 ? "1 problem" : `${published} problems`;
  if (report.outcome === "partial") return `Codalume found ${findings} with incomplete coverage. See Codalume output for unavailable checks.`;
  if (report.outcome === "blocked") return "Codalume could not start the selected checks. See Codalume output and run Set Up Project Tools if tools are missing.";
  if (report.outcome === "failed") return "Codalume could not complete the checks. See Codalume output for details.";
  if (omitted) return `Codalume published ${findings}. Rerun analysis after saving changes or restoring moved files.`;
  if (!report.coverage.length) return "Codalume found no supported source files in this folder.";
  return published ? `Codalume found ${findings}.` : "Codalume completed analysis with no findings.";
}

export function registerProjectAnalysis(
  context: vscode.ExtensionContext,
  output: vscode.OutputChannel,
  environmentFor: (folder: vscode.WorkspaceFolder) => CoreEnvironment,
  selectFolder: () => vscode.WorkspaceFolder | undefined,
  problems: vscode.DiagnosticCollection,
  reportState: (folder: vscode.WorkspaceFolder, state: DashboardState) => void,
): void {
  const publishedByFolder = new Map<string, Set<string>>();
  const active = new Map<string, AbortController>();

  function clearFolder(key: string): void {
    for (const uri of publishedByFolder.get(key) ?? []) problems.delete(vscode.Uri.parse(uri));
    publishedByFolder.delete(key);
  }

  context.subscriptions.push(new vscode.Disposable(() => {
    for (const controller of active.values()) controller.abort();
  }), vscode.workspace.onDidChangeWorkspaceFolders((event) => {
    for (const folder of event.removed) {
      const key = workspaceKey(folder);
      active.get(key)?.abort();
      clearFolder(key);
    }
    if (event.added.length) {
      for (const [key, entries] of publishedByFolder) {
        for (const uri of entries) {
          const file = vscode.Uri.parse(uri);
          if (vscode.workspace.getWorkspaceFolder(file)?.uri.toString() === key) continue;
          problems.delete(file);
          entries.delete(uri);
        }
      }
    }
  }), vscode.workspace.onDidChangeTextDocument((event) => {
    if (event.contentChanges.length) problems.delete(event.document.uri);
  }), vscode.commands.registerCommand("codalume.analyze", async () => {
    if (!vscode.workspace.isTrusted) {
      void vscode.window.showInformationMessage("Trust this workspace before running Codalume analysis.");
      return { state: "untrusted" };
    }
    const folder = selectFolder() ?? await vscode.window.showWorkspaceFolderPick();
    if (!folder) return { state: "cancelled" };
    const key = workspaceKey(folder);
    if (active.has(key)) {
      void vscode.window.showInformationMessage("Codalume is already analyzing this folder.");
      return { state: "busy" };
    }
    const controller = new AbortController();
    active.set(key, controller);
    clearFolder(key);
    reportState(folder, { state: "running" });
    let snapshot: DashboardState = { state: "failed" };
    try {
      snapshot = await vscode.window.withProgress({
        location: vscode.ProgressLocation.Notification, title: `Codalume is analyzing ${folder.name}`, cancellable: true,
      }, async (_progress, token) => {
        const cancellation = token.onCancellationRequested(() => controller.abort());
        const changed = new Set(vscode.workspace.textDocuments.filter(({ isDirty }) => isDirty).map(({ uri }) => uri.toString()));
        const edits = vscode.workspace.onDidChangeTextDocument(({ document, contentChanges }) => {
          if (contentChanges.length) changed.add(document.uri.toString());
        });
        function checkActive(): void {
          if (token.isCancellationRequested || controller.signal.aborted || !vscode.workspace.isTrusted) throw new CoreCancelled();
        }
        try {
          const core = await resolveCore(environmentFor(folder), (executable, path) => {
            checkActive();
            return runVersion(executable, path, undefined, controller.signal);
          });
          checkActive();
          if (core.state !== "ready") {
            void vscode.window.showWarningMessage(core.message);
            return { state: core.state };
          }
          const root = folder.uri.fsPath;
          const canonicalRoot = await realpath(root);
          checkActive();
          const report = parseAnalysis(await invokeCore(core.executable, ["analyze", "--format=json-v1"], root, {
            timeoutMs: 120_000, maxBytes: 48 * 1024 * 1024, signal: controller.signal,
          }));
          checkActive();
          if (report.outcome === "cancelled") throw new CoreCancelled();
          const paths = new Map<string, vscode.Uri | undefined>();
          const entries = new Map<string, [vscode.Uri, vscode.Diagnostic[]]>();
          for (const finding of report.findings) {
            if (!paths.has(finding.path)) {
              checkActive();
              const file = await resolveFindingPath(root, canonicalRoot, finding.path);
              paths.set(finding.path, file ? vscode.Uri.file(file) : undefined);
            }
            const uri = paths.get(finding.path);
            if (!uri || vscode.workspace.getWorkspaceFolder(uri)?.uri.toString() !== key) continue;
            const fileKey = uri.toString();
            const entry = entries.get(fileKey) ?? [uri, []];
            const range = new vscode.Range(finding.line - 1, finding.column - 1, finding.endLine - 1, finding.endColumn - 1);
            const diagnostic = new vscode.Diagnostic(range, finding.message, severity[finding.severity]);
            diagnostic.source = "Codalume";
            diagnostic.code = finding.code;
            entry[1].push(diagnostic);
            entries.set(fileKey, entry);
          }
          checkActive();
          for (const [fileKey, [uri]] of entries) {
            if (changed.has(fileKey) || vscode.workspace.getWorkspaceFolder(uri)?.uri.toString() !== key) entries.delete(fileKey);
          }
          problems.set([...entries.values()]);
          publishedByFolder.set(key, new Set(entries.keys()));
          const count = [...entries.values()].reduce((sum, [, findings]) => sum + findings.length, 0);
          const omitted = report.findings.length - count;
          const message = summarize(report, count, omitted);
          output.appendLine(message);
          for (const scope of report.coverage) output.appendLine(`${scope.id} (${scope.state}) ${scope.message}`);
          if (report.outcome !== "completed" || omitted) {
            void vscode.window.showWarningMessage(message);
            output.show(true);
          } else {
            void vscode.window.showInformationMessage(message);
          }
          return { state: report.outcome, coverage: report.coverage, published: count, omitted };
        } finally {
          cancellation.dispose();
          edits.dispose();
        }
      });
      return snapshot;
    } catch (error) {
      clearFolder(key);
      if (error instanceof CoreCancelled) {
        void vscode.window.showInformationMessage(error.message);
        snapshot = { state: "cancelled" };
        return snapshot;
      }
      void vscode.window.showWarningMessage("Codalume did not produce a usable analysis result. Try again or select a smaller project folder.");
      return snapshot;
    } finally {
      active.delete(key);
      if (vscode.workspace.workspaceFolders?.some((current) => workspaceKey(current) === key)) {
        reportState(folder, snapshot);
      }
    }
  }));
}

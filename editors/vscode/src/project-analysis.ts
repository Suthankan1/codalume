import { realpath } from "node:fs/promises";
import { relative, sep } from "node:path";
import * as vscode from "vscode";
import { AnalysisReport, parseAnalysis, resolveFindingPath } from "./analysis";
import { CoreEnvironment, resolveCore, runVersion } from "./core";
import { CoreCancelled, invokeCore } from "./process";
import { DashboardState } from "./dashboard-state";
import { SavedAnalysis, supportedSavedSource } from "./saved-analysis";

type Scope = { kind: "project" | "changed" } | { kind: "file"; uri: vscode.Uri };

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
  const active = new Map<string, { controller: AbortController; live: boolean }>();

  function removeFile(uri: vscode.Uri): void {
    problems.delete(uri);
    const file = uri.toString();
    for (const entries of publishedByFolder.values()) entries.delete(file);
  }

  function canAnalyzeDocument(uri: vscode.Uri): boolean {
    return uri.scheme === "file" && supportedSavedSource(uri.fsPath) &&
      !vscode.workspace.textDocuments.some((document) => document.uri.toString() === uri.toString() && document.isDirty);
  }

  function liveEnabled(uri: vscode.Uri): boolean {
    return vscode.workspace.isTrusted && vscode.workspace.getConfiguration("codalume", uri).get("liveAnalysis", false);
  }

  const saved = new SavedAnalysis<vscode.Uri>(async (uri, signal) => {
    if (signal.aborted || !liveEnabled(uri) || !canAnalyzeDocument(uri)) return;
    const folder = vscode.workspace.getWorkspaceFolder(uri);
    if (folder) await analyzeFolder(folder, { kind: "file", uri }, signal);
  });

  function clearFolder(key: string): void {
    for (const uri of publishedByFolder.get(key) ?? []) problems.delete(vscode.Uri.parse(uri));
    publishedByFolder.delete(key);
  }

  context.subscriptions.push(new vscode.Disposable(() => {
    saved.cancelAll();
    for (const { controller } of active.values()) controller.abort();
  }), vscode.workspace.onDidChangeWorkspaceFolders((event) => {
    for (const folder of event.removed) {
      const key = workspaceKey(folder);
      active.get(key)?.controller.abort();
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
    if (!event.contentChanges.length) return;
    saved.cancel(event.document.uri.toString());
    removeFile(event.document.uri);
  }), vscode.workspace.onDidSaveTextDocument(({ uri }) => {
    if (liveEnabled(uri) && canAnalyzeDocument(uri)) saved.schedule(uri.toString(), uri);
  }), vscode.workspace.onDidRenameFiles(({ files }) => {
    for (const { oldUri } of files) {
      saved.cancel(oldUri.toString());
      removeFile(oldUri);
    }
  }), vscode.workspace.onDidDeleteFiles(({ files }) => {
    for (const uri of files) {
      saved.cancel(uri.toString());
      removeFile(uri);
    }
  }), vscode.workspace.onDidChangeConfiguration((event) => {
    if (event.affectsConfiguration("codalume.liveAnalysis")) saved.cancelAll();
  }), vscode.commands.registerCommand("codalume.analyze", () => analyzeSelected({ kind: "project" })),
    vscode.commands.registerCommand("codalume.analyzeChanged", () => analyzeSelected({ kind: "changed" })),
    vscode.commands.registerCommand("codalume.analyzeFile", async () => {
      const uri = vscode.window.activeTextEditor?.document.uri;
      if (!uri || !canAnalyzeDocument(uri) || !vscode.workspace.getWorkspaceFolder(uri)) {
        void vscode.window.showInformationMessage("Open and save a supported source file before analyzing it.");
        return { state: "unavailable" };
      }
      return await analyzeSelected({ kind: "file", uri });
    }),
  );

  async function analyzeSelected(scope: Scope) {
    if (!vscode.workspace.isTrusted) {
      void vscode.window.showInformationMessage("Trust this workspace before running Codalume analysis.");
      return { state: "untrusted" };
    }
    const folder = scope.kind === "file" ? vscode.workspace.getWorkspaceFolder(scope.uri) :
      selectFolder() ?? await vscode.window.showWorkspaceFolderPick();
    return folder ? await analyzeFolder(folder, scope) : { state: "cancelled" };
  }

  async function analyzeFolder(folder: vscode.WorkspaceFolder, scope: Scope, queuedSignal?: AbortSignal) {
    const key = workspaceKey(folder);
    const current = active.get(key);
    if (current && (queuedSignal || !current.live)) {
      if (!queuedSignal) void vscode.window.showInformationMessage("Codalume is already analyzing this folder.");
      return { state: "busy" };
    }
    current?.controller.abort();
    const controller = new AbortController();
    const abort = () => controller.abort();
    queuedSignal?.addEventListener("abort", abort, { once: true });
    if (queuedSignal?.aborted) controller.abort();
    active.set(key, { controller, live: Boolean(queuedSignal) });
    const file = scope.kind === "file" ? scope.uri : undefined;
    if (file) removeFile(file);
    else clearFolder(key);
    const wide = scope.kind !== "file";
    const progressScope = scope.kind === "changed" ? "changed files" : "project";
    if (wide) reportState(folder, { state: "running", scope: progressScope });
    let snapshot: DashboardState = { state: "failed" };
    try {
      const analyze = async () => {
        const changed = new Set(vscode.workspace.textDocuments.filter(({ isDirty }) => isDirty).map(({ uri }) => uri.toString()));
        const edits = vscode.workspace.onDidChangeTextDocument(({ document, contentChanges }) => {
          if (contentChanges.length) changed.add(document.uri.toString());
        });
        function checkActive(): void {
          if (controller.signal.aborted || active.get(key)?.controller !== controller || !vscode.workspace.isTrusted ||
              (file && !canAnalyzeDocument(file))) throw new CoreCancelled();
        }
        try {
          const core = await resolveCore(environmentFor(folder), (executable, path) => {
            checkActive();
            return runVersion(executable, path, undefined, controller.signal);
          });
          checkActive();
          if (core.state !== "ready") {
            if (!queuedSignal) void vscode.window.showWarningMessage(core.message);
            return { state: core.state };
          }
          const root = folder.uri.fsPath;
          const canonicalRoot = await realpath(root);
          checkActive();
          const args = ["analyze", "--format=json-v1"];
          if (file) args.push(`--file=${relative(root, file.fsPath).split(sep).join("/")}`);
          if (scope.kind === "changed") args.push("--changed");
          const report = parseAnalysis(await invokeCore(core.executable, args, root, {
            timeoutMs: queuedSignal ? 30_000 : 120_000, maxBytes: 48 * 1024 * 1024, signal: controller.signal,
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
            if (!uri || (file && file.toString() !== uri.toString()) || vscode.workspace.getWorkspaceFolder(uri)?.uri.toString() !== key) continue;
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
          const published = publishedByFolder.get(key) ?? new Set<string>();
          for (const fileKey of entries.keys()) published.add(fileKey);
          publishedByFolder.set(key, published);
          const count = [...entries.values()].reduce((sum, [, findings]) => sum + findings.length, 0);
          const omitted = report.findings.length - count;
          const message = summarize(report, count, omitted);
          output.appendLine(message);
          for (const scope of report.coverage) output.appendLine(`${scope.id} (${scope.state}) ${scope.message}`);
          if (!queuedSignal && (report.outcome !== "completed" || omitted)) {
            void vscode.window.showWarningMessage(message);
            output.show(true);
          } else if (!queuedSignal) {
            void vscode.window.showInformationMessage(message);
          }
          return { state: report.outcome, coverage: report.coverage, published: count, omitted };
        } finally {
          edits.dispose();
        }
      };
      snapshot = queuedSignal ? await analyze() : await vscode.window.withProgress({
        location: vscode.ProgressLocation.Notification, title: `Codalume is analyzing ${folder.name}`, cancellable: true,
      }, async (_progress, token) => {
        const cancellation = token.onCancellationRequested(abort);
        if (token.isCancellationRequested) abort();
        try {
          return await analyze();
        } finally {
          cancellation.dispose();
        }
      });
      return snapshot;
    } catch (error) {
      if (error instanceof CoreCancelled) {
        if (!queuedSignal) void vscode.window.showInformationMessage(error.message);
        snapshot = { state: "cancelled" };
        return snapshot;
      }
      if (!queuedSignal) void vscode.window.showWarningMessage("Codalume could not analyze this selection. Check project setup and whether the source is included.");
      return snapshot;
    } finally {
      queuedSignal?.removeEventListener("abort", abort);
      if (active.get(key)?.controller === controller) {
        active.delete(key);
        if (wide && vscode.workspace.workspaceFolders?.some((current) => workspaceKey(current) === key)) {
          reportState(folder, { ...snapshot, scope: progressScope });
        }
      }
    }
  }
}

import { randomUUID } from "node:crypto";
import { basename, relative, sep } from "node:path";
import * as vscode from "vscode";
import { CoreEnvironment, resolveCore, runVersion } from "./core";
import { applied, Improvement, parsePreview, Preview } from "./improvement";
import { CoreCancelled, invokeCore } from "./process";

const scheme = "codalume-review";
const operations: { label: string; operation: Improvement }[] = [
  { label: "Safe lint fixes", operation: "fix" },
  { label: "Format file", operation: "format" },
  { label: "Safe lint fixes and formatting", operation: "both" },
];

interface Review {
  folder: vscode.WorkspaceFolder;
  source: vscode.Uri;
  operation: Improvement;
  path: string;
  original: vscode.Uri;
  updated: vscode.Uri;
  preview: Extract<Preview, { state: "preview" }>;
  stale: boolean;
}

export function registerReview(
  context: vscode.ExtensionContext,
  environmentFor: (folder: vscode.WorkspaceFolder) => CoreEnvironment,
): void {
  let review: Review | undefined;
  let active: AbortController | undefined;
  let activeSource: string | undefined;

  function dirty(source: string): boolean {
    return vscode.workspace.textDocuments.some((document) => document.uri.toString() === source && document.isDirty);
  }

  function selectedReview(): Review | undefined {
    const tab = vscode.window.tabGroups.activeTabGroup.activeTab?.input;
    if (review && tab instanceof vscode.TabInputTextDiff && tab.modified.toString() === review.updated.toString()) return review;
  }

  function updateAvailability(): void {
    const selected = selectedReview();
    const enabled = Boolean(selected?.preview.writable && !selected.stale && vscode.workspace.isTrusted && !active);
    void vscode.commands.executeCommand("setContext", "codalume.reviewCanApply", enabled);
  }

  function checkAvailable(folder: vscode.WorkspaceFolder, source: vscode.Uri, controller: AbortController): void {
    if (controller.signal.aborted) throw new CoreCancelled();
    const current = vscode.workspace.getWorkspaceFolder(source);
    if (!vscode.workspace.isTrusted || current?.uri.toString() !== folder.uri.toString() ||
        dirty(source.toString())) throw new Error("Save the source and retry from a trusted workspace folder.");
  }

  async function run(folder: vscode.WorkspaceFolder, source: vscode.Uri, file: string,
    operation: Improvement, token?: string) {
    if (active) throw new Error("A Codalume review operation is already active.");
    const controller = new AbortController();
    active = controller;
    activeSource = source.toString();
    try {
      return await vscode.window.withProgress({
        location: vscode.ProgressLocation.Notification,
        title: token ? "Applying reviewed Codalume change" : "Preparing Codalume diff",
        cancellable: true,
      }, async (_progress, cancellation) => {
        const subscription = cancellation.onCancellationRequested(() => controller.abort());
        if (cancellation.isCancellationRequested) controller.abort();
        try {
          checkAvailable(folder, source, controller);
          const core = await resolveCore(environmentFor(folder), (executable, path) => {
            checkAvailable(folder, source, controller);
            return runVersion(executable, path, undefined, controller.signal);
          });
          checkAvailable(folder, source, controller);
          if (core.state !== "ready") throw new Error(core.message);
          const args = ["improve", `--file=${file}`, `--operation=${operation}`, "--format=json-v1"];
          if (token) args.push(`--apply=${token}`);
          return await invokeCore(core.executable, args, folder.uri.fsPath, {
            timeoutMs: 60_000, maxBytes: 24 * 1024 * 1024, signal: controller.signal,
          });
        } finally {
          subscription.dispose();
        }
      });
    } finally {
      active = undefined;
      activeSource = undefined;
    }
  }

  context.subscriptions.push(vscode.workspace.registerTextDocumentContentProvider(scheme, {
    provideTextDocumentContent(uri) {
      if (uri.toString() === review?.original.toString()) return review.preview.before;
      if (uri.toString() === review?.updated.toString()) return review.preview.after;
      return "This Codalume preview has expired.";
    },
  }), vscode.workspace.onDidChangeTextDocument((event) => {
    if (!event.contentChanges.length) return;
    const uri = event.document.uri.toString();
    if (uri === review?.source.toString()) {
      review.stale = true;
      updateAvailability();
    }
    if (uri === activeSource && event.document.isDirty) active?.abort();
  }), vscode.workspace.onDidChangeWorkspaceFolders(({ removed }) => {
    if (review && removed.some((folder) => folder.uri.toString() === review?.folder.uri.toString())) review.stale = true;
    if (activeSource && !vscode.workspace.getWorkspaceFolder(vscode.Uri.parse(activeSource))) active?.abort();
    updateAvailability();
  }), vscode.window.tabGroups.onDidChangeTabs(updateAvailability),
    vscode.window.tabGroups.onDidChangeTabGroups(updateAvailability), new vscode.Disposable(() => active?.abort()), vscode.commands.registerCommand("codalume.previewImprovement", async () => {
    if (!vscode.workspace.isTrusted) {
      void vscode.window.showWarningMessage("Trust this workspace to preview Codalume improvements.");
      return { state: "untrusted" };
    }
    const document = vscode.window.activeTextEditor?.document;
    const folder = document && vscode.workspace.getWorkspaceFolder(document.uri);
    if (!document || !folder || folder.uri.scheme !== "file" || document.uri.scheme !== "file" ||
        !document.uri.path.endsWith(".py") || document.isDirty) {
      void vscode.window.showWarningMessage("Open and save a Python file in a trusted local workspace to preview a change.");
      return { state: "unavailable" };
    }
    const selected = await vscode.window.showQuickPick(operations, { title: "Choose a Codalume improvement" });
    if (!selected) return { state: "cancelled" };
    const source = document.uri;
    const file = relative(folder.uri.fsPath, source.fsPath).split(sep).join("/");
    try {
      const preview = parsePreview(await run(folder, source, file, selected.operation), selected.operation, file);
      if (preview.state === "clean") {
        void vscode.window.showInformationMessage("Codalume found no changes for this operation.");
        return preview;
      }
      if (dirty(source.toString())) throw new Error("The selected buffer contains unsaved changes.");
      const id = randomUUID();
      const original = vscode.Uri.from({ scheme, authority: id, path: `/original/${basename(source.fsPath)}` });
      const updated = vscode.Uri.from({ scheme, authority: id, path: `/proposed/${basename(source.fsPath)}` });
      review = { folder, source, operation: selected.operation, path: file, original, updated, preview, stale: false };
      await vscode.commands.executeCommand("vscode.diff", original, updated, `Codalume: ${basename(source.fsPath)}`);
      updateAvailability();
      if (preview.writable) {
        void vscode.window.showInformationMessage("Review the diff, then run Codalume: Apply Reviewed Change.");
      } else {
        void vscode.window.showInformationMessage("This platform supports Codalume previews. Guarded writes are unavailable.");
      }
      return { state: "preview", writable: preview.writable };
    } catch (error) {
      if (error instanceof CoreCancelled) return { state: "cancelled" };
      void vscode.window.showWarningMessage("Codalume could not preview this file. Check project setup and file exclusions.");
      return { state: "failed" };
    }
  }), vscode.commands.registerCommand("codalume.applyImprovement", async () => {
    const selected = selectedReview();
    if (!selected) {
      void vscode.window.showInformationMessage("Open a Codalume review diff before applying a change.");
      return { state: "unavailable" };
    }
    if (!selected.preview.writable || !vscode.workspace.isTrusted || selected.stale || dirty(selected.source.toString())) {
      void vscode.window.showWarningMessage("Guarded apply is unavailable for this preview. Save the source and generate a fresh diff on a supported platform.");
      return { state: "unavailable" };
    }
    const approval = await vscode.window.showWarningMessage(`Apply the reviewed change to ${basename(selected.path)}?`, {
      modal: true, detail: "Codalume will verify the source identity and the exact reviewed bytes before writing.",
    }, "Apply Change");
    if (approval !== "Apply Change") return { state: "cancelled" };
    if (selectedReview() !== selected || selected.stale || dirty(selected.source.toString())) return { state: "unavailable" };
    selected.stale = true;
    updateAvailability();
    try {
      const result = await run(selected.folder, selected.source, selected.path, selected.operation, selected.preview.token);
      if (!applied(result, selected.operation, selected.path)) {
        void vscode.window.showWarningMessage("Codalume could not confirm the write. Check the source and generate a fresh diff.");
        return { state: "failed" };
      }
    } catch (error) {
      void vscode.window.showWarningMessage("Codalume could not confirm the write. Check the source and generate a fresh diff.");
      return { state: error instanceof CoreCancelled ? "cancelled" : "failed" };
    }
    void vscode.window.showInformationMessage("Codalume applied the reviewed change.");
    try {
      await vscode.window.showTextDocument(selected.source);
      await vscode.commands.executeCommand("codalume.analyze");
    } catch {
      void vscode.window.showWarningMessage("The change was applied. Run Codalume analysis to refresh diagnostics.");
    }
    return { state: "applied" };
  }));
}

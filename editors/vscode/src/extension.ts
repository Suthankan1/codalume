import * as vscode from "vscode";
import { checkCore, CoreEnvironment, CoreStatus, resolveCore, runVersion } from "./core";
import { CoreCancelled, invokeCore } from "./process";
import { registerFormatter } from "./formatter";
import { registerDashboard } from "./dashboard";
import { registerProjectAnalysis } from "./project-analysis";
import { registerReview } from "./review";
import { setupProject } from "./setup";

function selectedFolder(): vscode.WorkspaceFolder | undefined {
  const selected = vscode.window.activeTextEditor?.document.uri;
  const activeFolder = selected && vscode.workspace.getWorkspaceFolder(selected);
  const folders = vscode.workspace.workspaceFolders ?? [];
  return activeFolder ?? (folders.length === 1 ? folders[0] : undefined);
}

function coreEnvironment(context: vscode.ExtensionContext, folder: vscode.WorkspaceFolder): CoreEnvironment {
  return {
    extensionPath: context.extensionPath,
    workspacePath: folder.uri.fsPath,
    trusted: vscode.workspace.isTrusted,
    localDesktop: folder.uri.scheme === "file" && vscode.env.uiKind === vscode.UIKind.Desktop && !vscode.env.remoteName,
    platform: process.platform,
    arch: process.arch,
  };
}

export function activate(context: vscode.ExtensionContext): void {
  const activeSetup = new Map<string, AbortController>();
  const output = vscode.window.createOutputChannel("Codalume");
  const problems = vscode.languages.createDiagnosticCollection("codalume");
  const showAnalysis = registerDashboard(context, problems, selectedFolder);
  registerProjectAnalysis(context, output, (folder) => coreEnvironment(context, folder), selectedFolder, problems, showAnalysis);
  registerReview(context, (folder) => coreEnvironment(context, folder));
  registerFormatter(context, output, (folder) => coreEnvironment(context, folder));
  context.subscriptions.push(output, problems, new vscode.Disposable(() => {
    for (const task of activeSetup.values()) task.abort();
  }));
  context.subscriptions.push(vscode.workspace.onDidChangeWorkspaceFolders((event) => {
    for (const folder of event.removed) activeSetup.get(folder.uri.toString())?.abort();
  }));
  context.subscriptions.push(vscode.commands.registerCommand("codalume.status", async () => {
    let status: CoreStatus;
    const folder = selectedFolder();
    if (!vscode.workspace.isTrusted) {
      status = { state: "untrusted", message: "Trust this workspace before running Codalume." };
    } else if (!folder) {
      status = { state: "unsupported", message: "Open a project folder or select an editor in the intended workspace." };
    } else {
      status = await checkCore(coreEnvironment(context, folder), (executable, path) => {
        if (!vscode.workspace.isTrusted) throw new CoreCancelled();
        return runVersion(executable, path);
      });
    }
    void vscode.window.showInformationMessage(status.message);
    return status;
  }));
  context.subscriptions.push(vscode.commands.registerCommand("codalume.setup", async (mode?: unknown) => {
    if (!vscode.workspace.isTrusted) {
      void vscode.window.showInformationMessage("Trust this workspace before setting up Codalume.");
      return { state: "untrusted" };
    }
    const folder = selectedFolder() ?? await vscode.window.showWorkspaceFolderPick();
    if (!folder) return { state: "declined" };
    const key = folder.uri.toString();
    if (activeSetup.has(key)) {
      void vscode.window.showInformationMessage("Codalume is already setting up this folder.");
      return { state: "busy" };
    }
    const controller = new AbortController();
    activeSetup.set(key, controller);
    try {
      return await vscode.window.withProgress({
        location: vscode.ProgressLocation.Notification, title: "Codalume project setup", cancellable: true,
      }, async (progress, token) => {
        const cancellation = token.onCancellationRequested(() => controller.abort());
        if (token.isCancellationRequested) controller.abort();
        try {
          const environment = coreEnvironment(context, folder);
          const core = await resolveCore(environment, (executable, path) => {
            if (!vscode.workspace.isTrusted || controller.signal.aborted) throw new CoreCancelled();
            return runVersion(executable, path);
          });
          if (!vscode.workspace.isTrusted || controller.signal.aborted) throw new CoreCancelled();
          if (core.state !== "ready") {
            void vscode.window.showWarningMessage(core.message);
            return { state: core.state };
          }
          const setup = await setupProject(async (args) => {
            if (!vscode.workspace.isTrusted || controller.signal.aborted) throw new CoreCancelled();
            const timeoutMs = args.includes("--yes") ? 420_000 : 30_000;
            return invokeCore(core.executable, args, folder.uri.fsPath, {
              timeoutMs, maxBytes: 1024 * 1024, signal: controller.signal,
            });
          }, async (downloads) => {
            const detail = downloads.map(({ tool, bytes }) => `${tool} (${bytes.toLocaleString()} bytes)`).join("\n");
            const decision = await vscode.window.showWarningMessage("Prepare tools for this project?", {
              modal: true, detail,
            }, "Download tools", "Use offline mode");
            if (decision === "Download tools") return "download";
            if (decision === "Use offline mode") return "offline";
            return "decline";
          }, (message) => progress.report({ message }), mode === "offline");
          output.appendLine(`Setup for ${folder.name}: ${setup.state}`);
          for (const scope of [...setup.attempts, ...setup.coverage]) {
            output.appendLine(`${scope.id} (${scope.state}) ${scope.message}`);
          }
          if (setup.state === "partial") {
            void vscode.window.showWarningMessage("Some Codalume checks are unavailable. Review the Codalume output and retry setup if needed.");
            output.show(true);
          } else if (setup.state === "ready") {
            void vscode.window.showInformationMessage("Codalume project tools are ready.");
          }
          return setup;
        } finally {
          cancellation.dispose();
        }
      });
    } catch (error) {
      if (error instanceof CoreCancelled) {
        void vscode.window.showInformationMessage(error.message);
        return { state: "cancelled" };
      }
      void vscode.window.showWarningMessage("Codalume setup could not finish. Retry setup or use offline mode with cached tools.");
      return { state: "failed" };
    } finally {
      activeSetup.delete(key);
    }
  }));
}

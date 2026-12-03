import { relative, sep } from "node:path";
import * as vscode from "vscode";
import { CoreEnvironment, resolveCore, runVersion } from "./core";
import { CoreCancelled, invokeCore } from "./process";

const extensionId = "codalume.codalume";
const maxBytes = 8 * 1024 * 1024;

export function registerFormatter(
  context: vscode.ExtensionContext,
  output: vscode.OutputChannel,
  environmentFor: (folder: vscode.WorkspaceFolder) => CoreEnvironment,
): void {
  const options = { language: "python", scheme: "file" };
  const running = new Map<string, AbortController>();
  const notified = new Set<string>();
  function selected(document: vscode.TextDocument): boolean {
    return vscode.workspace.getConfiguration("editor", { uri: document.uri, languageId: document.languageId })
      .get<string>("defaultFormatter")?.toLowerCase() === extensionId;
  }

  function reportFailure(message: string): void {
    output.appendLine(message);
    if (notified.has(message)) return;
    notified.add(message);
    void vscode.window.showWarningMessage(message);
  }

  context.subscriptions.push(new vscode.Disposable(() => {
    for (const controller of running.values()) controller.abort();
  }), vscode.languages.registerDocumentFormattingEditProvider(options, {
    async provideDocumentFormattingEdits(document, _formatOptions, token) {
      if (token.isCancellationRequested || !selected(document)) return [];
      const folder = vscode.workspace.getWorkspaceFolder(document.uri);
      if (!folder || !vscode.workspace.isTrusted || !environmentFor(folder).localDesktop ||
          !/\.pyi?$/.test(document.uri.fsPath)) {
        reportFailure("Codalume formatting requires a supported Python file in a trusted local workspace.");
        return [];
      }
      const workspaceId = folder.uri.toString();
      const key = document.uri.toString();
      running.get(key)?.abort();
      const controller = new AbortController();
      running.set(key, controller);
      const subscription = token.onCancellationRequested(() => controller.abort());
      const version = document.version;
      const original = document.getText();
      const input = Buffer.from(original, "utf8");
      function checkActive(): void {
        if (token.isCancellationRequested || controller.signal.aborted || document.isClosed ||
            document.version !== version || !vscode.workspace.isTrusted || !selected(document) ||
            vscode.workspace.getWorkspaceFolder(document.uri)?.uri.toString() !== workspaceId) {
          throw new CoreCancelled();
        }
      }
      try {
        if (input.length > maxBytes || input.toString("utf8") !== original) {
          reportFailure("Codalume formatting requires a UTF-8 buffer of at most 8 MiB.");
          return [];
        }
        const core = await resolveCore(environmentFor(folder), (executable, path) => {
          checkActive();
          return runVersion(executable, path, undefined, controller.signal);
        });
        checkActive();
        if (core.state !== "ready") {
          reportFailure(core.message);
          return [];
        }
        const root = folder.uri.fsPath;
        const path = relative(root, document.uri.fsPath).split(sep).join("/");
        const result = await invokeCore(core.executable, ["format-buffer", `--file=${path}`], root, {
          timeoutMs: 25_000, maxBytes: maxBytes + 64 * 1024, signal: controller.signal, input,
        });
        checkActive();
        if (result.code !== 0) {
          reportFailure("Codalume could not format this buffer. Check file exclusions, Python syntax, and project setup.");
          return [];
        }
        if (result.stdout === original) return [];
        return [vscode.TextEdit.replace(new vscode.Range(document.positionAt(0), document.positionAt(original.length)), result.stdout)];
      } catch (error) {
        if (!(error instanceof CoreCancelled)) reportFailure("Codalume formatting did not finish. See Codalume output and retry.");
        return [];
      } finally {
        subscription.dispose();
        if (running.get(key) === controller) running.delete(key);
      }
    },
  }));
}

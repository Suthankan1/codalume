import * as vscode from "vscode";
import { checkCore, CoreStatus } from "./core";

export function activate(context: vscode.ExtensionContext): void {
  context.subscriptions.push(vscode.commands.registerCommand("codalume.status", async () => {
    let status: CoreStatus;
    const selected = vscode.window.activeTextEditor?.document.uri;
    const activeFolder = selected && vscode.workspace.getWorkspaceFolder(selected);
    const folders = vscode.workspace.workspaceFolders ?? [];
    const folder = activeFolder ?? (folders.length === 1 ? folders[0] : undefined);
    if (!vscode.workspace.isTrusted) {
      status = { state: "untrusted", message: "Trust this workspace before running Codalume." };
    } else if (!folder) {
      status = { state: "unsupported", message: "Open a project folder or select an editor in the intended workspace." };
    } else {
      status = await checkCore({
        extensionPath: context.extensionPath,
        workspacePath: folder.uri.fsPath,
        trusted: vscode.workspace.isTrusted,
        localDesktop: folder.uri.scheme === "file" && vscode.env.uiKind === vscode.UIKind.Desktop && !vscode.env.remoteName,
        platform: process.platform,
        arch: process.arch,
      });
    }
    void vscode.window.showInformationMessage(status.message);
    return status;
  }));
}

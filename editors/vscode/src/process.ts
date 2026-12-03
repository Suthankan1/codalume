import { spawn } from "node:child_process";
import { delimiter, isAbsolute, join, relative, resolve, sep } from "node:path";

export interface CoreResult {
  readonly code: number;
  readonly stdout: string;
  readonly stderr: string;
}

export interface CoreOptions {
  readonly timeoutMs: number;
  readonly maxBytes: number;
  readonly signal?: AbortSignal;
  readonly emptyPath?: boolean;
  readonly input?: Buffer;
}

const allowedEnvironment = new Set([
  "HOME", "USERPROFILE", "SYSTEMROOT", "WINDIR", "LOCALAPPDATA", "XDG_CACHE_HOME",
  "TMP", "TEMP", "TMPDIR", "SSL_CERT_FILE", "SSL_CERT_DIR",
]);

function environment(workspacePath: string, emptyPath: boolean): NodeJS.ProcessEnv {
  const entries = Object.entries(process.env);
  const approved = Object.fromEntries(entries.filter(([name]) => allowedEnvironment.has(name.toUpperCase())));
  const path = entries.find(([name]) => name.toUpperCase() === "PATH")?.[1] ?? "";
  const workspace = resolve(workspacePath);
  const trustedPath = path.split(delimiter).filter((entry) => {
    if (!isAbsolute(entry) || entry.startsWith("\\\\")) return false;
    const child = relative(workspace, resolve(entry));
    return child === ".." || child.startsWith(`..${sep}`) || isAbsolute(child);
  });
  return { ...approved, PATH: emptyPath ? "" : trustedPath.join(delimiter), NO_COLOR: "1" };
}

export class CoreCancelled extends Error {
  constructor() { super("Codalume was cancelled."); }
}

export function invokeCore(
  executable: string,
  args: readonly string[],
  workspacePath: string,
  options: CoreOptions,
): Promise<CoreResult> {
  if (options.signal?.aborted) return Promise.reject(new CoreCancelled());
  return new Promise((complete, reject) => {
    const child = spawn(executable, args, {
      cwd: workspacePath,
      env: environment(workspacePath, options.emptyPath ?? false),
      shell: false,
      stdio: [options.input === undefined ? "ignore" : "pipe", "pipe", "pipe"],
      windowsHide: true,
    });
    const stdout: Buffer[] = [];
    const stderr: Buffer[] = [];
    let bytes = 0;
    let failure: Error | undefined;
    let killTimer: NodeJS.Timeout | undefined;
    const timer = setTimeout(() => stop(new Error("Codalume did not finish in time.")), options.timeoutMs);

    function stop(error: Error): void {
      if (failure) return;
      failure = error;
      clearTimeout(timer);
      const systemRoot = process.env.SystemRoot ?? process.env.SYSTEMROOT;
      if (process.platform === "win32" && systemRoot && isAbsolute(systemRoot) && child.pid) {
        const cancel = spawn(join(systemRoot, "System32", "taskkill.exe"), ["/PID", String(child.pid), "/T", "/F"], {
          shell: false, stdio: "ignore", windowsHide: true,
        });
        cancel.once("error", () => child.kill("SIGKILL"));
        cancel.once("exit", (code) => { if (code !== 0) child.kill("SIGKILL"); });
      } else {
        child.kill("SIGINT");
      }
      killTimer = setTimeout(() => child.kill("SIGKILL"), 5000);
    }

    function collect(destination: Buffer[], chunk: Buffer): void {
      if (failure) return;
      bytes += chunk.length;
      if (bytes > options.maxBytes) stop(new Error("Codalume exceeded its output limit."));
      else destination.push(chunk);
    }

    const abort = () => stop(new CoreCancelled());
    options.signal?.addEventListener("abort", abort, { once: true });
    if (options.signal?.aborted) abort();
    if (options.input !== undefined) {
      child.stdin?.on("error", (error: NodeJS.ErrnoException) => {
        if (error.code !== "EPIPE") stop(error);
      });
      child.stdin?.end(options.input);
    }
    child.stdout?.on("data", (chunk: Buffer) => collect(stdout, chunk));
    child.stderr?.on("data", (chunk: Buffer) => collect(stderr, chunk));
    child.once("error", (error) => { failure ??= error; });
    child.once("close", (code) => {
      options.signal?.removeEventListener("abort", abort);
      clearTimeout(timer);
      clearTimeout(killTimer);
      if (failure || code === null) reject(failure ?? new Error("Codalume was interrupted."));
      else complete({ code, stdout: Buffer.concat(stdout).toString("utf8"), stderr: Buffer.concat(stderr).toString("utf8") });
    });
  });
}

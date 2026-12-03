import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { createReadStream } from "node:fs";
import { lstat, opendir, realpath } from "node:fs/promises";
import { join, resolve } from "node:path";

const maxManifestBytes = 2 * 1024 * 1024;
const maxCoreBytes = 256 * 1024 * 1024;
const maxFileBytes = 64 * 1024 * 1024;
const maxFiles = 4096;
const manifestName = "candidate-manifest.json";
const hexDigest = /^[0-9a-f]{64}$/;
const commit = /^[0-9a-f]{40}$/;
const versionPattern = /^\d+\.\d+\.\d+(?:a\d+)?$/;
const reservedPath = /^(?:aux|con|nul|prn|conin\$|conout\$|com[1-9¹²³]|lpt[1-9¹²³])$/i;

export type CoreTarget = "linux-x64" | "linux-arm64" | "macos-arm64" | "windows-x64";
type FailureState = "untrusted" | "unsupported" | "missing" | "damaged" | "failed";

export type CoreStatus =
  | { state: "ready"; target: CoreTarget; version: string; message: string }
  | { state: FailureState; message: string };

export interface CoreEnvironment {
  readonly extensionPath: string;
  readonly workspacePath: string;
  readonly trusted: boolean;
  readonly localDesktop: boolean;
  readonly platform: NodeJS.Platform;
  readonly arch: string;
}

interface CoreFile {
  readonly path: string;
  readonly size: number;
  readonly sha256: string;
}

interface CorePin {
  readonly sourceRevision: string;
  readonly version: string;
  readonly manifestSha256: string;
}

function targetFor(platform: NodeJS.Platform, arch: string): CoreTarget | undefined {
  if (platform === "linux" && (arch === "x64" || arch === "arm64")) {
    return `linux-${arch}`;
  }
  if (platform === "darwin" && arch === "arm64") return "macos-arm64";
  if (platform === "win32" && arch === "x64") return "windows-x64";
  return undefined;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function safePath(path: string): boolean {
  const parts = path.split("/");
  return parts.length <= 24 && parts.every((part) => (
    part.length > 0 && part.length <= 255 && part !== "." && part !== ".." &&
    !/[\\:<>|?*"\x00-\x1f\x7f]/u.test(part) && !/[. ]$/.test(part) &&
    !reservedPath.test(part.split(".")[0].trimEnd())
  ));
}

async function readBounded(path: string, limit: number): Promise<Buffer> {
  const info = await lstat(path);
  if (!info.isFile() || info.size > limit) throw new Error("Unexpected core file.");
  let bytes = 0;
  const chunks: Buffer[] = [];
  for await (const chunk of createReadStream(path) as AsyncIterable<Buffer>) {
    bytes += chunk.length;
    if (bytes > limit) throw new Error("Core file exceeds its limit.");
    chunks.push(chunk);
  }
  if (bytes !== info.size) throw new Error("Core file changed while reading.");
  return Buffer.concat(chunks, bytes);
}

async function fileDigest(path: string, size: number): Promise<string> {
  const info = await lstat(path);
  if (!info.isFile() || info.size !== size) throw new Error("Unexpected core file.");
  const digest = createHash("sha256");
  let bytes = 0;
  for await (const chunk of createReadStream(path) as AsyncIterable<Buffer>) {
    bytes += chunk.length;
    if (bytes > size) throw new Error("Core file exceeds the pinned size.");
    digest.update(chunk);
  }
  if (bytes !== size) throw new Error("Core file changed while reading.");
  return digest.digest("hex");
}

function pinOf(value: unknown): CorePin {
  if (
    !isRecord(value) || typeof value.sourceRevision !== "string" || !commit.test(value.sourceRevision) ||
    typeof value.version !== "string" || !versionPattern.test(value.version) ||
    typeof value.manifestSha256 !== "string" || !hexDigest.test(value.manifestSha256)
  ) throw new Error("Invalid core package identity.");
  return { sourceRevision: value.sourceRevision, version: value.version, manifestSha256: value.manifestSha256 };
}

function filesOf(value: unknown, target: CoreTarget, pin: CorePin): Map<string, CoreFile> {
  if (
    !isRecord(value) || value.schema_version !== 1 || value.target !== target ||
    value.source_revision !== pin.sourceRevision || value.version !== pin.version ||
    !Array.isArray(value.files) || value.files.length > maxFiles
  ) throw new Error("Unexpected core bundle manifest.");
  const entries = new Map<string, CoreFile>();
  const names = new Set<string>();
  let total = 0;
  for (const entry of value.files) {
    if (
      !isRecord(entry) || typeof entry.path !== "string" || !safePath(entry.path) ||
      typeof entry.sha256 !== "string" || !hexDigest.test(entry.sha256) ||
      typeof entry.size !== "number" || !Number.isSafeInteger(entry.size) ||
      entry.size < 0 || entry.size > maxFileBytes
    ) throw new Error("Invalid core file inventory.");
    total += entry.size;
    const key = entry.path.toLowerCase();
    if (total > maxCoreBytes || names.has(key) || key === manifestName) {
      throw new Error("Core file inventory exceeds its limits or has duplicate paths.");
    }
    names.add(key);
    entries.set(entry.path, { path: entry.path, size: entry.size, sha256: entry.sha256 });
  }
  return entries;
}

async function verifyTree(root: string, files: Map<string, CoreFile>): Promise<void> {
  let visited = 0;
  async function directory(path: string, prefix: string, depth: number): Promise<void> {
    if (depth > 24) throw new Error("Core directory depth limit exceeded.");
    for await (const entry of await opendir(path)) {
      if (++visited > maxFiles * 4) throw new Error("Core tree entry limit exceeded.");
      const name = `${prefix}${entry.name}`;
      const member = join(path, entry.name);
      if (entry.isDirectory()) {
        await directory(member, `${name}/`, depth + 1);
        continue;
      }
      if (!entry.isFile()) throw new Error("Core links and special files are unsupported.");
      if (name === manifestName) continue;
      const pinned = files.get(name);
      if (!pinned || await fileDigest(member, pinned.size) !== pinned.sha256) {
        throw new Error("A core file failed its integrity check.");
      }
      files.delete(name);
    }
  }
  await directory(root, "", 0);
  if (files.size) throw new Error("The core bundle is incomplete.");
}

export function runVersion(executable: string, workspacePath: string, timeoutMs = 15_000): Promise<string> {
  return new Promise((resolveOutput, reject) => {
    const approved = new Set(["HOME", "USERPROFILE", "SYSTEMROOT", "WINDIR", "LOCALAPPDATA", "TMP", "TEMP", "TMPDIR"]);
    const env = Object.fromEntries(Object.entries(process.env).filter(([name]) => approved.has(name.toUpperCase())));
    const child = spawn(executable, ["--version"], {
      cwd: workspacePath,
      env: { ...env, PATH: "", NO_COLOR: "1" },
      shell: false,
      stdio: ["ignore", "pipe", "pipe"],
      windowsHide: true,
    });
    const stdout: Buffer[] = [];
    let bytes = 0;
    let hasStderr = false;
    const timer = setTimeout(() => {
      child.kill("SIGKILL");
      reject(new Error("The bundled core did not start in time."));
    }, timeoutMs);
    const collect = (chunk: Buffer) => {
      bytes += chunk.length;
      if (bytes > 64 * 1024) {
        clearTimeout(timer);
        child.kill("SIGKILL");
        reject(new Error("The bundled core exceeded its output limit."));
        return false;
      }
      return true;
    };
    child.stdout.on("data", (chunk: Buffer) => { if (collect(chunk)) stdout.push(chunk); });
    child.stderr.on("data", (chunk: Buffer) => { hasStderr = true; collect(chunk); });
    child.once("error", (error) => { clearTimeout(timer); reject(error); });
    child.once("close", (code) => {
      clearTimeout(timer);
      if (code !== 0 || hasStderr) reject(new Error("The bundled core could not start."));
      else resolveOutput(Buffer.concat(stdout).toString("utf8").trim());
    });
  });
}

export async function checkCore(environment: CoreEnvironment, probe = runVersion): Promise<CoreStatus> {
  if (!environment.trusted) {
    return { state: "untrusted", message: "Trust this workspace before running Codalume." };
  }
  const target = targetFor(environment.platform, environment.arch);
  if (!environment.localDesktop || !target) {
    return { state: "unsupported", message: "Codalume requires a supported local desktop workspace." };
  }
  const executableName = target.startsWith("windows") ? "codalume.exe" : "codalume";
  let root: string;
  let pin: CorePin;
  try {
    const extension = await realpath(environment.extensionPath);
    const cores = resolve(extension, "cores");
    root = join(cores, target);
    if (await realpath(root) !== root) throw new Error("The packaged core path is linked.");
    pin = pinOf(JSON.parse((await readBounded(join(cores, `${target}.json`), 16 * 1024)).toString("utf8")));
  } catch (error) {
    if (isRecord(error) && error.code === "ENOENT") {
      return { state: "missing", message: `Install a Codalume extension bundle with the ${target} core.` };
    }
    return { state: "damaged", message: "Reinstall Codalume to restore the bundled core." };
  }
  try {
    const manifest = await readBounded(join(root, manifestName), maxManifestBytes);
    if (createHash("sha256").update(manifest).digest("hex") !== pin.manifestSha256) {
      throw new Error("The packaged core manifest failed its integrity check.");
    }
    const files = filesOf(JSON.parse(manifest.toString("utf8")), target, pin);
    if (!files.has(executableName)) throw new Error("The packaged core launcher is missing.");
    await verifyTree(root, files);
  } catch {
    return { state: "damaged", message: "Reinstall Codalume to restore the bundled core." };
  }
  try {
    const launcher = join(root, executableName);
    if (await probe(launcher, environment.workspacePath) !== `codalume ${pin.version}`) {
      throw new Error("The core and extension versions do not match.");
    }
  } catch {
    return { state: "failed", message: "The verified Codalume core could not start or reported an unexpected version." };
  }
  return { state: "ready", target, version: pin.version, message: `Codalume ${pin.version} is ready.` };
}

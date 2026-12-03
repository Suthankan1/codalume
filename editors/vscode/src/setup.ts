import { CoreResult } from "./process";

const downloadable = new Set(["ruff", "gofmt", "google-java-format", "biome", "codalume-go-readability"]);
const scopeStates = new Set(["ready", "missing", "unsupported", "failed", "skipped"]);

export interface Download {
  readonly tool: string;
  readonly bytes: number;
}

export interface Scope {
  readonly id: string;
  readonly state: string;
  readonly message: string;
}

export interface SetupReport {
  readonly state: "ready" | "partial" | "declined";
  readonly coverage: readonly Scope[];
  readonly attempts: readonly Scope[];
}

type Invoke = (args: readonly string[]) => Promise<CoreResult>;
type Approval = "download" | "offline" | "decline";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function parseReadiness(result: CoreResult, operation: "status" | "setup") {
  if ((result.code !== 0 && result.code !== 2) || !result.stdout.trim()) {
    throw new Error("Codalume could not read project readiness.");
  }
  const data: unknown = JSON.parse(result.stdout);
  if (
    !isRecord(data) || data.schema_version !== 1 || data.event !== "result" ||
    data.sequence !== 0 || data.operation !== operation || !isRecord(data.result) ||
    !Array.isArray(data.result.coverage) || data.result.coverage.length > 32 || !isRecord(data.extensions) ||
    !Array.isArray(data.extensions.downloads) || data.extensions.downloads.length > downloadable.size
  ) throw new Error("Codalume returned an unsupported readiness report.");
  const coverage: Scope[] = [];
  const scopeIds = new Set<string>();
  for (const scope of data.result.coverage) {
    if (
      !isRecord(scope) || typeof scope.id !== "string" || !/^[a-z0-9-]+:[a-z0-9-]+$/.test(scope.id) ||
      scope.id.length > 72 || scopeIds.has(scope.id) || typeof scope.state !== "string" ||
      !scopeStates.has(scope.state) || typeof scope.message !== "string" || scope.message.length > 2048
    ) throw new Error("Codalume returned invalid readiness details.");
    scopeIds.add(scope.id);
    coverage.push({ id: scope.id, state: scope.state, message: scope.message.replace(/[\x00-\x1f\x7f]/g, " ") });
  }
  const downloads: Download[] = [];
  const tools = new Set<string>();
  for (const item of data.extensions.downloads) {
    if (
      !isRecord(item) || typeof item.tool !== "string" || !downloadable.has(item.tool) ||
      tools.has(item.tool) || typeof item.bytes !== "number" || !Number.isSafeInteger(item.bytes) ||
      item.bytes < 1 || item.bytes > 128 * 1024 * 1024
    ) throw new Error("Codalume returned an invalid download plan.");
    tools.add(item.tool);
    downloads.push({ tool: item.tool, bytes: item.bytes });
  }
  return { coverage, downloads };
}

export async function setupProject(
  invoke: Invoke,
  approve: (downloads: readonly Download[]) => Promise<Approval>,
  reportProgress: (message: string) => void,
  offline = false,
): Promise<SetupReport> {
  const planned = parseReadiness(await invoke(["status", "--format=json-v1"]), "status");
  const attempts: Scope[] = [];
  if (!offline && planned.downloads.length) {
    const choice = await approve(planned.downloads);
    if (choice === "decline") return { state: "declined", coverage: planned.coverage, attempts };
    if (choice === "download") {
      for (const item of planned.downloads) {
        reportProgress(`Preparing ${item.tool}`);
        const args = ["setup", "--tool", item.tool, "--yes", "--format=json-v1"];
        attempts.push(...parseReadiness(await invoke(args), "setup").coverage);
      }
    }
  }
  reportProgress("Checking cached tools and compatible local tools");
  const final = parseReadiness(await invoke(["setup", "--offline", "--format=json-v1"]), "setup");
  const state = final.coverage.every(({ state }) => state === "ready") ? "ready" : "partial";
  return { state, coverage: final.coverage, attempts };
}

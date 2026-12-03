import { realpath, stat } from "node:fs/promises";
import { isAbsolute, relative, resolve, sep } from "node:path";
import { CoreResult } from "./process";
import { Scope } from "./setup";

type Outcome = "completed" | "partial" | "blocked" | "failed" | "cancelled";
type Severity = "error" | "warning" | "info" | "hint";

export interface Finding {
  readonly path: string;
  readonly line: number;
  readonly column: number;
  readonly endLine: number;
  readonly endColumn: number;
  readonly code: string;
  readonly message: string;
  readonly severity: Severity;
}

export interface AnalysisReport {
  readonly outcome: Outcome;
  readonly coverage: readonly Scope[];
  readonly findings: readonly Finding[];
}

const outcomes = new Set<Outcome>(["completed", "partial", "blocked", "failed", "cancelled"]);
const scopeStates = new Set(["analyzed", "missing", "unsupported", "failed", "skipped"]);
const severities = new Set<Severity>(["error", "warning", "info", "hint"]);

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function member<T extends string>(values: ReadonlySet<T>, value: unknown): value is T {
  return typeof value === "string" && values.has(value as T);
}

function position(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0 && value <= 0x7fffffff;
}

function text(value: unknown, limit: number): value is string {
  return typeof value === "string" && value.length > 0 && value.length <= limit;
}

function invalid(): never {
  throw new Error("Codalume returned an invalid analysis report.");
}

export function parseAnalysis(result: CoreResult): AnalysisReport {
  const envelope: unknown = JSON.parse(result.stdout);
  if (!record(envelope) || envelope.schema_version !== 1 || envelope.operation !== "analyze" ||
      envelope.event !== "result" || envelope.sequence !== 0 ||
      typeof envelope.request_id !== "string" || !/^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(envelope.request_id) ||
      !record(envelope.result)) invalid();
  const { outcome, coverage, diagnostics } = envelope.result;
  if (!member(outcomes, outcome) || !Array.isArray(coverage) || coverage.length > 32) invalid();
  const ids = new Set<string>();
  const scopes = coverage.map((scope: unknown): Scope => {
    if (!record(scope) || !text(scope.id, 72) || !/^[a-z0-9-]+:[a-z0-9-]+$/.test(scope.id) ||
        ids.has(scope.id) || !member(scopeStates, scope.state) || !text(scope.message, 2048)) invalid();
    ids.add(scope.id);
    return { id: scope.id, state: scope.state, message: scope.message.replace(/[\x00-\x1f\x7f]/g, " ") };
  });
  const analyzed = scopes.filter(({ state }) => state === "analyzed").length;
  if (outcome === "completed" && analyzed !== scopes.length ||
      outcome === "partial" && (analyzed === 0 || analyzed === scopes.length)) invalid();
  if (outcome !== "completed" && outcome !== "partial") {
    if (result.code !== 2 || diagnostics !== undefined) invalid();
    return { outcome, coverage: scopes, findings: [] };
  }
  if (!record(diagnostics) || diagnostics.schema_version !== 2 || diagnostics.column_encoding !== "utf-16" ||
      !Array.isArray(diagnostics.diagnostics) || diagnostics.diagnostics.length > 100_000) invalid();
  const findings = diagnostics.diagnostics.map((item: unknown): Finding => {
    if (!record(item) || !text(item.path, 32_768) || !position(item.line) || !position(item.column) ||
        !position(item.end_line) || !position(item.end_column) || item.end_line < item.line ||
        (item.end_line === item.line && item.end_column < item.column) || !text(item.code, 512) ||
        !text(item.message, 8 * 1024 * 1024) || !member(severities, item.severity)) invalid();
    return {
      path: item.path, line: item.line, column: item.column,
      endLine: item.end_line, endColumn: item.end_column,
      code: item.code, message: item.message, severity: item.severity,
    };
  });
  if (result.code !== (outcome === "partial" ? 2 : Number(findings.length > 0))) invalid();
  return { outcome, coverage: scopes, findings };
}

export async function resolveFindingPath(root: string, canonicalRoot: string, path: string): Promise<string | undefined> {
  const parts = path.split("/");
  if (/^[A-Za-z]:|\x00/.test(path) || parts.some((part) => !part || part === "." || part === "..")) return;
  if (process.platform === "win32" && parts.some((part) => /[<>:"\\|?*\x00-\x1f]|[. ]$/.test(part))) return;
  const candidate = resolve(root, ...parts);
  try {
    const canonical = await realpath(candidate);
    const child = relative(canonicalRoot, canonical);
    if (!child || child === ".." || child.startsWith(`..${sep}`) || isAbsolute(child)) return;
    if ((await stat(canonical)).isFile()) return candidate;
  } catch (error) {
    const code = (error as NodeJS.ErrnoException).code;
    if (code !== "ENOENT" && code !== "ENOTDIR" && code !== "ELOOP") throw error;
  }
}

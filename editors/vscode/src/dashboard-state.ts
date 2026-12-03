import { explanations } from "./explanations.generated";
import { Scope } from "./setup";

export interface DashboardState {
  readonly state: string;
  readonly scope?: "project" | "changed files";
  readonly coverage?: readonly Scope[];
  readonly omitted?: number;
  readonly published?: number;
}

interface Explanation {
  title: string;
  reason: string;
  action: string;
  fix: string;
}

const catalog: Readonly<Record<string, Explanation>> = explanations.rules;

export function describeFinding(code: string, path: string) {
  if (explanations.formatCodes.includes(code)) {
    return { category: "Formatting", ...explanations.formatting };
  }
  const category = code.startsWith("PY") ? "Readability" : "Lint";
  if (code === "F401" && path.split("/").at(-1) === "__init__.py") {
    return { category, ...explanations.initializer };
  }
  const rule = Object.hasOwn(catalog, code) ? catalog[code] : explanations.fallback;
  return { category, ...rule };
}

export function dashboardSummary(snapshot: DashboardState | undefined, count: number): string {
  if (!snapshot) return "Run your first analysis";
  const { state, coverage, omitted, published, scope } = snapshot;
  const label = scope === "changed files" ? "Changed files · " : "";
  const findings = count === 1 ? "1 finding" : `${count} findings`;
  if (state === "running") return `Analyzing ${scope ?? "project"}`;
  const stale = Boolean(omitted) || count < (published ?? 0);
  if (state === "partial") return `${label}Partial · ${findings}${stale ? " shown" : ""}`;
  if (state === "cancelled") return "Analysis cancelled";
  if (state === "blocked") return "Checks unavailable. Review project setup";
  if (state !== "completed") return "Analysis unavailable";
  if (stale) return `${label}Stale · ${findings} shown`;
  if (!coverage?.length) return `No supported ${scope === "changed files" ? "changed" : "source"} files found`;
  return `${label}Complete · ${findings}`;
}

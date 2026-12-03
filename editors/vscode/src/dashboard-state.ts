import { explanations } from "./explanations.generated";
import { Scope } from "./setup";

export interface DashboardState {
  readonly state: string;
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
  const { state, coverage, omitted, published } = snapshot;
  const findings = count === 1 ? "1 finding" : `${count} findings`;
  if (state === "running") return "Analyzing project";
  const stale = Boolean(omitted) || count < (published ?? 0);
  if (state === "partial") return `Partial · ${findings}${stale ? " shown" : ""}`;
  if (state === "cancelled") return "Analysis cancelled";
  if (state === "blocked") return "Checks unavailable. Review project setup";
  if (state !== "completed") return "Analysis unavailable";
  if (stale) return `Stale · ${findings} shown`;
  if (!coverage?.length) return "No supported source files found";
  return `Complete · ${findings}`;
}

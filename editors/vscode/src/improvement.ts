import { CoreResult } from "./process";

export type Improvement = "fix" | "format" | "both";
export type Preview = { state: "clean" } | {
  state: "preview";
  writable: boolean;
  token: string;
  before: string;
  after: string;
};

const maxSourceBytes = 8 * 1024 * 1024;

function contents(value: unknown): string {
  if (typeof value !== "string" || value.length > 4 * Math.ceil(maxSourceBytes / 3) || !/^[A-Za-z0-9+/]*={0,2}$/.test(value)) {
    throw new Error("Codalume returned invalid preview bytes.");
  }
  const bytes = Buffer.from(value, "base64");
  if (bytes.length > maxSourceBytes || bytes.toString("base64") !== value) {
    throw new Error("Codalume returned invalid preview bytes.");
  }
  const text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(bytes);
  if (text.includes("\x00")) throw new Error("This file cannot be shown safely in a text diff.");
  return text;
}

export function parsePreview(result: CoreResult, operation: Improvement, file: string): Preview {
  const report = JSON.parse(result.stdout);
  if (report?.schema_version !== 1 || report.operation !== operation || typeof report.guarded_writes !== "boolean") {
    throw new Error("Codalume returned an unsupported preview.");
  }
  if (result.code === 0 && report.state === "clean") return { state: "clean" };
  if (result.code !== 1 || report.state !== "preview" || report.path !== file ||
      typeof report.token !== "string" || !/^[0-9a-f]{64}$/.test(report.token)) {
    throw new Error("Codalume could not preview the selected file.");
  }
  return {
    state: "preview", writable: report.guarded_writes, token: report.token,
    before: contents(report.before), after: contents(report.after),
  };
}

export function applied(result: CoreResult, operation: Improvement, file: string): boolean {
  if (result.code !== 0) return false;
  const report = JSON.parse(result.stdout);
  return report?.schema_version === 1 && report.operation === operation && report.path === file && report.state === "applied";
}

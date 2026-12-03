const supportedSource = /\.(?:pyi?|go|java|[cm]?jsx?|[cm]?tsx?|tf(?:vars)?|csx?)$/;

export function supportedSavedSource(path: string): boolean {
  return supportedSource.test(path);
}

export class SavedAnalysis<T> {
  private readonly pending = new Map<string, T>();
  private active?: { key: string; controller: AbortController };
  private timer?: NodeJS.Timeout;

  constructor(private readonly run: (value: T, signal: AbortSignal) => Promise<void>, private readonly debounceMs = 450) {}

  schedule(key: string, value: T): void {
    this.cancel(key);
    this.pending.set(key, value);
    if (this.pending.size > 16) {
      const oldest = this.pending.keys().next().value;
      if (oldest !== undefined) this.pending.delete(oldest);
    }
    clearTimeout(this.timer);
    this.timer = setTimeout(() => {
      this.timer = undefined;
      void this.pump();
    }, this.debounceMs);
  }

  cancel(key: string): void {
    this.pending.delete(key);
    if (this.active?.key === key) this.active.controller.abort();
  }

  cancelAll(): void {
    this.pending.clear();
    clearTimeout(this.timer);
    this.timer = undefined;
    this.active?.controller.abort();
  }

  private async pump(): Promise<void> {
    const next = this.pending.entries().next();
    if (this.active || this.timer || next.done) return;
    const [key, value] = next.value;
    this.pending.delete(key);
    const controller = new AbortController();
    this.active = { key, controller };
    try {
      await this.run(value, controller.signal);
    } finally {
      this.active = undefined;
      void this.pump();
    }
  }
}

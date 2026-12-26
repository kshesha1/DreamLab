export interface Step { at: number; run: () => void }
export type TimelineState = "idle" | "playing" | "paused";

/**
 * One cancellable timeline over foreground time. A single pending timer exists at most, so cancelling it cancels
 * everything that was scheduled.
 */
export class Timeline {
  private timer: ReturnType<typeof setTimeout> | null = null;
  private index = 0;
  private elapsed = 0;
  private since = 0;
  private steps: readonly Step[] = [];
  state: TimelineState = "idle";

  constructor(private readonly changed: (s: TimelineState, step: number) => void, private readonly now: () => number = () => performance.now()) {}

  play(steps: readonly Step[]): void {
    this.cancel();
    this.steps = steps;
    this.index = 0;
    this.elapsed = 0;
    this.since = this.now();
    this.set("playing");
    this.advance();
  }
  pause(): void {
    if (this.state !== "playing") return;
    this.clear();
    this.elapsed += this.now() - this.since;
    this.set("paused");
  }
  resume(): void {
    if (this.state !== "paused") return;
    this.since = this.now();
    this.set("playing");
    this.advance();
  }
  /** Jump to the next command, moving the clock with it. */
  next(): void {
    const step = this.steps[this.index];
    if (this.state === "idle" || !step) return;
    this.clear();
    this.elapsed = step.at;
    this.since = this.now();
    this.advance();
  }
  cancel(): void {
    this.clear();
    if (this.state !== "idle") this.set("idle");
  }
  private set(s: TimelineState): void { this.state = s; this.changed(s, this.index); }
  private clear(): void { if (this.timer !== null) clearTimeout(this.timer); this.timer = null; }
  private advance(): void {
    this.clear();
    const at = this.elapsed + (this.state === "playing" ? this.now() - this.since : 0);
    for (let step = this.steps[this.index]; step && step.at <= at + 0.5; step = this.steps[this.index]) {
      this.index += 1;
      step.run();
      this.changed(this.state, this.index);
      if (this.state === "idle") return;
    }
    const step = this.steps[this.index];
    if (!step) { this.set("idle"); return; }
    if (this.state === "playing") this.timer = setTimeout(() => this.advance(), step.at - at);
  }
}

/** Formatting only. Every value arrives from the engine as a string; nothing here derives a score. */
export type Rational = string;

const RATIONAL = /^-?\d+(\/[1-9]\d*)?$/;
export const isRational = (x: unknown): x is Rational => typeof x === "string" && RATIONAL.test(x);

/** For drawing and rounding. Accepts "1/3", "0.25" and "1e-7". */
export function toNumber(x: string): number {
  const [a, b] = x.split("/");
  const n = b === undefined ? Number(a) : Number(a) / Number(b);
  return Number.isFinite(n) ? n : NaN;
}

const MINUS = "\u2212";
const unsigned = (text: string) => text.replace(/^-/, "");

function fixed(value: number, digits: number): string {
  const abs = Math.abs(value);
  const step = 10 ** -digits;
  if (abs > 0 && abs < step / 2) return `<${step.toFixed(digits)}`;
  return abs.toFixed(digits);
}

export function percent(x: string, digits = 1): string {
  const v = toNumber(x) * 100;
  if (Number.isNaN(v)) return "unavailable";
  return `${v < 0 ? MINUS : ""}${fixed(v, digits)}%`;
}

/** A signed difference on a percentage scale. Zero carries no sign. */
export function points(x: string, digits = 1): string {
  const v = toNumber(x) * 100;
  if (Number.isNaN(v)) return "unavailable";
  if (v === 0) return "0 pts";
  return `${v < 0 ? MINUS : "+"}${fixed(v, digits)} pts`;
}

export const signedInt = (n: number): string => (n === 0 ? "0" : `${n < 0 ? MINUS : "+"}${Math.abs(n)}`);

export function signedRational(x: Rational): string {
  const v = toNumber(x);
  return v === 0 ? "0" : `${v < 0 ? MINUS : "+"}${unsigned(x)}`;
}

export const rational = (x: Rational): string => x.replace(/^-/, MINUS);

export const plural = (n: number, one: string, many = `${one}s`): string => `${n} ${n === 1 ? one : many}`;

export function listWords(items: readonly string[]): string {
  if (items.length < 2) return items[0] ?? "";
  return `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
}

export const keyOf = (...parts: unknown[]): string => JSON.stringify(parts);

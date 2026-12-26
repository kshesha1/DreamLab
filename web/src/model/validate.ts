import schemas from "./schemas.gen.json";

interface Node {
  $ref?: string; type?: string; properties?: Record<string, Node>; required?: string[]; additionalProperties?: boolean | Node;
  anyOf?: Node[]; oneOf?: Node[]; enum?: unknown[]; const?: unknown; items?: Node; pattern?: string;
  minimum?: number; maximum?: number; minItems?: number; maxItems?: number; minLength?: number; maxLength?: number; propertyNames?: Node;
}
const ALL = schemas as unknown as Record<string, Node>;
const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

/** First mismatch between a value and a schema from the checked contract, or null. Only the keywords the contract uses. */
export function mismatch(value: unknown, node: Node, at = "$"): string | null {
  if (node.$ref) return mismatch(value, ALL[node.$ref.slice(node.$ref.lastIndexOf("/") + 1)]!, at);
  const choices = node.anyOf ?? node.oneOf;
  if (choices) {
    const problems = choices.map((c) => mismatch(value, c, at));
    return problems.includes(null) ? null : problems.sort((a, b) => b!.length - a!.length)[0]!;
  }
  if ("const" in node && value !== node.const) return `${at} has an unexpected value`;
  if (node.enum && !node.enum.includes(value)) return `${at} has an unexpected value`;
  switch (node.type) {
    case undefined: return null;
    case "null": return value === null ? null : `${at} should be null`;
    case "string":
      if (typeof value !== "string") return `${at} should be text`;
      if (node.pattern && !new RegExp(node.pattern).test(value)) return `${at} has an unexpected form`;
      return value.length < (node.minLength ?? 0) || value.length > (node.maxLength ?? Infinity) ? `${at} has an unexpected length` : null;
    case "boolean": return typeof value === "boolean" ? null : `${at} should be true or false`;
    case "integer":
    case "number":
      if (typeof value !== "number" || !Number.isFinite(value) || (node.type === "integer" && !Number.isInteger(value))) return `${at} should be a number`;
      return value < (node.minimum ?? -Infinity) || value > (node.maximum ?? Infinity) ? `${at} is out of range` : null;
    case "array": {
      if (!Array.isArray(value)) return `${at} should be a list`;
      if (value.length < (node.minItems ?? 0) || value.length > (node.maxItems ?? Infinity)) return `${at} has an unexpected length`;
      if (node.items) for (let i = 0; i < value.length; i++) { const p = mismatch(value[i], node.items, `${at}[${i}]`); if (p) return p; }
      return null;
    }
    case "object": {
      if (!isObject(value)) return `${at} should be an object`;
      for (const key of node.required ?? []) if (!(key in value)) return `${at}.${key} is missing`;
      for (const [key, inner] of Object.entries(value)) {
        const known = node.properties && Object.hasOwn(node.properties, key) ? node.properties[key] : undefined;
        if (known) { const p = mismatch(inner, known, `${at}.${key}`); if (p) return p; }
        else if (node.additionalProperties === false) return `${at}.${key} is not expected`;
        else if (typeof node.additionalProperties === "object") { const p = mismatch(inner, node.additionalProperties, `${at}.${key}`); if (p) return p; }
      }
      return null;
    }
    default: return `${at} uses an unsupported type`;
  }
}
export const checkEnvelope = (value: unknown, name: string): string | null => {
  const node = ALL[`Envelope_${name}_`];
  return node ? mismatch(value, node) : `no schema named ${name}`;
};
export const checkFailure = (value: unknown): string | null => mismatch(value, ALL.Failure!);

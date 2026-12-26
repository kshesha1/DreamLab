// Copies the response schemas out of the checked API contract, for validation in the browser.
import { readFileSync, writeFileSync } from "node:fs";

const spec = JSON.parse(readFileSync(new URL("../../docs/studio/openapi.json", import.meta.url), "utf8")).components.schemas;
const keep = {};
const text = new Set(["title", "description"]);
function strip(node, inside) {
  if (Array.isArray(node)) return node.map((n) => strip(n, false));
  if (!node || typeof node !== "object") return node;
  // Inside `properties`, keys are field names, so a field called "title" must survive.
  return Object.fromEntries(Object.entries(node).filter(([k]) => inside || !text.has(k)).map(([k, v]) => [k, strip(v, k === "properties" && !inside)]));
}
function add(name) {
  if (keep[name]) return;
  keep[name] = strip(spec[name], false);
  for (const [, ref] of JSON.stringify(spec[name]).matchAll(/#\/components\/schemas\/([^"]+)/g)) add(ref);
}
for (const name of Object.keys(spec)) if (name.startsWith("Envelope_") || name === "Failure") add(name);
writeFileSync(new URL("../src/model/schemas.gen.json", import.meta.url), JSON.stringify(keep, null, 1) + "\n");
console.log(`${Object.keys(keep).length} schemas`);

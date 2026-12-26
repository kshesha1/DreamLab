import { KyotoIndex, parseKyoto } from "../model/kyoto";
import url from "../fixtures/kyoto.scene.json?url";

/** The checked bundle ships beside the page. A bad or missing file is an error, never a default. */
export async function loadKyoto(signal?: AbortSignal): Promise<KyotoIndex> {
  const response = await fetch(url, { cache: "no-cache", credentials: "omit", ...(signal ? { signal } : {}) });
  if (!response.ok) throw new Error("demo results are unavailable");
  return new KyotoIndex(parseKyoto(await response.json()));
}

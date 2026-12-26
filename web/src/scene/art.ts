import bridgeDay from "./art/bridge-day.svg";
import bridgeNight from "./art/bridge-night.svg";
import pagodaDay from "./art/pagoda-day.svg";
import pagodaNight from "./art/pagoda-night.svg";
import towerDay from "./art/tower-day.svg";
import towerNight from "./art/tower-night.svg";
import { YAW } from "../model/selection";
import { neutralSvg } from "./neutral-art";
import type { CityArt, Lighting } from "./types";

const FILES = {
  tower: { night: towerNight, day: towerDay }, pagoda: { night: pagodaNight, day: pagodaDay }, bridge: { night: bridgeNight, day: bridgeDay },
} as const;

/** Vector art as an isolated image source. No dataset text ever enters it. */
export async function artSource(art: CityArt, light: Lighting, yaw: number): Promise<string> {
  const url = (svg: string) => `data:image/svg+xml,${encodeURIComponent(svg)}`;
  if (art === "spires" || art === "dome" || art === "terrace") return url(neutralSvg(art, light, yaw));
  if (yaw === YAW.initial) return FILES[art][light];
  const { citySvg } = await import("./city-art.mjs");
  return url(citySvg(art, light, yaw, 20, 1));
}
export const firstSource = (art: CityArt, light: Lighting): string =>
  art === "spires" || art === "dome" || art === "terrace" ? `data:image/svg+xml,${encodeURIComponent(neutralSvg(art, light, YAW.initial))}` : FILES[art][light];

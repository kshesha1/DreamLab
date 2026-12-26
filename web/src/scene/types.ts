export type CityArt = "tower" | "pagoda" | "bridge" | "spires" | "dome" | "terrace";
export type Lighting = "night" | "day";
/** The renderer receives presentation only. It cannot tell whether a task succeeded. */
export interface SceneCity {
  id: string;
  art: CityArt;
  yaw: number;
  lit: boolean;
  /** Changes when a recovery pulse should play once. */
  pulse: number;
  receded: boolean;
}
/** Projection shared by the vector art, the 3D cameras and the path ports. Units are the art's own. */
export const VIEW = { width: 352, height: 320, cx: 176, cy: 219, radius: 149, tilt: 20 } as const;

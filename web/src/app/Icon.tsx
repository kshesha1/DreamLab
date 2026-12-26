const PATHS = {
  check: "M4 10.500l4 4 8-9", gap: "M5 5l10 10M15 5L5 15", search: "M9 4a5 5 0 1 0 0 10A5 5 0 0 0 9 4zM12.800 12.800L17 17", partial: "M10 3a7 7 0 1 0 0 14V3z",
  question: "M7.500 7.500a2.500 2.500 0 1 1 3.500 2.300c-.700.300-1 .800-1 1.700M10 14.500v.1", chevron: "M8 5l5 5-5 5", back: "M12 5l-5 5 5 5", plus: "M10 4v12M4 10h12", close: "M5 5l10 10M15 5L5 15",
  play: "M7 4l9 6-9 6V4z", pause: "M7 4v12M13 4v12", stop: "M5.500 5.500h9v9h-9z", reset: "M4 10a6 6 0 1 1 2 4.500M4 15v-4h4", sun: "M10 6.500a3.500 3.500 0 1 0 0 7 3.500 3.500 0 0 0 0-7zM10 2v2M10 16v2M2 10h2M16 10h2M4.300 4.300l1.400 1.400M14.300 14.300l1.400 1.400M4.300 15.700l1.400-1.400M14.300 5.700l1.400-1.400",
  moon: "M16 12.500A6.800 6.800 0 0 1 7.500 4 6.800 6.800 0 1 0 16 12.500z", message: "M3 5h14v9H9l-4 3v-3H3V5z", menu: "M4 6h12M4 10h12M4 14h12", info: "M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM10 9v5M10 6.300v.1", copy: "M7 7h9v9H7zM4 13V4h9",
  lock: "M5 9h10v7H5zM7 9V7a3 3 0 0 1 6 0v2", swap: "M4 7h11l-3-3M16 13H5l3 3", next: "M5 4l7 6-7 6V4zM15 4v12",
} as const;
export type IconName = keyof typeof PATHS;
export const Icon = ({ name }: { name: IconName }) => (
  <svg className="icon" viewBox="0 0 20 20" aria-hidden="true" focusable="false"><path d={PATHS[name]} /></svg>
);
export const Aperture = () => (
  <svg className="aperture" viewBox="0 0 32 32" aria-hidden="true"><circle cx="16" cy="16" r="13" /><path d="M16 3l7.800 13.500M29 16H13.300M23 27.200l-7.800-13.500M9 27.200l7.800-13.500M3 16h15.700M9 4.800l7.800 13.500" /></svg>
);

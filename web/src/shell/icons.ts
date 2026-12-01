/* icons.ts: one drawn icon set, 2 px stroke on a 24 px grid (context/3 section 3). No Unicode
   glyphs or emoji as icons. */
import type { IconName } from "../copy/gateSentences";

const PATHS: Record<IconName | "stop-square" | "mic" | "cup" | "undo" | "home", string> = {
  check: "M5 12.5l4.5 4.5L19 7.5",
  clock: "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18M12 7v5l3 2",
  dots: "M6 12h.01M12 12h.01M18 12h.01",
  arrow: "M4 12h15M13 6l6 6-6 6",
  cross: "M6 6l12 12M18 6L6 18",
  pause: "M9 5v14M15 5v14",
  triangle: "M12 4L2.5 20h19L12 4M12 10v4M12 17h.01",
  "signal-off": "M3 3l18 18M8.5 16.5a5 5 0 0 1 7 0M5 13a10 10 0 0 1 4-2.5M19 13a10 10 0 0 0-2.3-1.6M12 20h.01",
  "chat-off": "M3 3l18 18M7 5h12a2 2 0 0 1 2 2v8M17 17H9l-5 4V7",
  "stop-square": "M6 6h12v12H6z",
  mic: "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3M5 11a7 7 0 0 0 14 0M12 18v3",
  cup: "M5 8h11v7a4 4 0 0 1-4 4H9a4 4 0 0 1-4-4V8M16 10h1.5a2.5 2.5 0 0 1 0 5H16",
  undo: "M9 14L4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3",
  home: "M4 11l8-7 8 7M6 9.5V20h12V9.5",
};

export function icon(name: keyof typeof PATHS, size = 20): string {
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" ` +
    `stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">` +
    `<path d="${PATHS[name]}"/></svg>`;
}

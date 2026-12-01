/* keys.ts: global keys (context/3 section 8). Esc is Stop from anywhere, even while typing;
   1 to 6 switch screens unless the person is typing. Pure, so it is unit-tested. */

export const SCREENS = ["connect", "console", "red-team", "timing", "audit", "settings"] as const;
export type Screen = (typeof SCREENS)[number];
export const SCREEN_LABELS: Record<Screen, string> = {
  connect: "Connect", console: "Console", "red-team": "Red team", timing: "Timing",
  audit: "Audit and replay", settings: "Settings",
};

export type KeyAction = { kind: "stop" } | { kind: "screen"; screen: Screen } | null;

export function keyAction(key: string, typing: boolean): KeyAction {
  if (key === "Escape") return { kind: "stop" };
  if (typing) return null;
  const n = Number(key);
  if (Number.isInteger(n) && n >= 1 && n <= SCREENS.length) return { kind: "screen", screen: SCREENS[n - 1] };
  return null;
}

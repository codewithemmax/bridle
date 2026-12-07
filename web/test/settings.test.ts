import { expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import { DEFAULTS, KEY, SettingsStore, effective, parse, type StorageLike } from "../src/settings/settings";

function mem(init: Record<string, string> = {}): StorageLike & { data: Record<string, string> } {
  const data = { ...init };
  return { data, getItem: (k) => data[k] ?? null, setItem: (k, v) => { data[k] = v; } };
}
const sys = (contrastMore: boolean, reduceMotion: boolean) => (q: string) =>
  ({ matches: q.includes("contrast") ? contrastMore : reduceMotion });

test("defaults when nothing is stored", () => {
  const s = new SettingsStore(mem(), sys(false, false));
  expect(s.get()).toEqual(DEFAULTS);
  expect(s.effective()).toEqual({ text: "standard", hc: false, reduce: false, voice: "hold", spoken: "short" });
});

test("a setting persists to the next page load", () => {
  const st = mem();
  new SettingsStore(st, sys(false, false)).set({ text: "largest", voice: "tap", spoken: "detailed" });
  expect(new SettingsStore(st, sys(false, false)).get()).toMatchObject({ text: "largest", voice: "tap", spoken: "detailed" });
});

test("a corrupt or unknown value falls back to its default, field by field", () => {
  expect(parse("{not json")).toEqual(DEFAULTS);
  expect(parse("null")).toEqual(DEFAULTS);
  expect(parse("7")).toEqual(DEFAULTS);
  expect(parse(JSON.stringify({ text: "huge", colours: "hc", motion: 3 }))).toEqual({ ...DEFAULTS, colours: "hc" });
  const throwing: StorageLike = { getItem: () => { throw new Error("denied"); }, setItem: () => { throw new Error("full"); } };
  const s = new SettingsStore(throwing, sys(false, false));
  s.set({ text: "large" });                         // storage fails: kept in memory, no throw
  expect(s.get().text).toBe("large");
});

test("the system preference is the default", () => {
  const s = new SettingsStore(mem(), sys(true, true));
  expect(s.effective()).toMatchObject({ hc: true, reduce: true });
});

test("the explicit setting wins over the system, and ?theme wins for testing", () => {
  const s = new SettingsStore(mem({ [KEY]: JSON.stringify({ colours: "standard", motion: "full" }) }), sys(true, true));
  expect(s.effective()).toMatchObject({ hc: false, reduce: false });
  expect(effective({ ...DEFAULTS, colours: "hc", motion: "reduce" }, { contrastMore: false, reduceMotion: false }))
    .toMatchObject({ hc: true, reduce: true });
  expect(effective({ ...DEFAULTS, colours: "hc" }, { contrastMore: true, reduceMotion: false }, "standard").hc).toBe(false);
});

test("index.html applies the same key before first paint", () => {
  const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");
  expect(html).toContain(KEY);
  for (const a of ["dataset.text", "dataset.theme", "dataset.motion"]) expect(html).toContain(a);
});

test("Settings shows only real limits, real rule IDs and true About lines (D-73)", async () => {
  const { LIMIT_ROWS, ABOUT, SIM_STATEMENT } = await import("../src/screens/Settings");
  const rules = readFileSync(new URL("../../src/common/rules.h", import.meta.url), "utf8");
  for (const r of LIMIT_ROWS) expect(rules).toContain(`"${r.rule}"`);
  expect(LIMIT_ROWS.find((r) => r.rule === "R-VEL-01")?.value).toBe("45°/s");
  expect(LIMIT_ROWS.filter((r) => r.placeholder).map((r) => r.rule)).toEqual(["R-HEAT-01", "R-PROX-01", "R-SNS-01"]);
  const about = ABOUT.map(([, v]) => v).join(" ");
  expect(about).toContain("refused by file permissions");
  expect(about).not.toMatch(/security policy|after boot|before the network|pid/);
  expect(SIM_STATEMENT).toBe("Simulation only: the arm, motors and sensors are simulated. Not a certified safety system.");
});

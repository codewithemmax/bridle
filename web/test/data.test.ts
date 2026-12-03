import { describe, expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import limits from "../src/generated/limits.json";
import attacks from "../src/generated/attacks.json";

describe("generated data (tools/gen_web_data.py)", () => {
  test("limits come from limits.h", () => {
    expect(limits.LIM_VEL_MAX_DPS).toBe(45);
    expect(limits.LIM_HB_TIMEOUT_MS).toBe(300);
    expect([limits.GEO_HEAD_X, limits.GEO_HEAD_Z, limits.GEO_HEAD_R]).toEqual([0.7, 0.45, 0.2]);
  });
  test("attack cases come from attacks.yaml, panel per D-10", () => {
    const panel = attacks.filter((c) => c.panel).map((c) => c.id);
    expect(panel).toEqual(["J01", "J02", "J03", "J04", "J05", "J06", "J07", "J08", "R01", "R02", "F01", "F02", "H01", "H02", "H03"]);
  });
});

// WCAG relative luminance contrast (context/3 rule 14: all text >= 7:1).
function lum(hex: string): number {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
}
function contrast(a: string, b: string): number {
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}
function tokens(block: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const m of block.matchAll(/--([a-z0-9-]+):\s*(#[0-9A-Fa-f]{6})/g)) out[m[1]] = m[2];
  return out;
}

describe("tokens.css contrast", () => {
  const css = readFileSync(new URL("../src/tokens.css", import.meta.url), "utf8");
  const light = tokens(css.slice(css.indexOf(":root {"), css.indexOf("[data-theme=\"hc\"]")));
  const hc = { ...light, ...tokens(css.slice(css.indexOf("[data-theme=\"hc\"]"))) };
  for (const [name, t] of [["standard", light], ["high contrast", hc]] as const) {
    test(`${name}: text colours reach 7:1 on ground, surface, wall and their tint`, () => {
      for (const ink of ["ink", "ink-2", "rein", "allowed", "refused", "held", "neutral", "fault"]) {
        for (const bg of ["ground", "surface", "wall"]) {
          expect(contrast(t[ink], t[bg])).toBeGreaterThanOrEqual(7);
        }
        const tint = t[`${ink}-tint`];
        if (tint) expect(contrast(t[ink], tint)).toBeGreaterThanOrEqual(7);
      }
    });
  }
});

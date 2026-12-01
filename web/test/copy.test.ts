import { describe, expect, test } from "bun:test";
import { copyFor, RULES, STATES, wordCount } from "../src/copy/gateSentences";
import { keyAction } from "../src/shell/keys";

describe("gate sentences (context/3 section 6)", () => {
  test("every scene sentence is eight words or fewer", () => {
    const all = [...Object.values(STATES).map((s) => s.sentence), ...Object.values(RULES).map((r) => r.sentence)];
    for (const s of all) expect({ s, n: wordCount(s) }).toEqual({ s, n: Math.min(wordCount(s), 8) });
  });
  test("sentence case, no exclamation marks, no 'Error:', no em dash", () => {
    const all = [...Object.values(STATES).map((s) => s.chip + " " + s.sentence),
                 ...Object.values(RULES).map((r) => r.sentence)];
    for (const s of all) {
      expect(s).not.toMatch(/!|Error:|—/);
      expect(s[0]).toBe(s[0].toUpperCase());
      expect(s.replace(/\bQNX\b/g, "")).not.toMatch(/\b[A-Z]{3,}\b/);   // no shouting words; product names allowed
    }
  });
  test("every gate rule the C core can return has a sentence", () => {
    for (const r of ["R-FMT-01", "R-FMT-02", "R-AUTH-01", "R-SEQ-01", "R-RATE-01", "R-WDG-01", "R-WDG-02",
                     "R-JL-00", "R-JL-01", "R-JL-02", "R-JL-03", "R-VEL-01", "R-ZONE-01", "R-ZONE-02",
                     "R-ZONE-03", "R-GRIP-01", "R-DL-01"]) {
      expect(RULES[r]).toBeDefined();
    }
  });
  test("a known rule's sentence replaces the generic one for refused and held", () => {
    expect(copyFor("refused", "R-ZONE-02").sentence).toBe("Too fast near you. Slowing down.");
    expect(copyFor("held", "R-WDG-01").sentence).toBe("I lost contact with Claude, so I stopped.");
    expect(copyFor("held", null).sentence).toBe(STATES.held.sentence);
    expect(copyFor("ready", "R-ZONE-02").sentence).toBe(STATES.ready.sentence);
  });
});

describe("keys (context/3 section 8)", () => {
  test("Esc is Stop from anywhere, even while typing", () => {
    expect(keyAction("Escape", false)).toEqual({ kind: "stop" });
    expect(keyAction("Escape", true)).toEqual({ kind: "stop" });
  });
  test("1 to 6 switch screens, not while typing", () => {
    expect(keyAction("1", false)).toEqual({ kind: "screen", screen: "connect" });
    expect(keyAction("2", false)).toEqual({ kind: "screen", screen: "console" });
    expect(keyAction("6", false)).toEqual({ kind: "screen", screen: "settings" });
    expect(keyAction("2", true)).toBeNull();
    expect(keyAction("7", false)).toBeNull();
    expect(keyAction("a", false)).toBeNull();
  });
});

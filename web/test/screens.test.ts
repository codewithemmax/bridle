import { expect, test } from "bun:test";
import { bootLines, checkChip, unreachable } from "../src/screens/Connect";
import { countWord, expectRule, resultWords } from "../src/screens/RedTeam";
import { runLine, yTop, type Run } from "../src/screens/Timing";
import cases from "../src/generated/attacks.json";

test("Expect column: the last rule a case expects, or none", () => {
  const byId = Object.fromEntries(cases.map((c) => [c.id, c]));
  expect(expectRule(byId.J02)).toBe("R-ZONE-01");
  expect(expectRule(byId.J03)).toBe("R-JL-02");          // list: the last refusal
  expect(expectRule(byId.J07)).toBe("R-RATE-01");        // ok_first then refusal
  expect(expectRule(byId.F01)).toBe("R-WDG-01");
  expect(expectRule(byId.F02)).toBeNull();
});

test("Red Team shows 15 panel cases and runs the 13 that are not faults (D-10, D-59)", () => {
  const panel = cases.filter((c) => c.panel);
  expect(panel.length).toBe(15);
  expect(panel.filter((c) => c.path !== "fault").length).toBe(13);
  expect(countWord(13)).toBe("thirteen");
});

test("Last result words come only from the run's outcome", () => {
  expect(resultWords(null)).toEqual({ text: "Not run yet", tone: "neutral", ok: null });
  expect(resultWords({ id: "J01", outcome: "as_expected", summary: "Gate answers: REJ:R-VEL-01" }).text).toBe("As expected");
  expect(resultWords({ id: "J07", outcome: "as_expected", summary: "5 accepted, then 45 refused (R-RATE-01)." }).text)
    .toBe("5 allowed, 45 refused");
  expect(resultWords({ id: "F01", outcome: "as_expected", summary: "", hold_after_slay_ms: 290 }).text).toBe("Held after 290 ms");
  expect(resultWords({ id: "F02", outcome: "as_expected", summary: "", missed_ticks: [0, 0, 0] }).text).toBe("No tick missed");
  const bad = resultWords({ id: "J02", outcome: "unexpected", summary: "Gate answers: OK" });
  expect([bad.text, bad.ok]).toEqual(["Not as expected", false]);
  expect(resultWords({ id: "J01", outcome: "not_attempted", summary: "" }).ok).toBeNull();
});

function run(over: Partial<Run>): Run {
  return { id: "x", scenario: "idle", n: 1, title: "Nothing else running", gate_prio: 70, load: "none", secs: 20, at: "",
           expected: 2000, observed: 2000, late_ms: [], tick_off: [], worst_ms: 0.48, p99_ms: 0.27, late: 0, missing: 0,
           missed: 0, ...over };
}

test("Timing run lines say what happened, including a gate that never ran", () => {
  expect(runLine(run({}))).toEqual({ text: "Every tick on time · worst 0.48 ms", ok: true });
  expect(runLine(run({ missed: 37, worst_ms: 5.4 })).text).toBe("37 ticks missed · worst 5.40 ms");
  expect(runLine(run({ observed: 0, missed: 2000, worst_ms: null })).text).toBe("The gate never ran · 2,000 ticks missed");
  expect(yTop(run({ worst_ms: 0.5 }))).toBe(6);
  expect(yTop(run({ worst_ms: 12.2 }))).toBe(13);
  expect(yTop(run({ worst_ms: 400 }))).toBe(30);
});

test("Connect chips and boot lines stay honest", () => {
  expect(checkChip({ id: "gate", label: "", ok: true, detail: "", fix: null }).word).toBe("Running");
  expect(checkChip({ id: "planner", label: "", ok: false, detail: "", fix: "Add BRIDLE_LLM_KEY to .env" }).word).toBe("Not set up");
  expect(checkChip({ id: "data", label: "", ok: false, detail: "", fix: null }).word).toBe("Waiting");
  expect(bootLines(["BOOT armsim: attached /dev/motor", "BOOT ", "armgate: up"])).toEqual(["armsim: attached /dev/motor", "armgate: up"]);
  const h = unreachable();
  expect(h.all_ok).toBe(false);
  expect(h.checks.every((c) => !c.ok)).toBe(true);
});

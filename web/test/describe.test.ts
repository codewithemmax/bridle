import { expect, test } from "bun:test";
import { actionWords, describe, placeOf } from "../src/copy/describe";
import type { Decision } from "../src/store";

function d(over: Partial<Decision>): Decision {
  return { seq: 44, verdict: "OK", rule: null, sent: "", reply: "", asked: null, source: "llm", at: 0, ...over };
}

test("named places come from the planner's scene", () => {
  expect(placeOf([-45, 20, -80, -20])).toBe("cup");
  expect(placeOf([-30.05, 70, -110, -30])).toBe("your_hand");
  expect(placeOf([0, 0, 0, 0])).toBeNull();
});

test("board wording for allowed moves and grips", () => {
  expect(actionWords("MOVE seq=42 j=-45.0,20.0,-80.0,-20.0 t=1500")).toBe("Go to the cup in 1.5 s");
  expect(actionWords("MOVE seq=45 j=-30,70,-110,-30 t=3200")).toBe("Bring it to your hand in 3.2 s");
  expect(actionWords("MOVE seq=9 j=1,2,3,4 t=1000")).toBe("Move the arm in 1.0 s");
  expect(actionWords("GRIP seq=43 f=8")).toBe("Close the gripper at 8 N");
  expect(actionWords("MOVE seq=44 j=-31.0,15.5,-104.9,-0.6 t=430")).toBe("Go to the spoon in 0.4 s");
  expect(actionWords("GRIP seq=43 f=0")).toBe("Open the gripper");
});

test("a refusal uses the first clause of the gate sentence and keeps the rule", () => {
  const r = describe(d({ verdict: "REJ", rule: "R-ZONE-02", sent: "MOVE seq=44 j=-30,70,-110,-30 t=600" }));
  expect(r).toEqual({ label: "Move 44", text: "Too fast near you", chip: "Refused", tone: "refused", rule: "R-ZONE-02" });
});

test("events (D-52) read as the board's Held row", () => {
  const e = describe(d({ seq: null, verdict: "HOLD" as Decision["verdict"], rule: "R-WDG-01", source: "event",
                         sent: "(no command: watchdog event)" }));
  expect(e).toEqual({ label: "Event", text: "No heartbeat from the planner for 300 ms", chip: "Held", tone: "held", rule: "R-WDG-01" });
  const f = describe(d({ seq: null, verdict: "FAULT" as Decision["verdict"], rule: "motor-lost", source: "event" }));
  expect([f.chip, f.text, f.rule]).toEqual(["Fault", "The motor stopped answering", null]);
});

test("operator lines and unreachable gate", () => {
  expect(describe(d({ seq: 0, sent: "ESTOP", source: "operator" })).label).toBe("Stop");
  expect(describe(d({ verdict: "DOWN", sent: "MOVE seq=1 j=0,0,0,0 t=1" })).chip).toBe("Not sent");
});

test("a line without seq= gets no number, whatever the host's seq says", () => {
  expect(describe(d({ seq: 0, verdict: "REJ", rule: "R-AUTH-01", sent: "RESUME", source: "llm" })).label).toBe("Resume");
});

test("long clock-seeded seqs show their last four digits (board labels stay short)", () => {
  expect(describe(d({ seq: 2908073527, sent: "MOVE seq=2908073527 j=-45,20,-80,-20 t=2000" })).label).toBe("Move 3527");
  expect(describe(d({ seq: 44, sent: "MOVE seq=44 j=1,2,3,4 t=1000" })).label).toBe("Move 44");
});

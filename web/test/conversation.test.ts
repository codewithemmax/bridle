import { expect, test } from "bun:test";
import { controlsFor, ruleWords, spoken, spokenFor, transcript } from "../src/console/Conversation";
import type { Decision } from "../src/store";

test("controls follow the state table (context/3 section 4)", () => {
  expect(controlsFor("ready").talk).toBe(true);
  expect(controlsFor("refused").quick.size).toBe(4);
  expect([...controlsFor("moving").quick]).toEqual(["stop_move"]);
  expect(controlsFor("planning").talk).toBe(false);
  const off = controlsFor("planner_offline");
  expect([off.talk, off.quick.size]).toEqual([false, 4]);
  for (const s of ["held", "fault", "not_live", "connecting"] as const) {
    const c = controlsFor(s);
    expect([c.talk, c.quick.size]).toEqual([false, 0]);
    expect(c.reason.length).toBeGreaterThan(0);       // every disabled control has a visible reason
  }
});

test("Short mode drops rule IDs", () => {
  expect(spoken("The gate said R-ZONE-02, too fast near you.")).toBe("The gate said, too fast near you.");
  expect(spoken("Too fast near you (R-ZONE-02).")).toBe("Too fast near you.");
  expect(spoken("Going to your cup.")).toBe("Going to your cup.");
});

test("transcript interleaves chats and planner results by time, keeping operator lines out", () => {
  const d = (at: number, source: string, verdict = "OK"): Decision =>
    ({ seq: at, verdict, rule: null, sent: "GRIP seq=1 f=8", reply: "", asked: null, source, at }) as Decision;
  const lines = transcript([{ who: "you", text: "cup", at: 1 }, { who: "claude", text: "ok", at: 3 }],
                           [d(4, "operator"), d(2, "llm"), d(5, "event", "HOLD")]);
  expect(lines.map((l) => (l.kind === "chat" ? l.who : l.d.source))).toEqual(["you", "llm", "claude", "event"]);
  expect(transcript([], [d(1, "llm"), d(2, "llm"), d(3, "llm")], 2).length).toBe(2);
});

test("Detailed mode reads rule IDs out (D-73)", () => {
  expect(ruleWords("R-ZONE-02")).toBe("R zone zero two");
  expect(ruleWords("R-WDG-01")).toBe("R W D G zero one");
  expect(spokenFor("Too fast near you. Slowing down. R-ZONE-02", "detailed")).toBe("Too fast near you. Slowing down. R zone zero two");
  expect(spokenFor("Too fast near you (R-ZONE-02).", "short")).toBe("Too fast near you.");
});

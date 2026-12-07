import { describe, expect, test } from "bun:test";
import {
  EXAMPLE, gapMs, hiddenNote, markOf, nextMark, rowDecision, shortHash, timeLabel, timelineMarks, verifiedCard,
  type AuditRow, type AuditSummary, type AuditView,
} from "../src/screens/auditModel";

const row = (n: number, verdict: string, rule = "", over: Partial<AuditRow> = {}): AuditRow => ({
  n, kind: "decision", ms: n * 1000, path: "cmd", verdict, rule, sent: `MOVE seq=${n} j=0,0,0,0 t=1000`, reply: "",
  mode: "ARMED", j: [0, 0, 0, 0], seq: n, heartbeat: false, hash: "a".repeat(64), status: "ok", why: "", ...over,
});
const rows = [row(1, "OK"), row(2, "REJ", "R-ZONE-02"), row(3, "OK"), row(4, "REJ", "R-WDG-01"), row(5, "REJ", "R-VEL-01"),
  row(6, "OK", "", { kind: "chain-start", sent: "chain-start" })];

describe("marks", () => {
  test("refusal, hold and break marks", () => {
    expect(rows.map(markOf)).toEqual([null, "refusal", null, "hold", "refusal", "break"]);
  });
  test("next and previous refusal skip holds and wrap nowhere", () => {
    expect(nextMark(rows, 0, "refusal")).toBe(1);
    expect(nextMark(rows, 1, "refusal")).toBe(4);
    expect(nextMark(rows, 4, "refusal")).toBe(-1);
    expect(nextMark(rows, 4, "refusal", -1)).toBe(1);
  });
  test("timeline ticks sit by position, first at 0 and last at 100", () => {
    const t = timelineMarks(rows);
    expect(t.map((x) => x.mark)).toEqual(["refusal", "hold", "refusal", "break"]);
    expect(t[0].pct).toBeCloseTo(20); expect(t[3].pct).toBe(100);
    expect(timelineMarks([row(1, "OK")])).toEqual([]);
  });
});

describe("time and playback", () => {
  test("time is minutes and seconds since the gate started", () => {
    expect(timeLabel(0)).toBe("+0:00"); expect(timeLabel(278_400)).toBe("+4:38"); expect(timeLabel(3_725_000)).toBe("+62:05");
  });
  test("a gap is the real gap, at most 1 s, never negative", () => {
    expect(gapMs(row(1, "OK", "", { ms: 0 }), row(2, "OK", "", { ms: 400 }))).toBe(400);
    expect(gapMs(row(1, "OK", "", { ms: 0 }), row(2, "OK", "", { ms: 90_000 }))).toBe(1000);
    expect(gapMs(row(1, "OK", "", { ms: 500 }), row(2, "OK", "", { ms: 10 }))).toBe(0);   // gate restarted
  });
});

describe("rows as decisions", () => {
  test("a MOVE carries its request, other lines do not", () => {
    expect(rowDecision(row(1, "OK", "", { sent: "MOVE seq=9 j=1,2,3,4 t=2500" })).asked).toEqual({ j: [1, 2, 3, 4], t: 2500 });
    expect(rowDecision(row(1, "OK", "", { sent: "GRIP seq=9 f=8" })).asked).toBeNull();
    expect(rowDecision(row(1, "REJ", "R-FMT-02", { sent: "MOVE seq=9 j=a,b t=1" })).asked).toBeNull();
  });
  test("admin lines are operator decisions", () => {
    expect(rowDecision(row(1, "OK", "", { path: "admin", sent: "ESTOP" })).source).toBe("operator");
  });
});

describe("the Verified card", () => {
  const s: AuditSummary = { ...EXAMPLE.summary!, verified: true, checked: 412, records: 412, latest_hash: "7a".repeat(32), markers: [] };
  test("verified shows the count and the latest hash", () => {
    const c = verifiedCard({ available: true, summary: s, rows }, "12:12:03");
    expect(c.chip).toBe("Verified"); expect(c.title).toBe("All 412 records check out");
    expect(c.line).toContain(shortHash(s.latest_hash!)); expect(c.line).toContain("12:12:03");
  });
  test("a break names the record", () => {
    const c = verifiedCard({ available: true, summary: { ...s, verified: false, first_break: 17 }, rows }, "x");
    expect(c.title).toBe("Chain broken at record 17"); expect(c.tone).toBe("refused");
  });
  test("example data is never called Verified", () => {
    const c = verifiedCard(EXAMPLE, "x");
    expect(c.chip).toBe("Example run"); expect(JSON.stringify(c)).not.toContain("Verified");
  });
  test("old records only: no chain, not Verified", () => {
    const c = verifiedCard({ available: true, summary: { ...s, verified: false, latest_hash: null }, rows } as AuditView, "x");
    expect(c.chip).toBe("No chain");
  });
  test("hidden heartbeats are counted in words", () => {
    expect(hiddenNote({ ...s, heartbeats: 1234, plans: 0 })).toBe("1,234 heartbeats hidden");
    expect(hiddenNote({ ...s, heartbeats: 5, plans: 2 })).toContain("2 dry runs counted apart");
  });
});

describe("example data", () => {
  test("none of the board's sample numbers or text", () => {
    const all = JSON.stringify(EXAMPLE);
    for (const bad of ["412", "7f3a", "12:04:38", "You said", "Bring me my cup"]) expect(all).not.toContain(bad);
  });
});

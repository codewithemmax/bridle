import { describe, expect, test } from "bun:test";
import { NOT_LIVE_MS, ruleFromLast, TelemetryStore } from "../src/store";

function frame(over: Record<string, unknown> = {}) {
  return { t: "state", tick: 1, mode: "ARMED", j: [-90, 30, -60, 0], g: 0, hb: 40, jit: 0, jmax: 900,
           miss: 0, ok: 0, rej: 0, last: "-", frac: 1, ...over };
}

function setup() {
  let now = 0;
  const s = new TelemetryStore(() => now);
  return { s, tick: (ms: number) => { now += ms; }, at: (ms: number) => { now = ms; } };
}

describe("console state (context/3 section 4)", () => {
  test("connecting before the first frame, ready once ARMED and idle", () => {
    const { s } = setup();
    s.socket(true);
    expect(s.derive().state).toBe("connecting");
    s.apply({ t: "link", qnx: true, planner: "mock", permissive: false });
    s.apply(frame());
    expect(s.derive().state).toBe("ready");
  });

  test("not live after 1 s with no frame, live again on the next frame", () => {
    const { s, tick } = setup();
    s.socket(true);
    s.apply({ t: "link", qnx: true, planner: "mock", permissive: false });
    s.apply(frame());
    tick(NOT_LIVE_MS - 1);
    expect(s.derive().state).toBe("ready");
    tick(1);
    expect(s.derive().state).toBe("not_live");
    s.apply(frame());
    expect(s.derive().state).toBe("ready");
  });

  test("a closed socket is not live even with a fresh frame", () => {
    const { s } = setup();
    s.socket(true);
    s.apply(frame());
    s.socket(false);
    expect(s.derive().state).toBe("not_live");
  });

  test("held and fault carry the rule from last=", () => {
    const { s } = setup();
    s.socket(true);
    s.apply(frame({ mode: "HOLD", last: "HOLD:R-WDG-01:0" }));
    expect(s.derive()).toEqual({ state: "held", rule: "R-WDG-01", permissive: false });
    s.apply(frame({ mode: "FAULT", last: "FAULT:motor-lost:0" }));
    expect(s.derive().state).toBe("fault");
  });

  test("moving while frac < 1, planning while a request waits for its first answer", () => {
    const { s } = setup();
    s.socket(true);
    s.apply({ t: "link", qnx: true, planner: "claude", permissive: false });
    s.apply(frame({ frac: 0.4 }));
    expect(s.derive().state).toBe("moving");
    s.apply(frame({ frac: 1 }));
    s.markSay();
    expect(s.derive().state).toBe("planning");
    s.apply({ t: "chat", who: "claude", text: "Going to your cup." });
    expect(s.derive().state).toBe("ready");
  });

  test("planning also follows the transcript: a You line with no answer yet, from any tab", () => {
    const { s, tick } = setup();
    s.socket(true);
    s.apply({ t: "link", qnx: true, planner: "claude", permissive: false });
    s.apply(frame({ frac: 1 }));
    s.apply({ t: "chat", who: "you", text: "Now to my hand.", at: 0 });
    expect(s.derive().state).toBe("planning");
    s.apply({ t: "decision", seq: 45, verdict: "OK", rule: null, sent: "MOVE", reply: "OK", asked: null, source: "llm", at: 0 });
    expect(s.derive().state).toBe("ready");
    s.apply({ t: "chat", who: "you", text: "And back.", at: 1 });
    tick(61_000);
    s.apply(frame({ frac: 1 }));
    expect(s.derive().state).toBe("ready");          // a lost answer can't leave it planning
  });

  test("refused shows the newest planner decision's rule; operator lines do not count", () => {
    const { s } = setup();
    s.socket(true);
    s.apply({ t: "link", qnx: true, planner: "claude", permissive: false });
    s.apply(frame());
    s.apply({ t: "decision", seq: 44, verdict: "REJ", rule: "R-ZONE-02", sent: "MOVE ...", reply: "REJ ...",
              asked: { j: [0, 0, 0, 0], t: 600 }, source: "llm" });
    s.apply({ t: "decision", seq: 0, verdict: "OK", rule: null, sent: "RESUME", reply: "OK", asked: null,
              source: "operator" });
    expect(s.derive()).toEqual({ state: "refused", rule: "R-ZONE-02", permissive: false });
    s.apply({ t: "decision", seq: 45, verdict: "OK", rule: null, sent: "MOVE ...", reply: "OK", asked: null,
              source: "llm" });
    expect(s.derive().state).toBe("ready");
  });

  test("planner offline when idle; permissive is a band over any state", () => {
    const { s } = setup();
    s.socket(true);
    s.apply(frame());
    s.apply({ t: "link", qnx: true, planner: "offline", permissive: true });
    expect(s.derive()).toEqual({ state: "planner_offline", rule: null, permissive: true });
  });

  test("decisions are newest first and capped; chat and boot are kept in order", () => {
    const { s } = setup();
    for (let i = 0; i < 60; i++) {
      s.apply({ t: "decision", seq: i, verdict: "OK", rule: null, sent: "HB", reply: "OK", asked: null, source: "mock" });
    }
    expect(s.decisions.length).toBe(50);
    expect(s.decisions[0].seq).toBe(59);
    s.apply({ t: "boot", line: "armgate: ready (HOLD)" });
    expect(s.boot).toEqual(["armgate: ready (HOLD)"]);
  });

  test("unknown messages change nothing and do not notify", () => {
    const { s } = setup();
    let n = 0;
    s.subscribe(() => n++);
    s.apply({ t: "nonsense" });
    expect(n).toBe(0);
  });
});

test("ruleFromLast", () => {
  expect(ruleFromLast("REJ:R-ZONE-02:44")).toBe("R-ZONE-02");
  expect(ruleFromLast("OK:-:44")).toBeNull();
  expect(ruleFromLast("-")).toBeNull();
  expect(ruleFromLast(undefined)).toBeNull();
});

test("chat and decision times come from the host, not from when the page received them", () => {
  const s = new TelemetryStore(() => 0);
  s.apply({ t: "chat", who: "you", text: "Bring me my cup.", at: 1764577200000 });
  s.apply({ t: "decision", seq: 1, verdict: "OK", rule: null, sent: "HB", reply: "OK", asked: null, source: "mock", at: 1764577201000 });
  expect(s.chats[0].at).toBe(1764577200000);
  expect(s.decisions[0].at).toBe(1764577201000);
});

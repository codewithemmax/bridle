import { expect, test } from "bun:test";
import { tip, toPx, type Joints } from "../src/console/geometry";
import { growRein, reinGlyph, reinSvg, startRein } from "../src/motif/rein";
import type { Decision, StateFrame } from "../src/store";

const REST: Joints = [-90, 30, -60, 0];
const CUP: Joints = [-45, 20, -80, -20];

function decision(over: Partial<Decision>): Decision {
  return { seq: 44, verdict: "OK", rule: null, sent: "MOVE seq=44 j=-45,20,-80,-20 t=1200", reply: "OK seq=44 eta=1200",
           asked: { j: CUP, t: 1200 }, source: "llm", at: 0, ...over };
}
function frame(j: Joints): StateFrame {
  return { tick: 1, mode: "ARMED", j, g: 0, hb: 40, jit: 0, jmax: 0, miss: 0, ok: 1, rej: 0, last: "-", frac: 0.5 };
}

test("asked follows the gate's 17 samples from where the arm was to what was asked", () => {
  const r = startRein(decision({}), REST)!;
  expect(r.asked.length).toBe(17);
  expect(r.asked[0]).toEqual(toPx(tip(REST)));
  expect(r.asked[16]).toEqual(toPx(tip(CUP)));
});

test("done grows only from state frames, and only for an accepted move", () => {
  const r = startRein(decision({}), REST)!;
  expect(r.done.length).toBe(1);
  growRein(r, frame([-70, 25, -70, -10]));
  growRein(r, frame([-70, 25, -70, -10]));         // no movement: no new point
  growRein(r, frame(CUP));
  expect(r.done.length).toBe(3);
  const rej = startRein(decision({ verdict: "REJ", rule: "R-ZONE-02" }), REST)!;
  growRein(rej, frame(CUP));
  expect(rej.done.length).toBe(0);
  expect(reinSvg(rej)).toContain("Refused here");
  expect(reinSvg(rej)).not.toContain("rein-done");
});

test("no request, no rein", () => {
  expect(startRein(decision({ asked: null }), REST)).toBeNull();
  expect(startRein(decision({ verdict: "TIMEOUT" }), REST)).toBeNull();
});

test("the label states the asked duration from the command", () => {
  expect(reinSvg(startRein(decision({}), REST)!)).toContain("Claude asked · 1.2 s");
});

test("glyphs: done is the executed fraction, refused and held get their marks", () => {
  const half = reinGlyph(96, "OK", 0.5);
  expect(half).toContain('width="96"');
  expect(half).toContain("H48.0");                 // 2 + 0.5 * 92
  expect(reinGlyph(48, "REJ", 0)).toContain("rein-refused");
  expect(reinGlyph(48, "REJ", 0)).not.toContain("rein-done");
  expect(reinGlyph(96, "OK", 0.3, true)).toContain("rein-held");
});

test("the label ends left of the strand, never on the person (x < 880)", () => {
  const svg = reinSvg(startRein(decision({ asked: { j: [-30, 70, -110, -30], t: 1400 } }), REST)!);
  const x = Number(svg.match(/class="rein-label" text-anchor="end" x="(\d+)"/)![1]);
  expect(x).toBeLessThan(880);
});

test("a refusal's labels end left of the arm, so they sit on neither the arm nor her", () => {
  const svg = reinSvg(startRein(decision({ verdict: "REJ", rule: "R-ZONE-02", asked: { j: [-30, 70, -110, -30], t: 600 } }), CUP)!);
  const xs = [...svg.matchAll(/text-anchor="end" x="(\d+)"/g)].map((m) => Number(m[1]));
  expect(xs.length).toBe(2);
  for (const x of xs) expect(x).toBeLessThanOrEqual(772);
});

test("a hold part way marks 'Stopped here' where the arm was, and done stops growing", () => {
  const r = startRein(decision({}), REST)!;
  growRein(r, frame([-70, 25, -70, -10]));
  const mid: Joints = [-60, 23, -74, -14];
  growRein(r, { ...frame(mid), mode: "HOLD", frac: 0.6 });
  expect(r.stopped).toEqual(toPx(tip(mid)));
  const n = r.done.length;
  growRein(r, { ...frame(CUP), mode: "HOLD", frac: 0.6 });
  expect(r.done.length).toBe(n);
  expect(reinSvg(r)).toContain("Stopped here");
  const done = startRein(decision({}), REST)!;
  growRein(done, { ...frame(CUP), mode: "HOLD", frac: 1 });   // held after the move finished: no mark
  expect(done.stopped).toBeNull();
});

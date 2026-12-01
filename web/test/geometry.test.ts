import { expect, test } from "bun:test";
import { BASE_PX, chain, HEAD_PX, PX_PER_M, samples, tip, toPx, type Joints } from "../src/console/geometry";

const POSES: Record<string, Joints> = {             // D-39, host/bridle_host/planner/scene.py
  rest: [-90, 30, -60, 0], cup: [-45, 20, -80, -20], your_hand: [-30, 70, -110, -30],
};

test("scale and base follow D-50", () => {
  expect(PX_PER_M).toBeCloseTo(297.78, 2);
  expect(BASE_PX.x).toBeCloseTo(788.6, 1);
  expect(BASE_PX.y).toBe(450);
});

test("the gate's head sphere sits on her drawn head", () => {
  const head = toPx({ x: 0.7, y: 0, z: 0.45 });
  expect(head.x).toBeCloseTo(HEAD_PX.x, 6);
  expect(head.y).toBeCloseTo(HEAD_PX.y, 6);
});

test("FK matches fk.c's known poses (test_fk.py)", () => {
  expect(tip([0, 0, 0, 0])).toEqual({ x: expect.closeTo(0.65, 9), y: expect.closeTo(0, 9), z: expect.closeTo(0.3, 9) });
  const up = tip([0, 90, 0, 0]);
  expect(up.x).toBeCloseTo(0, 9);
  expect(up.z).toBeCloseTo(0.95, 9);
  const t = tip([0, 30, -60, 0]);
  expect(t.x).toBeCloseTo(0.65 * Math.cos(Math.PI / 6), 9);
  expect(t.z).toBeCloseTo(0.275, 9);
});

test("the hand-off point is drawn next to her hand (her drawn hand is at x 884)", () => {
  const p = toPx(tip(POSES.your_hand));
  expect(Math.abs(p.x - 884)).toBeLessThan(15);
});

test("the chain has base, shoulder, elbow, wrist and tip, base on the table", () => {
  const c = chain(POSES.rest);
  expect(c.length).toBe(5);
  expect(toPx(c[0])).toEqual(BASE_PX);
  expect(c[1].z).toBeCloseTo(0.3, 9);
});

test("samples include both ends, 17 points", () => {
  const s = samples(POSES.rest, POSES.cup);
  expect(s.length).toBe(17);
  expect(s[0]).toEqual(POSES.rest);
  expect(s[16]).toEqual(POSES.cup);
});

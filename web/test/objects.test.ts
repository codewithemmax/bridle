import { expect, test } from "bun:test";
import objectsJson from "../src/generated/objects.json";
import { BASE_PX, PX_PER_M, tip, toPx, type Joints } from "../src/console/geometry";
import { describeObjects, EMPTY_TABLE, FACE_BOX, labelSvg, layout, objectPos, objectsSvg, OBJECTS,
         targetLabel, type TableFrame } from "../src/console/objects";
import { TelemetryStore } from "../src/store";
import tokens from "../src/tokens.css" with { type: "text" };

const REST: Joints = [-90, 30, -60, 0];
const CUP: Joints = [-45, 20, -80, -20];          // the cup's grasp pose (D-39, objects.yaml)

test("the mapping: metres to scene px, the same toPx the arm and rein use", () => {
  expect(toPx({ x: 0, y: 0, z: 0 })).toEqual({ x: BASE_PX.x, y: BASE_PX.y });
  const p = toPx({ x: 0.3, y: -0.3, z: 0.1 });
  expect(p.x).toBeCloseTo(BASE_PX.x + 0.3 * PX_PER_M, 9);
  expect(p.y).toBeCloseTo(BASE_PX.y - 0.1 * PX_PER_M, 9);
  expect(toPx({ x: 0.3, y: 0.3, z: 0.1 })).toEqual(p);   // side view: y drops out
});

test("the drawing uses the generated objects, five of them", () => {
  expect(OBJECTS.map((o) => o.id)).toEqual(["cup", "spoon", "remote", "plate", "jug"]);
  expect(OBJECTS).toEqual(objectsJson as typeof OBJECTS);
});

test("each object sits on the drawn table top at its spot", () => {
  const placed = layout(EMPTY_TABLE, REST);
  for (const p of placed) {
    const o = OBJECTS.find((x) => x.id === p.id)!;
    expect(p.y + p.h).toBeCloseTo(BASE_PX.y, 6);                       // z = 0: the table top
    expect(p.x + p.w / 2).toBeCloseTo(BASE_PX.x + o.pos[0] * PX_PER_M, 6);
    expect(p.held).toBe(false);
    expect(p.x + p.w / 2).toBeLessThan(900);                            // inside the table edge
  }
});

test("far objects draw first, so near ones are on top", () => {
  const ys = layout(EMPTY_TABLE, REST).map((p) => p.depth);
  expect([...ys].sort((a, b) => b - a)).toEqual(ys);
});

test("a held object is drawn at the gripper, from the host's flag only", () => {
  const cup = OBJECTS[0];
  const held: TableFrame = { held: "cup", target: null, spots: {} };
  const t = tip(CUP);
  const at = objectPos(cup, held, CUP);
  expect(at.z).toBeCloseTo(t.z - cup.grasp[2], 9);
  // moves with the joints
  const j2: Joints = [-30, 70, -110, -30];
  expect(objectPos(cup, held, j2).z).toBeCloseTo(tip(j2).z - cup.grasp[2], 9);
  expect(layout(held, j2).find((p) => p.id === "cup")!.held).toBe(true);
  // the same pose with no held flag: the cup stays on its spot (no guessing from grip)
  expect(objectPos(cup, EMPTY_TABLE, j2)).toEqual({ x: cup.pos[0], y: cup.pos[1], z: cup.pos[2] });
});

test("the host's spots move an object (the cup put on the plate)", () => {
  const table: TableFrame = { held: null, target: null, spots: { cup: [0.3, 0.3, 0.02] } };
  expect(objectPos(OBJECTS[0], table, REST)).toEqual({ x: 0.3, y: 0.3, z: 0.02 });
});

test("only the current target gets a name, 18 px, and never over her face", () => {
  const none = layout(EMPTY_TABLE, REST);
  expect(targetLabel(none, EMPTY_TABLE)).toBeNull();
  for (const o of OBJECTS) {
    const table: TableFrame = { held: null, target: o.id, spots: {} };
    const l = targetLabel(layout(table, REST), table)!;
    expect(l.text).toBe(o.label);
    const x0 = l.anchor === "end" ? l.x - l.text.length * 10 : l.x - l.text.length * 5;
    const x1 = l.anchor === "end" ? l.x : l.x + l.text.length * 5;
    const overlaps = x1 > FACE_BOX.x0 && x0 < FACE_BOX.x1 && l.y > FACE_BOX.y0 && l.y - 18 < FACE_BOX.y1;
    expect(overlaps).toBe(false);
  }
  // held at her hand-off point, near her face: still kept off it
  const table: TableFrame = { held: "remote", target: "remote", spots: {} };
  const l = targetLabel(layout(table, [-30, 70, -110, -30]), table)!;
  expect(l.x).toBeLessThanOrEqual(FACE_BOX.x0);
  expect(labelSvg(l, false)).toContain(">TV remote</text>");
  expect(labelSvg(l, true)).toBe("");                     // not live: no label
});

test("the objects layer uses existing tokens only and no hazard look", () => {
  const svg = objectsSvg(layout(EMPTY_TABLE, REST), false);
  const used = [...svg.matchAll(/var\((--[a-z0-9-]+)\)/g)].map((m) => m[1]);
  expect(used.length).toBe(5);
  for (const t of used) expect(tokens).toContain(`${t}:`);
  for (const bad of ["--held", "--zone", "--refused", "hatch"]) expect(svg).not.toContain(bad);
  expect(objectsSvg(layout(EMPTY_TABLE, REST), true)).toContain('class="scene-object dead"');
});

test("the text alternative lists the objects and the target, and says simulated", () => {
  expect(describeObjects(EMPTY_TABLE)).toBe("On the simulated table: cup, spoon, TV remote, plate and water jug.");
  const t: TableFrame = { held: "cup", target: "plate", spots: {} };
  expect(describeObjects(t)).toContain("The arm holds the cup. It is heading for the plate.");
  expect(describeObjects(t).toLowerCase()).not.toMatch(/sees|detect|recogni/);
});

test("the store keeps the host's objects message", () => {
  const s = new TelemetryStore(() => 0);
  s.apply({ t: "objects", held: "spoon", target: "spoon", spots: { spoon: [0.2, -0.1, 0.1] } });
  expect(s.table).toEqual({ held: "spoon", target: "spoon", spots: { spoon: [0.2, -0.1, 0.1] } });
  s.apply({ t: "objects", held: null, target: null, spots: {} });
  expect(s.table.held).toBeNull();
});

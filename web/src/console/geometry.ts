/* geometry.ts: where the arm is drawn (D-50). A side view of the gate's own geometry: x toward
   her is screen x, z up is screen y, the lateral y is depth and drops out. For drawing only;
   the gate recomputes everything in C and never sees these numbers. */
import limits from "../generated/limits.json";

export type Joints = [number, number, number, number];
export interface P3 { x: number; y: number; z: number; }
export interface P2 { x: number; y: number; }

// The drawing's scale: her head centre is 134 px above the table top = GEO_HEAD_Z (0.45 m).
export const TABLE_TOP_PX = 450;
export const HEAD_PX: P2 = { x: 997, y: 316 };
export const PX_PER_M = (TABLE_TOP_PX - HEAD_PX.y) / limits.GEO_HEAD_Z;
// Arm base on the table top, GEO_HEAD_X back from her head (D-50).
export const BASE_PX: P2 = { x: HEAD_PX.x - limits.GEO_HEAD_X * PX_PER_M, y: TABLE_TOP_PX };

const RAD = Math.PI / 180;

/* Base, shoulder, elbow, wrist and gripper tip in scene metres (mirrors src/common/fk.c). */
export function chain(j: Joints): P3[] {
  const yaw = j[0] * RAD;
  const a1 = j[1] * RAD;
  const a2 = a1 + j[2] * RAD;
  const a3 = a2 + j[3] * RAD;
  const pts: Array<[number, number]> = [[0, 0], [0, limits.GEO_SHOULDER_Z]];   // (r, z)
  const links: Array<[number, number]> = [[limits.GEO_L1, a1], [limits.GEO_L2, a2], [limits.GEO_L3, a3]];
  for (const [len, ang] of links) {
    const [r, z] = pts[pts.length - 1];
    pts.push([r + len * Math.cos(ang), z + len * Math.sin(ang)]);
  }
  return pts.map(([r, z]) => ({ x: r * Math.cos(yaw), y: r * Math.sin(yaw), z }));
}

export function tip(j: Joints): P3 {
  return chain(j)[4];
}

export function toPx(p: P3): P2 {
  return { x: BASE_PX.x + p.x * PX_PER_M, y: BASE_PX.y - p.z * PX_PER_M };
}

/* The gate's sampled path: k/16 of the joint-space line, k = 0..16 (start included). */
export function samples(from: Joints, to: Joints, n = 16): Joints[] {
  const out: Joints[] = [];
  for (let k = 0; k <= n; k++) {
    const s = k / n;
    out.push(from.map((a, i) => a + (to[i] - a) * s) as Joints);
  }
  return out;
}

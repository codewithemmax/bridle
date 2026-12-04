/* objects.ts: the objects on the simulated table (U-18), for drawing only. Shapes and spots
   come from generated objects.json (scene/objects.yaml) and the host's "objects" message;
   what is held is the host's flag, never decided here. A held object is drawn at the
   gripper tip from the state frame's joints. Same scene-to-screen mapping as the arm and
   the rein (geometry.ts toPx), side view: the lateral y only orders the drawing. */
import objectsData from "../generated/objects.json";
import { tip, toPx, type Joints, type P3 } from "./geometry";

export interface ObjectSpec {
  id: string;
  label: string;
  pos: [number, number, number];
  grasp: [number, number, number];
  pitch: number;
  approach: [number, number, number];
  grip_n: number;
  surface_dz: number | null;
}

/* The host's copy of the table (context/2 section 4, U-18). */
export interface TableFrame {
  held: string | null;
  target: string | null;
  spots: Record<string, [number, number, number]>;
}

export const OBJECTS = objectsData as ObjectSpec[];
export const EMPTY_TABLE: TableFrame = { held: null, target: null, spots: {} };

/* Drawn size and fill. Fills are existing scene tokens only (tokens.css): no new colours,
   and nothing here looks like a hazard (no held tint, hatch or hazard outline). */
const LOOK: Record<string, { w: number; h: number; rx: number; fill: string }> = {
  cup: { w: 34, h: 40, rx: 4, fill: "--scene-cup" },
  spoon: { w: 40, h: 6, rx: 3, fill: "--scene-metal" },
  remote: { w: 44, h: 10, rx: 3, fill: "--scene-chair" },
  plate: { w: 72, h: 7, rx: 3, fill: "--scene-cup" },
  jug: { w: 40, h: 56, rx: 6, fill: "--scene-metal" },
};
const DEFAULT_LOOK = { w: 30, h: 30, rx: 4, fill: "--scene-metal" };

export interface Placed {
  id: string;
  label: string;
  x: number;        // top-left, scene px
  y: number;
  w: number;
  h: number;
  rx: number;
  fill: string;     // a CSS custom property name
  held: boolean;
  depth: number;    // metres along y; larger is further from the viewer
}

/* Where each object is in metres: at the gripper (tip minus its grasp offset) if held,
   else the host's spot, else where objects.yaml put it. */
export function objectPos(o: ObjectSpec, table: TableFrame, j: Joints | null): P3 {
  if (table.held === o.id && j) {
    const t = tip(j);
    return { x: t.x - o.grasp[0], y: t.y - o.grasp[1], z: t.z - o.grasp[2] };
  }
  const s = table.spots[o.id] ?? o.pos;
  return { x: s[0], y: s[1], z: s[2] };
}

/* Every object placed in scene px, far ones first so near ones draw on top. */
export function layout(table: TableFrame, j: Joints | null, objs: ObjectSpec[] = OBJECTS): Placed[] {
  return objs.map((o) => {
    const look = LOOK[o.id] ?? DEFAULT_LOOK;
    const p = objectPos(o, table, j);
    const at = toPx(p);                        // bottom centre of the object
    return { id: o.id, label: o.label, x: at.x - look.w / 2, y: at.y - look.h, w: look.w, h: look.h,
             rx: look.rx, fill: look.fill, held: table.held === o.id && !!j, depth: p.y };
  }).sort((a, b) => b.depth - a.depth);
}

/* Her face in the room drawing (room.svg: head ellipse at 997, 316, with the head wrap). A
   label never overlaps it (context/3 s7: labels are kept off the person). */
export const FACE_BOX = { x0: 950, y0: 246, x1: 1080, y1: 360 };
export const LABEL_PX = 18;

export interface Label { text: string; x: number; y: number; anchor: "middle" | "end"; }

/* The current target's name only, 18 px, just above it; moved left of her face if needed. */
export function targetLabel(placed: Placed[], table: TableFrame): Label | null {
  const p = placed.find((o) => o.id === table.target);
  if (!p) return null;
  const cx = p.x + p.w / 2;
  const y = p.y - 10;
  const half = (p.label.length * LABEL_PX * 0.55) / 2;     // generous width estimate
  const hitsFace = cx + half > FACE_BOX.x0 && cx - half < FACE_BOX.x1 &&
    y > FACE_BOX.y0 && y - LABEL_PX < FACE_BOX.y1;
  if (hitsFace) return { text: p.label, x: FACE_BOX.x0 - 12, y, anchor: "end" };
  return { text: p.label, x: cx, y, anchor: "middle" };
}

const esc = (t: string) => t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c] as string));

/* The objects layer (between the room and the arm). dead = Not live: dashed, unfilled. */
export function objectsSvg(placed: Placed[], dead: boolean): string {
  return placed.map((o) =>
    `<rect class="scene-object${dead ? " dead" : ""}" data-id="${esc(o.id)}" x="${o.x.toFixed(1)}" ` +
    `y="${o.y.toFixed(1)}" width="${o.w}" height="${o.h}" rx="${o.rx}" style="fill: var(${o.fill})"></rect>`).join("");
}

export function labelSvg(label: Label | null, dead: boolean): string {
  if (!label || dead) return "";
  return `<text class="scene-object-label" x="${label.x.toFixed(1)}" y="${label.y.toFixed(1)}" ` +
    `text-anchor="${label.anchor}">${esc(label.text)}</text>`;
}

/* The scene's text alternative for the objects (context/3 s8): what is on the table, what
   the arm holds, what it is heading for. "Simulated", and never "sees" or "detects". */
/* "Cup" -> "cup", but "TV remote" stays: an acronym keeps its capitals. */
export function inSentence(label: string): string {
  return /^[A-Z][A-Z]/.test(label) ? label : label.charAt(0).toLowerCase() + label.slice(1);
}

export function describeObjects(table: TableFrame, objs: ObjectSpec[] = OBJECTS): string {
  const name = (id: string | null) => {
    const o = objs.find((x) => x.id === id);
    return o ? inSentence(o.label) : id ?? "";
  };
  const list = objs.map((o) => inSentence(o.label));
  const last = list.length > 1 ? `${list.slice(0, -1).join(", ")} and ${list[list.length - 1]}` : list.join("");
  let out = `On the simulated table: ${last}.`;
  if (table.held) out += ` The arm holds the ${name(table.held)}.`;
  if (table.target && table.target !== table.held) out += ` It is heading for the ${name(table.target)}.`;
  return out;
}

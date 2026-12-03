/* models3d.ts: procedural models for the 3D view (D-63, D-64). Built in code, so no asset
   downloads and no third-party licences. The arm follows the style of industrial arms (joint
   housings across the pitch axis, tube links, accent rings, a parallel gripper) but uses the
   exact kinematics of limits.h, so the pose drawn is the pose the gate checked. She is drawn
   after the board illustration: head wrap, teal top, seated in a wheelchair at the table.
   Robot frame: x toward her, y to her left, z up (metres). */
import * as THREE from "three";
import limits from "../generated/limits.json";

export function css(name: string, fallback: string): THREE.Color {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return new THREE.Color(v || fallback);
}

export function mat(color: string, fallback: string, rough = 0.6, metal = 0): THREE.MeshStandardMaterial {
  return new THREE.MeshStandardMaterial({ color: css(color, fallback), roughness: rough, metalness: metal });
}

function shadowed<T extends THREE.Object3D>(o: T): T {
  o.traverse((c) => {
    if ((c as THREE.Mesh).isMesh) { c.castShadow = true; c.receiveShadow = true; }
  });
  return o;
}

/* A capsule from a to b (world or parent coordinates). */
export function limb(a: THREE.Vector3, b: THREE.Vector3, r: number, m: THREE.Material): THREE.Mesh {
  const d = new THREE.Vector3().subVectors(b, a);
  const len = Math.max(d.length() - 2 * r, 0.001);
  const mesh = new THREE.Mesh(new THREE.CapsuleGeometry(r, len, 6, 16), m);
  mesh.position.copy(a).addScaledVector(d, 0.5);
  mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), d.normalize());
  return shadowed(mesh);
}

function cyl(r: number, h: number, m: THREE.Material, axis: "x" | "y" | "z", seg = 32): THREE.Mesh {
  const c = new THREE.Mesh(new THREE.CylinderGeometry(r, r, h, seg), m);
  if (axis === "z") c.rotation.x = Math.PI / 2;
  if (axis === "x") c.rotation.z = Math.PI / 2;
  return shadowed(c);
}

/* ------------------------------------------------------------------ the arm */

export interface ArmModel {
  root: THREE.Group;           // base, at the origin
  yaw: THREE.Group;            // turns about z (joint 0)
  pitch: THREE.Group[];        // three joints that pitch about their local y (joints 1 to 3)
  tip: THREE.Group;            // the gripper frame
  fingers: THREE.Mesh[];       // slide along y with the grip
  materials: THREE.MeshStandardMaterial[];
}

export function buildArm(): ArmModel {
  const shell = mat("--scene-metal", "#E9ECEE", 0.35, 0.15);
  const joint = mat("--scene-metal-d", "#3A3F44", 0.45, 0.3);
  const accent = mat("--rein", "#1F4E8C", 0.4, 0.1);
  const materials = [shell, joint, accent];
  const root = new THREE.Group();

  // base: a flange on the table, a column up to the shoulder
  const flange = cyl(0.11, 0.025, joint, "z");
  flange.position.z = 0.0125;
  const column = cyl(0.075, limits.GEO_SHOULDER_Z - 0.07, shell, "z");
  column.position.z = (limits.GEO_SHOULDER_Z - 0.07) / 2 + 0.025;
  const ring = cyl(0.078, 0.012, accent, "z");
  ring.position.z = 0.06;
  root.add(flange, column, ring);

  const yaw = new THREE.Group();
  yaw.position.z = limits.GEO_SHOULDER_Z;
  root.add(yaw);

  const lens = [limits.GEO_L1, limits.GEO_L2, limits.GEO_L3];
  const housingR = [0.06, 0.05, 0.038];
  const tubeR = [0.034, 0.028, 0.022];
  const pitch: THREE.Group[] = [];
  let parent: THREE.Object3D = yaw;
  lens.forEach((len, i) => {
    const j = new THREE.Group();
    parent.add(j);
    // joint housing across the pitch axis (y), dark caps with an accent ring
    const housing = cyl(housingR[i], housingR[i] * 2.1, shell, "y");
    const capL = cyl(housingR[i] * 0.82, 0.01, joint, "y");
    capL.position.y = housingR[i] * 1.06;
    const capR = capL.clone();
    capR.position.y = -housingR[i] * 1.06;
    const band = cyl(housingR[i] * 1.02, 0.01, accent, "y");
    band.position.y = housingR[i] * 0.7;
    j.add(housing, capL, capR, band);
    // the link: a tube along local x, from housing to the next joint
    const tube = limb(new THREE.Vector3(housingR[i] * 0.6, 0, 0), new THREE.Vector3(len, 0, 0), tubeR[i], shell);
    j.add(tube);
    const end = new THREE.Group();
    end.position.x = len;
    j.add(end);
    pitch.push(j);
    parent = end;
  });

  // parallel gripper on the last link's end
  const tip = parent as THREE.Group;
  const palm = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.09, 0.04), joint);
  palm.position.x = 0.005;
  tip.add(shadowed(palm));
  const fingers: THREE.Mesh[] = [];
  for (const s of [-1, 1]) {
    const f = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.012, 0.03), joint);
    f.position.set(0.045, s * 0.04, 0);
    tip.add(shadowed(f));
    fingers.push(f);
  }
  return { root, yaw, pitch, tip, fingers, materials };
}

/* ------------------------------------------------------------ the person */

const FLOOR_Z = -0.76;
const SEAT_Z = -0.3;

export function buildPerson(): THREE.Group {
  const g = new THREE.Group();
  const skin = mat("--scene-skin", "#6B3F28", 0.7);
  const top = mat("--scene-top", "#3F6E73", 0.85);
  const legs = mat("--scene-wrap", "#B5763C", 0.85);
  const wrap = mat("--scene-wrap", "#B5763C", 0.8);
  const shoe = mat("--scene-chair", "#2F3437", 0.6);
  const V = (x: number, y: number, z: number) => new THREE.Vector3(x, y, z);

  const hx = limits.GEO_HEAD_X;
  const hz = limits.GEO_HEAD_Z;
  // head with a wrap, as in the illustration; a neck to the shoulders
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.09, 32, 24), skin);
  head.position.set(hx, 0, hz);
  head.scale.set(1, 0.92, 1.1);
  const hat = new THREE.Mesh(new THREE.SphereGeometry(0.095, 32, 16, 0, Math.PI * 2, 0, Math.PI * 0.55), wrap);
  hat.position.set(hx + 0.01, 0, hz + 0.02);
  hat.rotation.y = -0.35;
  const knot = new THREE.Mesh(new THREE.SphereGeometry(0.035, 16, 12), wrap);
  knot.position.set(hx + 0.06, 0, hz + 0.1);
  g.add(shadowed(head), shadowed(hat), shadowed(knot));
  g.add(limb(V(hx + 0.03, 0, hz - 0.07), V(hx + 0.05, 0, hz - 0.17), 0.035, skin));

  // torso, seated upright
  const shoulder = V(hx + 0.05, 0, hz - 0.2);
  const hip = V(hx + 0.08, 0, SEAT_Z + 0.06);
  g.add(limb(hip, shoulder, 0.12, top));

  // legs: thighs forward under the table, shins down, feet on the footrest
  for (const s of [-1, 1]) {
    const h = V(hip.x, s * 0.09, SEAT_Z + 0.06);
    const knee = V(hip.x - 0.4, s * 0.1, SEAT_Z + 0.07);
    const ankle = V(knee.x + 0.02, s * 0.1, FLOOR_Z + 0.14);
    g.add(limb(h, knee, 0.065, legs), limb(knee, ankle, 0.05, legs));
    const foot = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.08, 0.06), shoe);
    foot.position.set(ankle.x - 0.04, s * 0.1, FLOOR_Z + 0.1);
    g.add(shadowed(foot));
  }

  // arms: her right arm (toward the arm, y < 0) reaches onto the table; the left rests on her lap
  const shR = V(shoulder.x, -0.15, shoulder.z - 0.02);
  const elR = V(shoulder.x - 0.12, -0.17, 0.04);
  const handR = V(limits.GEO_BODY_X - 0.1, -0.15, 0.03);
  g.add(limb(shR, elR, 0.04, top), limb(elR, handR, 0.034, skin));
  const palmR = new THREE.Mesh(new THREE.SphereGeometry(0.04, 16, 12), skin);
  palmR.position.copy(handR);
  palmR.scale.set(1.3, 0.9, 0.6);
  g.add(shadowed(palmR));
  const shL = V(shoulder.x, 0.15, shoulder.z - 0.02);
  const elL = V(shoulder.x + 0.02, 0.17, SEAT_Z + 0.22);
  const handL = V(shoulder.x - 0.18, 0.12, SEAT_Z + 0.16);
  g.add(limb(shL, elL, 0.04, top), limb(elL, handL, 0.034, skin));

  g.add(buildWheelchair(hip));
  return g;
}

function buildWheelchair(hip: THREE.Vector3): THREE.Group {
  const g = new THREE.Group();
  const frame = mat("--scene-chair", "#2F3437", 0.4, 0.5);
  const spoke = mat("--scene-spoke", "#7D8286", 0.4, 0.6);
  const seatMat = mat("--scene-chair", "#2F3437", 0.9);
  const V = (x: number, y: number, z: number) => new THREE.Vector3(x, y, z);

  // seat and backrest
  const seat = new THREE.Mesh(new THREE.BoxGeometry(0.44, 0.44, 0.05), seatMat);
  seat.position.set(hip.x - 0.12, 0, SEAT_Z);
  const back = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.42, 0.42), seatMat);
  back.position.set(hip.x + 0.14, 0, SEAT_Z + 0.24);
  g.add(shadowed(seat), shadowed(back));

  // large wheels with spokes, either side
  const wheelR = 0.3;
  for (const s of [-1, 1]) {
    const wc = V(hip.x + 0.02, s * 0.27, FLOOR_Z + wheelR);
    const rim = new THREE.Mesh(new THREE.TorusGeometry(wheelR, 0.016, 12, 48), frame);
    rim.rotation.x = Math.PI / 2;
    rim.position.copy(wc);
    g.add(shadowed(rim));
    for (let k = 0; k < 8; k++) {
      const a = (k / 8) * Math.PI;
      const d = V(Math.cos(a) * (wheelR - 0.01), 0, Math.sin(a) * (wheelR - 0.01));
      g.add(limb(wc.clone().sub(d), wc.clone().add(d), 0.003, spoke));
    }
    // push handle and frame tube
    g.add(limb(V(hip.x + 0.16, s * 0.2, SEAT_Z), V(hip.x + 0.2, s * 0.2, SEAT_Z + 0.55), 0.012, frame));
    g.add(limb(V(hip.x - 0.34, s * 0.2, SEAT_Z), V(hip.x - 0.36, s * 0.2, FLOOR_Z + 0.12), 0.012, frame));
    // small front caster
    const caster = new THREE.Mesh(new THREE.TorusGeometry(0.05, 0.012, 8, 20), frame);
    caster.rotation.x = Math.PI / 2;
    caster.position.set(hip.x - 0.36, s * 0.2, FLOOR_Z + 0.05);
    g.add(shadowed(caster));
  }
  return g;
}

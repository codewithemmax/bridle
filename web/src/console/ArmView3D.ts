/* ArmView3D.ts: the optional "3D view" of the scene (D-63, D-64). A lit, perspective three.js
   scene you can orbit, so the base turning (joint 0), which the illustrated side view hides,
   is visible. Every pose is the gate's own: joints and grip from the state frame, geometry and
   zones from limits.h (generated). Nothing animates on its own; it renders when a frame
   arrives or the camera moves. Not live: the arm turns to a wireframe at its last pose.
   Robot frame: x toward her, y to her left, z up (metres), as in fk.c. */
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import limits from "../generated/limits.json";
import type { Joints } from "./geometry";
import { buildArm, buildPerson, css, mat, type ArmModel } from "./models3d";
import { OBJECTS, objectPos, type ObjectSpec, type TableFrame } from "./objects";

const DEG = Math.PI / 180;
const FLOOR_Z = -0.76;

export class ArmView3D {
  readonly canvas: HTMLCanvasElement;
  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera: THREE.PerspectiveCamera;
  private controls: OrbitControls;
  private arm: ArmModel;
  private objects = new Map<string, THREE.Group>();   // U-18, from objects.json
  private heat: THREE.Mesh;
  private pending = false;

  constructor() {
    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.canvas = this.renderer.domElement;
    this.canvas.className = "scene-3d";
    this.canvas.setAttribute("aria-hidden", "true"); // the scene's text block says what happens
    this.scene.background = css("--wall", "#ECE5DA");

    this.camera = new THREE.PerspectiveCamera(38, 2, 0.05, 20);
    this.camera.up.set(0, 0, 1);
    this.camera.position.set(-0.45, -2.5, 1.15);  // arm and her right of centre, clear of the text block
    this.controls = new OrbitControls(this.camera, this.canvas);
    this.controls.target.set(-0.6, 0, 0.12);
    this.controls.enableDamping = false;          // render on demand only
    this.controls.minDistance = 0.7;
    this.controls.maxDistance = 4;
    this.controls.maxPolarAngle = Math.PI * 0.49; // never under the floor
    this.controls.addEventListener("change", () => this.request());

    this.scene.add(new THREE.HemisphereLight(0xfff8ee, 0x8a8379, 1.1));
    const sun = new THREE.DirectionalLight(0xffffff, 2.2);
    sun.position.set(-0.8, -1.6, 2.6);
    sun.castShadow = true;
    sun.shadow.mapSize.set(1024, 1024);
    sun.shadow.camera.left = -1.6; sun.shadow.camera.right = 1.6;
    sun.shadow.camera.top = 1.6; sun.shadow.camera.bottom = -1.6;
    sun.shadow.radius = 4;
    sun.shadow.bias = -0.0005;
    this.scene.add(sun);

    this.buildRoom();
    this.arm = buildArm();
    this.scene.add(this.arm.root);
    this.scene.add(buildPerson());

    // the table objects (U-18): each group's origin is where the object sits on the table
    for (const o of OBJECTS) {
      const g = this.buildObject(o);
      this.objects.set(o.id, g);
      this.scene.add(g);
    }

    // heat zone: the gate's box in the side plane (x, z), drawn across the table's depth
    this.heat = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1),
      new THREE.MeshBasicMaterial({ color: css("--held", "#623B00"), transparent: true, opacity: 0.18, depthWrite: false }));
    this.heat.visible = false;
    this.scene.add(this.heat);

    new ResizeObserver(() => this.resize()).observe(this.canvas);
  }

  /* Simple shapes in existing scene colours (no new colours, never a hazard look). */
  private buildObject(o: ObjectSpec): THREE.Group {
    const g = new THREE.Group();
    const add = (m: THREE.Mesh, z: number) => { m.position.z = z; m.castShadow = true; g.add(m); };
    const upright = (geo: THREE.BufferGeometry) => { geo.rotateX(Math.PI / 2); return geo; };
    if (o.id === "cup") {
      const m = mat("--scene-cup", "#FAF8F4", 0.5);
      add(new THREE.Mesh(upright(new THREE.CylinderGeometry(0.036, 0.032, 0.09, 28)), m), 0.045);
      const handle = new THREE.Mesh(new THREE.TorusGeometry(0.022, 0.006, 8, 20, Math.PI), m);
      handle.position.x = 0.036;
      handle.rotation.set(Math.PI / 2, 0, -Math.PI / 2);
      add(handle, 0.045);
    } else if (o.id === "plate") {
      add(new THREE.Mesh(upright(new THREE.CylinderGeometry(0.11, 0.09, (o.surface_dz ?? 0.02), 36)),
        mat("--scene-cup", "#FAF8F4", 0.4)), (o.surface_dz ?? 0.02) / 2);
    } else if (o.id === "jug") {
      add(new THREE.Mesh(upright(new THREE.CylinderGeometry(0.05, 0.06, 0.18, 28)),
        mat("--scene-metal", "#E9ECEE", 0.2, 0.1)), 0.09);
    } else if (o.id === "remote") {
      add(new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.05, 0.02), mat("--scene-chair", "#2F3437", 0.6)), 0.01);
    } else if (o.id === "spoon") {
      add(new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.025, 0.008), mat("--scene-metal", "#E9ECEE", 0.25, 0.6)), 0.004);
    } else {
      add(new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.06, 0.06), mat("--scene-metal", "#E9ECEE")), 0.03);
    }
    return g;
  }

  private box(w: number, d: number, h: number, m: THREE.Material, x: number, y: number, z: number): THREE.Mesh {
    const b = new THREE.Mesh(new THREE.BoxGeometry(w, d, h), m);
    b.position.set(x, y, z);
    b.castShadow = true;
    b.receiveShadow = true;
    this.scene.add(b);
    return b;
  }

  private buildRoom(): void {
    const wood = mat("--scene-wood", "#B98B5E", 0.75);
    const woodD = mat("--scene-wood-d", "#9C7148", 0.75);
    const floor = this.box(5, 5, 0.01, mat("--floor", "#DED5C6", 1), 0, 0, FLOOR_Z);
    floor.castShadow = false;
    const wall = this.box(5, 0.02, 2.4, mat("--wall", "#ECE5DA", 1), 0, 1.6, FLOOR_Z + 1.2);
    wall.castShadow = false;
    // table: top surface at z = 0 (the arm's base plane), out to her
    this.box(1.9, 1.1, 0.04, wood, -0.4, 0, -0.02);
    for (const [x, y] of [[-1.3, -0.5], [-1.3, 0.5], [0.5, -0.5], [0.5, 0.5]]) this.box(0.05, 0.05, 0.72, woodD, x, y, -0.4);
    // a plant at the back of the table, as in the illustration (kept clear of the text block)
    const pot = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.055, 0.12, 20), mat("--scene-pot", "#A0674A"));
    pot.rotation.x = Math.PI / 2;
    pot.position.set(0.15, 0.45, 0.06);
    pot.castShadow = true;
    this.scene.add(pot);
    const leafMat = mat("--scene-leaf", "#5E7A57", 0.8);
    for (let k = 0; k < 5; k++) {
      const leaf = new THREE.Mesh(new THREE.ConeGeometry(0.03, 0.28, 8), leafMat);
      leaf.rotation.x = Math.PI / 2;
      leaf.rotation.y = (k - 2) * 0.35;
      leaf.position.set(0.15 + (k - 2) * 0.03, 0.45, 0.25);
      leaf.castShadow = true;
      this.scene.add(leaf);
    }
    // kettle (furniture) inside the zone the gate may report
    const kx = (limits.GEO_KETTLE_X0 + limits.GEO_KETTLE_X1) / 2;
    const kettle = new THREE.Group();
    const kMat = mat("--kettle", "#A9B0B6", 0.3, 0.6);
    const kBody = new THREE.Mesh(new THREE.CylinderGeometry(0.065, 0.08, 0.18, 28), kMat);
    kBody.rotation.x = Math.PI / 2;
    const kLid = new THREE.Mesh(new THREE.SphereGeometry(0.065, 20, 10, 0, Math.PI * 2, 0, Math.PI / 2), kMat);
    kLid.rotation.x = Math.PI / 2;
    kLid.position.z = 0.09;
    const spout = new THREE.Mesh(new THREE.CylinderGeometry(0.01, 0.016, 0.09, 10), kMat);
    spout.position.set(-0.08, 0, 0.03);
    spout.rotation.y = -0.9;
    for (const m of [kBody, kLid, spout]) { m.castShadow = true; kettle.add(m); }
    kettle.position.set(kx, -0.2, 0.09);
    this.scene.add(kettle);
    // the space around her head the gate keeps out of (R-ZONE-01), from limits.h
    const zone = new THREE.Mesh(new THREE.SphereGeometry(limits.GEO_HEAD_R, 24, 16),
      new THREE.MeshBasicMaterial({ color: css("--ink-2", "#4A4540"), wireframe: true, transparent: true, opacity: 0.1 }));
    zone.position.set(limits.GEO_HEAD_X, 0, limits.GEO_HEAD_Z);
    this.scene.add(zone);
  }

  private pose(j: Joints): void {
    this.arm.yaw.rotation.z = j[0] * DEG;
    // positive pitch lifts the link: turn +x toward +z, a negative turn about y
    for (let i = 0; i < 3; i++) this.arm.pitch[i].rotation.y = -j[i + 1] * DEG;
  }

  /* One update from the state frame and the host's table message. zone is the gate's heat
     box, or null. What is held is the host's flag (U-18): never guessed from the grip. */
  update(j: Joints | null, table: TableFrame, dead: boolean, zone: number[] | null): void {
    if (j) this.pose(j);
    this.arm.root.updateWorldMatrix(true, true);
    const held = !!j && table.held !== null;
    // fingers: open, or closed on the held object
    for (const [k, f] of this.arm.fingers.entries()) f.position.y = (k === 0 ? -1 : 1) * (held ? 0.042 : 0.055);
    for (const o of OBJECTS) {
      const g = this.objects.get(o.id);
      if (!g) continue;
      const p = objectPos(o, table, j);         // at the gripper if held, else its spot
      g.position.set(p.x, p.y, p.z);
      g.visible = !dead;
    }
    for (const m of this.arm.materials) {
      m.wireframe = dead;
      m.transparent = dead;
      m.opacity = dead ? 0.45 : 1;
    }
    if (zone && zone.length === 4 && !dead) {
      this.heat.visible = true;
      this.heat.scale.set(zone[2] - zone[0], 1.0, zone[3] - zone[1]);
      this.heat.position.set((zone[0] + zone[2]) / 2, 0, (zone[1] + zone[3]) / 2);
    } else {
      this.heat.visible = false;
    }
    this.request();
  }

  recolour(): void {
    this.scene.background = css("--wall", "#ECE5DA");
    this.request();
  }

  private resize(): void {
    const w = this.canvas.clientWidth;
    const h = this.canvas.clientHeight;
    if (w === 0 || h === 0) return;
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.request();
  }

  private request(): void {
    if (this.pending) return;
    this.pending = true;
    requestAnimationFrame(() => {
      this.pending = false;
      this.renderer.render(this.scene, this.camera);
    });
  }
}

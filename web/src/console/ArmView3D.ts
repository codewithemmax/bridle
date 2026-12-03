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

const DEG = Math.PI / 180;
const CUP_SPOT: Joints = [-45, 20, -80, -20]; // where the cup sits when not held (D-39)
const FLOOR_Z = -0.76;

export class ArmView3D {
  readonly canvas: HTMLCanvasElement;
  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera: THREE.PerspectiveCamera;
  private controls: OrbitControls;
  private arm: ArmModel;
  private cup: THREE.Group;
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

    // the cup: a mug with a handle
    this.cup = new THREE.Group();
    const cupMat = mat("--scene-cup", "#FAF8F4", 0.5);
    const body = new THREE.Mesh(new THREE.CylinderGeometry(0.036, 0.032, 0.09, 28), cupMat);
    body.rotation.x = Math.PI / 2;
    const handle = new THREE.Mesh(new THREE.TorusGeometry(0.022, 0.006, 8, 20, Math.PI), cupMat);
    handle.position.x = 0.036;
    handle.rotation.set(Math.PI / 2, 0, -Math.PI / 2);
    for (const m of [body, handle]) { m.castShadow = true; this.cup.add(m); }
    this.scene.add(this.cup);

    // heat zone: the gate's box in the side plane (x, z), drawn across the table's depth
    this.heat = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1),
      new THREE.MeshBasicMaterial({ color: css("--held", "#623B00"), transparent: true, opacity: 0.18, depthWrite: false }));
    this.heat.visible = false;
    this.scene.add(this.heat);

    new ResizeObserver(() => this.resize()).observe(this.canvas);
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

  private tipWorld(j: Joints): THREE.Vector3 {
    this.pose(j);
    this.arm.root.updateWorldMatrix(true, true);
    return new THREE.Vector3().setFromMatrixPosition(this.arm.tip.matrixWorld);
  }

  /* One update from the state frame. zone is the gate's heat box, or null. */
  update(j: Joints | null, grip: number, dead: boolean, zone: number[] | null): void {
    const held = !!j && grip > 0.5;
    if (!held) {
      const spot = this.tipWorld(CUP_SPOT);       // the cup waits at its spot on the table
      this.cup.position.set(spot.x, spot.y, 0.045);
    }
    if (j) this.pose(j);
    this.arm.root.updateWorldMatrix(true, true);
    // fingers: open, or closed on the cup while gripping
    for (const [k, f] of this.arm.fingers.entries()) f.position.y = (k === 0 ? -1 : 1) * (held ? 0.042 : 0.055);
    if (held) {
      this.cup.position.copy(new THREE.Vector3(0.05, 0, 0).applyMatrix4(this.arm.tip.matrixWorld));
    }
    for (const m of this.arm.materials) {
      m.wireframe = dead;
      m.transparent = dead;
      m.opacity = dead ? 0.45 : 1;
    }
    this.cup.visible = !dead;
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

/* ArmView3D.ts: the optional "3D view" of the scene (D-63). A lit, perspective three.js
   scene you can orbit, so the base turning (joint 0), which the illustrated side view hides,
   is visible. Every pose is the gate's own: joints from the state frame, geometry and zones
   from limits.h (generated). Nothing animates on its own; it renders when a frame arrives or
   the camera moves. Not live: the arm turns to a wireframe at its last known pose.
   Robot frame: x toward her, y to her left, z up (metres), as in fk.c. */
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import limits from "../generated/limits.json";
import type { Joints } from "./geometry";

const DEG = Math.PI / 180;
const CUP_SPOT: Joints = [-45, 20, -80, -20]; // where the cup sits when not held (D-39)

function css(name: string, fallback: string): THREE.Color {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return new THREE.Color(v || fallback);
}

export class ArmView3D {
  readonly canvas: HTMLCanvasElement;
  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera: THREE.PerspectiveCamera;
  private controls: OrbitControls;
  private yaw = new THREE.Group();
  private joints: THREE.Group[] = [];
  private armMats: THREE.MeshStandardMaterial[] = [];
  private cup: THREE.Mesh;
  private grip: THREE.Object3D;
  private heat: THREE.Mesh;
  private pending = false;

  constructor() {
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
    this.canvas = this.renderer.domElement;
    this.canvas.className = "scene-3d";
    this.scene.background = css("--wall", "#ECE5DA");

    this.camera = new THREE.PerspectiveCamera(40, 2, 0.05, 20);
    this.camera.up.set(0, 0, 1);                 // z up, as in the robot frame
    this.camera.position.set(0.05, -2.3, 1.25);   // arm right of centre, clear of the text block
    this.controls = new OrbitControls(this.camera, this.canvas);
    this.controls.target.set(-0.35, 0, 0.42);
    this.controls.enableDamping = false;          // render on demand only
    this.controls.minDistance = 0.6;
    this.controls.maxDistance = 4;
    this.controls.maxPolarAngle = Math.PI * 0.49; // never under the floor
    this.controls.addEventListener("change", () => this.request());

    this.scene.add(new THREE.HemisphereLight(0xffffff, 0x8a8379, 1.6));
    const sun = new THREE.DirectionalLight(0xffffff, 1.4);
    sun.position.set(-1, -2, 3);
    this.scene.add(sun);

    this.buildRoom();
    this.buildArm();

    const cupMat = new THREE.MeshStandardMaterial({ color: css("--scene-cup", "#FFFFFF"), roughness: 0.6 });
    this.cup = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.03, 0.09, 24), cupMat);
    this.cup.rotation.x = Math.PI / 2;            // cylinder axis to z
    this.scene.add(this.cup);

    // heat zone: the gate's box in the side plane (x, z), drawn across the table's depth
    const zoneMat = new THREE.MeshBasicMaterial({ color: css("--held", "#623B00"), transparent: true, opacity: 0.18 });
    this.heat = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), zoneMat);
    this.heat.visible = false;
    this.scene.add(this.heat);

    this.grip = this.joints[this.joints.length - 1];
    new ResizeObserver(() => this.resize()).observe(this.canvas);
  }

  private mat(color: string, fallback: string, rough = 0.7): THREE.MeshStandardMaterial {
    return new THREE.MeshStandardMaterial({ color: css(color, fallback), roughness: rough });
  }

  private box(w: number, d: number, h: number, m: THREE.Material, x: number, y: number, z: number): THREE.Mesh {
    const b = new THREE.Mesh(new THREE.BoxGeometry(w, d, h), m);
    b.position.set(x, y, z);
    this.scene.add(b);
    return b;
  }

  private buildRoom(): void {
    const wood = this.mat("--scene-wood", "#B98B5E");
    const floor = this.mat("--floor", "#DED5C6", 1);
    this.box(4, 4, 0.01, floor, 0, 0, -0.76);
    // table: top surface at z = 0 (the arm's base plane), under the arm and up to her
    this.box(1.9, 1.1, 0.04, wood, -0.4, 0, -0.02);
    for (const [x, y] of [[-1.3, -0.5], [-1.3, 0.5], [0.5, -0.5], [0.5, 0.5]]) this.box(0.05, 0.05, 0.74, wood, x, y, -0.39);
    // kettle (furniture) inside the zone the gate may report
    const kx = (limits.GEO_KETTLE_X0 + limits.GEO_KETTLE_X1) / 2;
    const kettle = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.08, 0.2, 24), this.mat("--kettle", "#A9B0B6", 0.4));
    kettle.rotation.x = Math.PI / 2;
    kettle.position.set(kx, -0.2, 0.1);
    this.scene.add(kettle);
    // her, as simple shapes around the gate's head point and body point
    const skin = this.mat("--scene-skin", "#6B3F2A");
    const shirt = this.mat("--scene-top", "#3F6E73");
    const head = new THREE.Mesh(new THREE.SphereGeometry(0.1, 24, 16), skin);
    head.position.set(limits.GEO_HEAD_X, 0, limits.GEO_HEAD_Z);
    this.scene.add(head);
    this.box(0.18, 0.34, 0.42, shirt, limits.GEO_HEAD_X + 0.02, 0, 0.11);
    this.box(0.4, 0.4, 0.08, this.mat("--scene-chair", "#2F3437"), 0.78, 0, -0.14); // chair seat
    // the space around her head the gate keeps out of (R-ZONE-01), from limits.h
    const zone = new THREE.Mesh(new THREE.SphereGeometry(limits.GEO_HEAD_R, 24, 16),
      new THREE.MeshBasicMaterial({ color: css("--ink-2", "#4A4540"), wireframe: true, transparent: true, opacity: 0.12 }));
    zone.position.copy(head.position);
    this.scene.add(zone);
  }

  private buildArm(): void {
    const metal = this.mat("--scene-metal", "#E9ECEE", 0.35);
    const dark = this.mat("--scene-metal-d", "#3A3F44", 0.5);
    this.armMats.push(metal, dark);
    const base = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.09, limits.GEO_SHOULDER_Z, 24), metal);
    base.rotation.x = Math.PI / 2;
    base.position.z = limits.GEO_SHOULDER_Z / 2;
    this.scene.add(base);
    this.yaw.position.z = limits.GEO_SHOULDER_Z;
    this.scene.add(this.yaw);
    // each joint is a group that pitches about its local y; the link runs along its local x
    let parent: THREE.Object3D = this.yaw;
    const lens = [limits.GEO_L1, limits.GEO_L2, limits.GEO_L3];
    const radii = [0.032, 0.026, 0.02];
    lens.forEach((len, i) => {
      const j = new THREE.Group();
      parent.add(j);
      const hub = new THREE.Mesh(new THREE.SphereGeometry(radii[i] * 1.5, 20, 14), dark);
      j.add(hub);
      const link = new THREE.Mesh(new THREE.CylinderGeometry(radii[i], radii[i], len, 20), metal);
      link.rotation.z = -Math.PI / 2;            // cylinder axis to x
      link.position.x = len / 2;
      j.add(link);
      const end = new THREE.Group();
      end.position.x = len;
      j.add(end);
      this.joints.push(j);
      parent = end;
    });
    // gripper fingers at the tip
    const tip = parent;
    for (const s of [-1, 1]) {
      const f = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.012, 0.02), dark);
      f.position.set(0.02, s * 0.03, 0);
      tip.add(f);
    }
    this.joints.push(tip as THREE.Group);
  }

  private pose(j: Joints): void {
    this.yaw.rotation.z = j[0] * DEG;
    // positive pitch lifts the link: rotate +x toward +z, which is a negative turn about y
    for (let i = 0; i < 3; i++) this.joints[i].rotation.y = -j[i + 1] * DEG;
  }

  /* One update from the state frame. zone is the gate's heat box, or null. */
  update(j: Joints | null, grip: number, dead: boolean, zone: number[] | null): void {
    if (j) this.pose(j);
    for (const m of this.armMats) {
      m.wireframe = dead;
      m.transparent = dead;
      m.opacity = dead ? 0.5 : 1;
    }
    // the cup: in the gripper when it grips, otherwise at its spot on the table
    const held = !!j && grip > 0.5;
    if (held) {
      this.grip.updateWorldMatrix(true, false);
      const p = new THREE.Vector3(0.03, 0, -0.03).applyMatrix4(this.grip.matrixWorld);
      this.cup.position.copy(p);
    } else {
      const keep = j ? [...j] as Joints : CUP_SPOT;
      this.pose(CUP_SPOT);
      this.yaw.updateWorldMatrix(false, true);
      const p = new THREE.Vector3().setFromMatrixPosition(this.grip.matrixWorld);
      this.cup.position.set(p.x, p.y, 0.045);
      this.pose(keep);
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

/* Scene.ts: the hero (context/3 section 7). Three layers: the static room drawing, the arm
   in three.js drawn only from state frames, and the text block. The browser never decides:
   every pose comes from the gate's state frame and every sentence from a gate decision. */
import { hazardSvg } from "./hazard";
import { ArmView3D } from "./ArmView3D";
import * as THREE from "three";
import roomSvg from "../assets/room.svg?raw";
import { copyFor, RULES } from "../copy/gateSentences";
import { describe, EVENT_WORDS, shortSeq } from "../copy/describe";
import { icon } from "../shell/icons";
import type { Decision, TelemetryStore } from "../store";
import { chain, toPx, type Joints } from "./geometry";
import { describeObjects, labelSvg, layout, objectsSvg, targetLabel } from "./objects";
import { growRein, reinSvg, startRein, type ReinState } from "../motif/rein";
import { settings } from "../settings/settings";

const W = 1280;
const H = 640;
const LINK_PX = [26, 22, 18, 14];               // drawn thickness: column, upper arm, forearm, wrist
const JOINT_PX = [17, 14, 11];

function cssColor(name: string): THREE.Color {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim() || "#000000";
  return new THREE.Color(v);
}

class ArmView {
  readonly canvas: HTMLCanvasElement;
  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera = new THREE.OrthographicCamera(0, W, 0, H, -2000, 2000);   // pixel space, y down
  private links: Array<{ fill: THREE.Mesh; edge: THREE.LineSegments }> = [];
  private joints: Array<{ fill: THREE.Mesh; edge: THREE.LineSegments }> = [];
  private plate: { fill: THREE.Mesh; edge: THREE.LineSegments };
  private fillMat: THREE.MeshBasicMaterial;
  private jointMat: THREE.MeshBasicMaterial;
  private lineMat: THREE.LineBasicMaterial;
  private dashMat: THREE.LineDashedMaterial;
  private lastKey = "";

  constructor() {
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
    this.renderer.setSize(W, H, false);
    this.canvas = this.renderer.domElement;
    this.canvas.className = "scene-arm";
    this.camera.position.set(0, 0, 1000);
    // The y-down pixel camera mirrors the view, so flat parts would be back-face culled.
    this.fillMat = new THREE.MeshBasicMaterial({ side: THREE.DoubleSide });
    this.jointMat = new THREE.MeshBasicMaterial({ side: THREE.DoubleSide });
    this.lineMat = new THREE.LineBasicMaterial();
    this.dashMat = new THREE.LineDashedMaterial({ dashSize: 7, gapSize: 6 });
    this.recolour();
    const box = new THREE.BoxGeometry(1, 1, 1);
    const boxEdges = new THREE.EdgesGeometry(box);
    const make = (geo: THREE.BufferGeometry, edges: THREE.BufferGeometry, mat: THREE.Material) => {
      const fill = new THREE.Mesh(geo, mat);
      const edge = new THREE.LineSegments(edges, this.lineMat);
      this.scene.add(fill, edge);
      return { fill, edge };
    };
    this.plate = make(box, boxEdges, this.fillMat);
    for (let i = 0; i < 4; i++) this.links.push(make(box, boxEdges, this.fillMat));
    const disc = new THREE.CircleGeometry(1, 32);
    const ring = new THREE.EdgesGeometry(disc);
    for (let i = 0; i < 3; i++) this.joints.push(make(disc, ring, this.jointMat));
  }

  recolour(): void {
    this.fillMat.color = cssColor("--scene-metal");
    this.jointMat.color = cssColor("--scene-metal-d");
    this.lineMat.color = cssColor("--scene-metal-d");
    this.dashMat.color = cssColor("--neutral");
    this.lastKey = "";
  }

  /* Draw the arm at these joints. dead = Not live: dashed outline, no fill (context/3 s7). */
  draw(j: Joints, dead: boolean): void {
    const key = `${j.map((v) => v.toFixed(2)).join(",")}|${dead}`;
    if (key === this.lastKey) return;                    // render on demand only
    this.lastKey = key;
    const pts = chain(j).map((p) => ({ ...toPx(p), d: -p.y * 100 }));
    const place = (part: { fill: THREE.Object3D; edge: THREE.LineSegments }, a: { x: number; y: number; d: number },
                   b: { x: number; y: number; d: number }, thick: number) => {
      const len = Math.hypot(b.x - a.x, b.y - a.y);
      for (const o of [part.fill, part.edge]) {
        o.position.set((a.x + b.x) / 2, (a.y + b.y) / 2, (a.d + b.d) / 2);
        o.rotation.set(0, 0, Math.atan2(b.y - a.y, b.x - a.x));
        o.scale.set(Math.max(len, 0.01), thick, thick);
      }
    };
    const base = pts[0];
    place(this.plate, { x: base.x - 40, y: base.y - 4, d: 0 }, { x: base.x + 40, y: base.y - 4, d: 0 }, 8);
    for (let i = 0; i < 4; i++) place(this.links[i], pts[i], pts[i + 1], LINK_PX[i]);
    for (let i = 0; i < 3; i++) {
      const p = pts[i + 1];
      for (const o of [this.joints[i].fill, this.joints[i].edge]) {
        o.position.set(p.x, p.y, p.d + 50);
        o.scale.set(JOINT_PX[i], JOINT_PX[i], 1);
      }
    }
    const all = [this.plate, ...this.links, ...this.joints];
    for (const part of all) {
      part.fill.visible = !dead;
      part.edge.material = dead ? this.dashMat : this.lineMat;
      if (dead) part.edge.computeLineDistances();
    }
    this.renderer.render(this.scene, this.camera);
  }
}

/* One record of the audit log, for the replay mode (U-21, D-74). */
export interface ReplayFrame { j: Joints; decision: Decision | null; position: string; }

export class Scene {
  readonly el: HTMLElement;
  private store: TelemetryStore;
  private arm: ArmView;
  private objectsLayer: SVGSVGElement;
  private labelLayer: SVGGElement;
  private live: HTMLElement;
  private said: HTMLElement;
  private request: HTMLElement;
  private chip: HTMLElement;
  private sentence: HTMLElement;
  private detail: HTMLElement;
  private viewSwitch!: HTMLElement;
  private arm3d: ArmView3D | null = null;
  private show3d = false;
  private pic: HTMLElement;
  private action: HTMLButtonElement;
  private reason: HTMLElement;
  private alert: HTMLElement;
  private lastState = "";
  private focusStop: () => void;
  readonly overlay: SVGSVGElement;
  private reinLayer: SVGGElement;
  private hazardLayer!: SVGGElement;
  private rein: ReinState | null = null;
  private reinFor = "";
  private drawnJ: number[] | null = null;   // Reduce motion: the pose last drawn, and when
  private drawnAt = 0;
  private replayMode = false;

  /* replay: true makes this a replay scene (U-21). It is given its own private store and is
     drawn only through showReplay(): it never reads the live feed and never moves the arm. */
  constructor(store: TelemetryStore, opts: { resume: () => void; focusStop: () => void; replay?: boolean }) {
    this.replayMode = opts.replay === true;
    this.store = store;
    this.focusStop = opts.focusStop;
    this.el = document.createElement("section");
    this.el.className = "scene";
    // Only the drawing is an image; the text block and its buttons stay readable (context/3 s8).
    this.pic = document.createElement("div");
    this.pic.className = "scene-pic";
    this.pic.setAttribute("role", "img");
    const stage = document.createElement("div");
    stage.className = "scene-stage";

    const room = document.createElement("div");
    room.className = "scene-room";
    room.innerHTML = roomSvg;

    this.arm = new ArmView();

    const ns = "http://www.w3.org/2000/svg";
    this.overlay = document.createElementNS(ns, "svg");
    this.overlay.setAttribute("viewBox", `0 0 ${W} ${H}`);
    this.overlay.setAttribute("class", "scene-overlay");
    this.overlay.setAttribute("aria-hidden", "true");
    // U-18: the table objects, between the room and the arm (hazard-free: never a hazard look)
    this.objectsLayer = document.createElementNS(ns, "svg");
    this.objectsLayer.setAttribute("viewBox", `0 0 ${W} ${H}`);
    this.objectsLayer.setAttribute("class", "scene-objects");
    this.objectsLayer.setAttribute("aria-hidden", "true");
    this.labelLayer = document.createElementNS(ns, "g");
    this.labelLayer.setAttribute("class", "object-labels");
    this.reinLayer = document.createElementNS(ns, "g");
    this.reinLayer.setAttribute("class", "rein");
    this.hazardLayer = document.createElementNS(ns, "g");
    this.hazardLayer.setAttribute("class", "hazards");
    this.overlay.append(this.hazardLayer, this.reinLayer, this.labelLayer);

    const text = document.createElement("div");
    text.className = "scene-text";
    this.live = document.createElement("div");
    this.live.className = "scene-live";
    this.said = document.createElement("div");
    this.said.className = "scene-said";
    this.request = document.createElement("div");
    this.request.className = "scene-request";
    const line = document.createElement("div");
    line.className = "scene-state";
    this.chip = document.createElement("span");
    this.chip.className = "chip";
    this.sentence = document.createElement("span");
    this.sentence.className = "scene-sentence";
    line.append(this.chip, this.sentence);
    this.detail = document.createElement("div");
    this.detail.className = "scene-detail";
    // the state's one action: Resume when held; Reconnect when in fault, disabled with its
    // reason because only an operator restarting armgate on QNX clears a fault (D-30, D-53)
    const act = document.createElement("div");
    act.className = "scene-action";
    this.action = document.createElement("button");
    this.action.type = "button";
    this.action.className = "btn";
    this.action.addEventListener("click", () => {
      if (this.action.getAttribute("aria-disabled") !== "true") opts.resume();
    });
    this.reason = document.createElement("span");
    this.reason.id = "scene-action-reason";
    this.reason.className = "scene-action-reason";
    act.append(this.action, this.reason);
    act.hidden = true;
    this.alert = document.createElement("div");
    this.alert.className = "visually-hidden";
    this.alert.setAttribute("role", "alert");
    text.append(this.live, this.said, this.request, line, this.detail, act, this.alert);

    stage.append(room, this.objectsLayer, this.arm.canvas, this.overlay);
    this.pic.append(stage);
    // view switch (D-63): the illustrated side view (default, as on the boards) or 3D
    this.viewSwitch = document.createElement("div");
    this.viewSwitch.className = "segmented view-switch";
    this.viewSwitch.setAttribute("role", "group");
    this.viewSwitch.setAttribute("aria-label", "Scene view");
    this.viewSwitch.innerHTML = `<button type="button" data-view="2d" aria-pressed="true">Illustrated</button>` +
      `<button type="button" data-view="3d" aria-pressed="false">3D view</button>`;
    this.viewSwitch.addEventListener("click", (e) => {
      const b = (e.target as HTMLElement).closest<HTMLButtonElement>("button[data-view]");
      if (b) this.setView(b.dataset.view === "3d");
    });
    this.el.append(text, this.pic, this.viewSwitch);
    if (new URLSearchParams(location.search).get("view") === "3d") queueMicrotask(() => this.setView(true));
    // Zoom (context/3 s8): the drawing scales to its column; text never shrinks. Below full
    // size the text block moves above the drawing instead of over it.
    new ResizeObserver(() => {
      const k = Math.min(1, this.el.clientWidth / W);
      stage.style.setProperty("--k", k.toFixed(4));
      this.el.classList.toggle("compact", k < 0.999);
    }).observe(this.el);
  }

  recolour(): void { this.arm.recolour(); this.arm3d?.recolour(); }

  private setView(three: boolean): void {
    if (three && !this.arm3d) {
      this.arm3d = new ArmView3D();                 // created on first use only (memory, GPU)
      this.pic.append(this.arm3d.canvas);
    }
    this.show3d = three;
    this.el.classList.toggle("view-3d", three);
    for (const b of this.viewSwitch.querySelectorAll<HTMLButtonElement>("button[data-view]")) {
      b.setAttribute("aria-pressed", String((b.dataset.view === "3d") === three));
    }
    this.render();
  }

  /* Replay mode: draw one logged record. The log holds the joints the gate held and the move it
     was asked for, not the arm's path, so only the asked strand is drawn: never a "done" strand
     (context/3 rule 3). The sentence is the gate's own for that rule. */
  showReplay(f: ReplayFrame): void {
    if (!this.replayMode) return;
    this.arm.draw(f.j, false);
    if (f.j && this.show3d && this.arm3d) this.arm3d.update(f.j, this.store.table, false, null);
    this.objectsLayer.innerHTML = "";
    this.labelLayer.innerHTML = "";
    this.hazardLayer.innerHTML = "";
    const rein = f.decision ? startRein(f.decision, f.j) : null;
    this.reinLayer.innerHTML = rein ? reinSvg(rein, "Asked") : "";
    this.live.innerHTML = `<span class="live-mark off" aria-hidden="true"></span><strong>Replay, not live</strong> ${f.position}`;
    this.said.textContent = "";
    this.request.textContent = "";
    const esc = (t: string) => t.replace(/[&<>]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[ch] as string));
    const d = f.decision;
    let chip = "Ready", tone: string = "neutral", sentence = "Pick a record.", icn: "check" | "cross" | "pause" | "clock" = "clock";
    let detail = "";
    if (d) {
      const w = describe(d);
      if (d.verdict === "REJ") {
        const c = copyFor(RULES[d.rule ?? ""]?.chip === "Held" ? "held" : "refused", d.rule);
        chip = c.chip; tone = c.tone; sentence = c.sentence; icn = c.icon === "pause" ? "pause" : "cross";
        const msg = d.reply.match(/msg="([^"]*)"/)?.[1] ?? "";
        detail = `<span class="mono">${esc(d.rule ?? "")}</span>${msg ? " · " + esc(msg) : ""}`;
      } else {
        chip = "Allowed"; tone = "allowed"; sentence = w.text; icn = "check";
        detail = `Allowed by the gate${d.seq !== null ? ` · move ${shortSeq(d.seq)}` : ""} · the log records the command, not the arm's path`;
      }
    }
    this.chip.className = `chip tone-${tone}`;
    this.chip.innerHTML = `${icon(icn, 18)}<span>${chip}</span>`;
    this.sentence.textContent = sentence;
    this.detail.innerHTML = detail;
    (this.action.parentElement as HTMLElement).hidden = true;
    this.pic.setAttribute("aria-label", `Replay of a logged record, not live. ${chip}: ${sentence}`);
  }

  render(): void {
    if (this.replayMode) return;                     // a replay scene is drawn by showReplay() only
    const s = this.store;
    const d = s.derive();
    const c = copyFor(d.state, d.rule);
    const f = s.frame;
    const dead = d.state === "not_live" || d.state === "connecting";

    // the arm from the state frame; the objects from the host's table message (U-18): a
    // held object follows the gripper, and only the current target gets its name
    const table = s.table;
    // Reduce motion (D-73): while a move runs, the arm is redrawn once a second, so it jumps
    // instead of gliding; outside a move every frame is drawn. Both views use this pose.
    const reduce = settings.effective().reduce;
    const now = performance.now();
    if (f && (!reduce || d.state !== "moving" || !this.drawnJ || now - this.drawnAt >= 1000)) {
      this.drawnJ = f.j;
      this.drawnAt = now;
    }
    const j = (this.drawnJ ?? f?.j) as Joints;
    if (f && this.show3d && this.arm3d) {
      this.arm3d.update(j, table, dead, f.zone ?? null);
    }
    if (f) {
      this.arm.draw(j, dead);
      const placed = layout(table, j);
      this.objectsLayer.innerHTML = objectsSvg(placed, dead);
      this.labelLayer.innerHTML = labelSvg(targetLabel(placed, table), dead);
    } else {
      this.objectsLayer.innerHTML = "";
      this.labelLayer.innerHTML = "";
    }

    // the rein: only measured data, never while not live (context/3 rule 3)
    const newest = s.decisions.find((x) => x.source !== "operator" && x.asked);
    const key = newest ? `${newest.seq}|${newest.sent}` : "";
    if (!f) {
      // Catch-up decisions arrive before the first state frame: they are history whose
      // start pose this page never saw, so they only set the baseline (no data, no rein).
      this.reinFor = key;
    } else if (newest && key !== this.reinFor) {
      this.reinFor = key;
      this.rein = startRein(newest, f.j);   // the move starts where the arm was when the gate answered
    } else if (this.rein) {
      growRein(this.rein, f);
    }
    // Reduce motion: the done strand is not grown on screen; it appears whole, from the same
    // measured frames, once the move is no longer running (rule 3 still holds).
    const shown = this.rein && reduce && d.state === "moving" ? { ...this.rein, done: this.rein.done.slice(0, 1) } : this.rein;
    this.reinLayer.innerHTML = shown && !dead ? reinSvg(shown) : "";
    this.hazardLayer.innerHTML = hazardSvg(f, dead, d.rule);

    // Live from QNX
    const age = s.frameAgeMs();
    if (!dead && f) {
      this.live.innerHTML = `<span class="live-mark" aria-hidden="true"></span><strong>Live from QNX</strong> ` +
        `tick ${f.tick.toLocaleString("en-GB").replace(/,/g, " ")} · ${Math.round(age ?? 0)} ms old`;
    } else {
      this.live.innerHTML = `<span class="live-mark off" aria-hidden="true"></span><strong>Not live</strong> ` +
        (f ? `last frame ${((age ?? 0) / 1000).toFixed(1)} s ago` : "no state frame yet");
    }

    // what she asked
    const you = [...s.chats].reverse().find((m) => m.who === "you");
    this.said.textContent = you ? `You said · ${new Date(you.at).toLocaleTimeString("en-GB")}` : "";
    this.request.textContent = you ? `“${you.text}”` : "";

    // the gate's sentence
    this.chip.className = `chip tone-${c.tone}`;
    this.chip.innerHTML = `${icon(c.icon, 18)}<span>${c.chip}</span>`;
    this.sentence.textContent = c.sentence;
    this.detail.innerHTML = this.detailLine(d.state, d.rule);
    this.renderAction(d.state, c.chip, c.sentence);

    this.pic.setAttribute("aria-label",
      "A woman in a wheelchair at her kitchen table. The simulated robot arm is mounted on the table. " +
      `${describeObjects(table)} ${c.chip}: ${c.sentence}`);
  }

  private renderAction(state: string, chip: string, sentence: string): void {
    const box = this.action.parentElement as HTMLElement;
    box.hidden = state !== "held" && state !== "fault";
    if (state === "held") {
      this.action.textContent = "Resume";
      this.action.removeAttribute("aria-disabled");
      this.action.removeAttribute("aria-describedby");
      this.reason.textContent = "";
    } else if (state === "fault") {
      this.action.textContent = "Reconnect";
      this.action.setAttribute("aria-disabled", "true");
      this.action.setAttribute("aria-describedby", this.reason.id);
      this.reason.textContent = "An operator restarts armgate on QNX.";
    }
    // Held, Fault and Not live announce themselves and move focus to their one action
    if (state !== this.lastState && (state === "held" || state === "fault" || state === "not_live")) {
      this.alert.textContent = `${chip}. ${sentence}`;
      if (state === "not_live") this.focusStop(); else this.action.focus();
    } else if (state !== this.lastState) {
      this.alert.textContent = "";
    }
    this.lastState = state;
  }

  private detailLine(state: string, rule: string | null): string {
    const newest = this.store.decisions.find((x) => x.source !== "operator");
    const f = this.store.frame;
    const esc = (t: string) => t.replace(/[&<>]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[ch] as string));
    if ((state === "refused" || state === "held" || state === "fault") && rule) {
      const msg = state === "refused" && newest?.reply ? (newest.reply.match(/msg="([^"]*)"/)?.[1] ?? "")
        : (RULES[rule]?.detail ?? EVENT_WORDS[rule]?.toLowerCase() ?? "");
      return `<span class="mono">${esc(rule)}</span>${msg ? " · " + esc(msg) : ""}`;
    }
    if (state === "planning") return "";           // the last move's line would read as this request's
    if (state === "moving" && newest?.asked && f) {
      const left = (newest.asked.t * (1 - f.frac)) / 1000;
      return `Allowed by the gate · move ${shortSeq(newest.seq ?? 0)} · ${left.toFixed(1)} s left`;
    }
    if (newest && newest.verdict === "OK" && newest.seq !== null) return `Allowed by the gate · move ${shortSeq(newest.seq)}`;
    return "";
  }
}

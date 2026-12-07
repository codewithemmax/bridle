/* Audit.ts: "Every command and every decision" and the replay (board 08, U-21, D-74).
   It reads a COPY of the gate's log through /api/audit; nothing here writes to the VM or the
   log. The hash chain detects edits. It does not stop someone who can rewrite the whole file. */
import poses from "../generated/poses.json";
import { Scene } from "../console/Scene";
import type { Joints } from "../console/geometry";
import { reinGlyph } from "../motif/rein";
import { settings } from "../settings/settings";
import { TelemetryStore } from "../store";
import { icon } from "../shell/icons";
import { api } from "./api";
import {
  CAVEAT, describeRow, EXAMPLE, gapMs, hiddenNote, markOf, nextMark, rowDecision, timeLabel, timelineMarks,
  verifiedCard, type AuditRow, type AuditView, type ReplayResult,
} from "./auditModel";
import { shortSeq } from "../copy/describe";

const REST = ((poses as Record<string, number[]>).rest ?? [0, 0, 0, 0]) as Joints;
const esc = (t: string) => t.replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch] as string));
const hhmm = (d: Date) => d.toLocaleTimeString("en-GB");

export class Audit {
  readonly el: HTMLElement;
  private view: AuditView = EXAMPLE;
  private rows: AuditRow[] = [];            // oldest first
  private older = 0;
  private sel = 0;
  private checkedAt = "";
  private replayNote = "";
  private busy = "";
  private error = "";
  private timer: ReturnType<typeof setTimeout> | null = null;
  private raf = 0;
  private playing = false;
  private pose: Joints = REST;
  private scene: Scene;
  private listEl: HTMLElement;
  private sceneHost: HTMLElement;
  private timeline: HTMLElement;
  private controls: HTMLElement;
  private alt: HTMLElement;
  private title: HTMLElement;

  constructor() {
    this.el = document.createElement("div");
    this.el.className = "screen audit";
    // Replay scene: its own private store, never the live feed (D-74).
    this.scene = new Scene(new TelemetryStore(), { resume: () => {}, focusStop: () => {}, replay: true });
    this.listEl = document.createElement("section");
    this.listEl.className = "au-list";
    const right = document.createElement("section");
    right.className = "au-replay";
    right.setAttribute("aria-label", "Replay of one record");
    this.title = document.createElement("div");
    this.title.className = "au-replay-head";
    this.sceneHost = document.createElement("div");
    this.sceneHost.className = "au-scene";
    this.sceneHost.append(this.scene.el);
    this.timeline = document.createElement("div");
    this.controls = document.createElement("div");
    this.controls.className = "au-controls";
    this.alt = document.createElement("p");
    this.alt.className = "visually-hidden";
    this.alt.setAttribute("aria-live", "polite");
    right.append(this.title, this.sceneHost, this.timeline, this.controls, this.alt);
    this.el.append(this.listEl, right);
    this.el.addEventListener("click", (e) => this.onClick(e));
    this.el.addEventListener("keydown", (e) => this.onKey(e));
  }

  async show(): Promise<void> {
    this.renderAll();
    await this.load();
    void this.runReplay();
  }

  hide(): void { this.stop(); }

  private async load(): Promise<void> {
    this.error = "";
    try {
      const v = await api.audit();
      this.setView(v.available ? v : EXAMPLE);
    } catch {
      this.setView(EXAMPLE);
      this.error = "The host app did not answer. Showing the example run.";
    }
    this.checkedAt = hhmm(new Date());
    this.renderAll();
  }

  private setView(v: AuditView): void {
    this.view = v;
    this.rows = [...(v.rows ?? [])];
    this.older = v.older ?? 0;
    this.sel = Math.max(0, this.rows.length - 1);
    this.pose = REST;
    this.stop();
  }

  private async runReplay(): Promise<void> {
    if (this.view.example) { this.replayNote = "No replay for the example run."; this.renderList(); return; }
    this.replayNote = "Replaying through validate.c…";
    this.renderList();
    let r: ReplayResult;
    try { r = await api.auditReplay(); } catch { r = { available: false, reason: "The host app did not answer." }; }
    this.replayNote = !r.available ? `Replay did not run: ${r.reason ?? "unknown reason"}`
      : r.different ? `Replayed ${r.replayed} decisions through validate.c: ${r.identical} identical, ${r.different} different`
      : `Replayed ${r.replayed} decisions through validate.c: ${r.identical} identical`
        + (r.old_format ? ` · ${r.old_format} older records cannot be replayed` : "");
    this.renderList();
  }

  private async refresh(): Promise<void> {
    this.busy = "Copying the log from the VM…";
    this.renderList();
    try {
      const r = await api.auditRefresh();
      this.error = r.ok ? "" : `Could not copy the log: ${r.error ?? "unknown error"}`;
    } catch { this.error = "The host app did not answer."; }
    this.busy = "";
    await this.load();
    void this.runReplay();
  }

  /* ---------- drawing ---------- */

  /* Redrawing replaces the buttons; put keyboard focus back on the same control. */
  private keepFocus(draw: () => void): void {
    const a = document.activeElement as HTMLElement | null;
    let sel = "";
    if (a && this.el.contains(a)) {
      if (a.dataset.act) sel = `[data-act="${a.dataset.act}"]`;
      else if (a.dataset.i) sel = `[data-i="${a.dataset.i}"]`;
      else if (a.classList.contains("au-timeline")) sel = ".au-timeline";
    }
    draw();
    if (sel) this.el.querySelector<HTMLElement>(sel)?.focus();
  }

  private renderAll(): void { this.renderList(); this.renderReplay(); }

  private renderList(): void { this.keepFocus(() => this.drawList()); }

  private renderReplay(): void { this.keepFocus(() => this.drawReplay()); }

  private drawList(): void {
    const v = this.view;
    const s = v.summary;
    const card = verifiedCard(v, this.checkedAt);
    const fetched = v.fetched_at ? hhmm(new Date(v.fetched_at)).slice(0, 5) : "";
    const rows = [...this.rows].reverse();
    const body = rows.map((r) => {
      const d = describeRow(r);
      const mark = markOf(r);
      const dec = rowDecision(r);
      const glyph = r.kind === "chain-start" ? "" : reinGlyph(96, dec.verdict, dec.verdict === "OK" ? 1 : 0, mark === "hold");
      const i = this.rows.indexOf(r);
      return `<tr class="${i === this.sel ? "selected" : ""}${mark === "break" ? " au-break" : ""}">` +
        `<td class="mono"><button type="button" class="au-pick" data-i="${i}" aria-pressed="${i === this.sel}" ` +
        `aria-label="Record ${r.n}, ${esc(d.chip)}, ${esc(d.text)}">${r.n}</button></td>` +
        `<td class="mono">${timeLabel(r.ms)}</td><td>${r.seq !== null && r.kind !== "chain-start" ? shortSeq(r.seq) : "–"}</td>` +
        `<td>${glyph}</td><td><strong class="tone-text-${d.tone}">${esc(d.chip)}</strong> ${esc(d.text)}` +
        `${r.status === "broken" ? ` <strong class="tone-text-refused">Chain broken here</strong>` : ""}</td>` +
        `<td class="mono">${esc(d.rule ?? "–")}</td></tr>`;
    }).join("");
    this.listEl.innerHTML =
      `<h1>Every command and every decision</h1>` +
      `<p class="lede">armgate writes each decision to gate.log and links it to the one before with SHA-256, so a changed byte breaks the chain.</p>` +
      `<div class="au-card"><span class="chip tone-${card.tone}">${icon(card.tone === "allowed" ? "check" : card.tone === "refused" ? "cross" : "clock", 18)}<span>${card.chip}</span></span>` +
      `<div class="au-card-text"><strong>${esc(card.title)}</strong><span>${esc(card.line)}</span></div>` +
      `<div class="au-card-btns"><button type="button" class="btn" data-act="check">Check again</button>` +
      `<button type="button" class="btn" data-act="refresh">Refresh from the VM</button></div></div>` +
      `<p class="au-caveat">${CAVEAT}</p>` +
      `<p class="au-meta" role="status">${esc(this.busy || this.error || this.replayNote)}</p>` +
      `<p class="au-meta">${v.example ? "Example run. Made-up records, not from the gate." :
        `Copy fetched${fetched ? ` at ${fetched}` : ""} · ${s ? hiddenNote(s) : ""}${s?.before_chain ? ` · ${s.before_chain} records from before the chain` : ""}`}</p>` +
      `<table class="au-table"><caption class="visually-hidden">Logged commands, newest first. The time is since the gate started.</caption>` +
      `<thead><tr><th scope="col">Record</th><th scope="col">Time</th><th scope="col">Move</th><th scope="col"><span class="visually-hidden">Strand</span></th>` +
      `<th scope="col">Decision</th><th scope="col">Rule</th></tr></thead><tbody>${body}</tbody></table>` +
      (this.older > 0 ? `<button type="button" class="btn" data-act="older">Show older (${this.older.toLocaleString("en-GB")} more)</button>` : "");
  }

  private drawReplay(): void {
    const r = this.rows[this.sel];
    const total = this.rows.length;
    this.title.innerHTML = `<h2>${r ? `Replay of record ${r.n}` : "Replay"}</h2><span class="au-pill">${icon("clock", 16)} Replay, not live</span>`;
    const marks = timelineMarks(this.rows);
    const pct = total > 1 ? (this.sel / (total - 1)) * 100 : 0;
    const pos = r ? `${timeLabel(r.ms)} since gate start · record ${r.n} (${this.sel + 1} of ${total}) · ${this.playing ? "playing" : "paused"}` : "";
    this.timeline.innerHTML =
      `<div class="au-timeline" role="slider" tabindex="0" aria-label="Timeline of logged records" aria-orientation="horizontal" ` +
      `aria-valuemin="1" aria-valuemax="${Math.max(1, total)}" aria-valuenow="${this.sel + 1}" ` +
      `aria-valuetext="${esc(this.valueText())}"><span class="au-axis"></span>` +
      marks.map((m) => `<span class="au-tick ${m.mark}" style="left:${m.pct.toFixed(2)}%"></span>`).join("") +
      `<span class="au-now" style="left:${pct.toFixed(2)}%"></span></div>`;
    this.controls.innerHTML =
      `<button type="button" class="btn icon-btn" data-act="prev" aria-label="Previous record">${icon("arrow", 20)}</button>` +
      `<button type="button" class="btn btn-primary icon-btn" data-act="play" aria-label="${this.playing ? "Pause" : "Play"}">${this.playing ? icon("pause", 20) : icon("arrow", 20)}</button>` +
      `<button type="button" class="btn icon-btn" data-act="next" aria-label="Next record">${icon("arrow", 20)}</button>` +
      `<button type="button" class="btn" data-act="nextref">Next refusal</button><span class="au-pos">${esc(pos)}</span>`;
    const refused = marks.filter((m) => m.mark === "refusal").length, held = marks.filter((m) => m.mark === "hold").length;
    this.alt.textContent = `Timeline of ${total} records, ${refused} refused and ${held} held. ${this.valueText()}`;
    this.drawScene();
  }

  private valueText(): string {
    const r = this.rows[this.sel];
    if (!r) return "No records";
    const d = describeRow(r);
    return `Record ${r.n}, ${this.sel + 1} of ${this.rows.length}: ${d.chip}. ${d.text}`;
  }

  private drawScene(pose?: Joints): void {
    const r = this.rows[this.sel];
    if (!r) return;
    const p = pose ?? this.pose;
    this.scene.showReplay({
      j: p, decision: r.kind === "chain-start" ? null : rowDecision(r),
      position: `record ${r.n} of ${this.rows.length} · ${timeLabel(r.ms)} since gate start`,
    });
  }

  /* ---------- moving through the records ---------- */

  private select(i: number, glide = false): void {
    if (!this.rows.length) return;
    const prev = this.rows[this.sel];
    this.sel = Math.max(0, Math.min(this.rows.length - 1, i));
    const r = this.rows[this.sel];
    const from = this.pose;
    const to = (r.j && r.j.length === 4 ? r.j : from) as Joints;
    this.pose = to;
    this.renderList();
    this.renderReplay();
    this.el.querySelector<HTMLElement>(".au-table tr.selected")?.scrollIntoView?.({ block: "nearest" });
    // The arm glides between records unless Reduce motion is on; then it jumps (D-73).
    if (glide && !settings.effective().reduce && prev) this.glide(from, to, Math.max(150, gapMs(prev, r) * 0.8));
  }

  private glide(from: Joints, to: Joints, ms: number): void {
    cancelAnimationFrame(this.raf);
    const t0 = performance.now();
    const step = () => {
      const k = Math.min(1, (performance.now() - t0) / ms);
      this.drawScene(from.map((v, i) => v + (to[i] - v) * k) as Joints);
      if (k < 1) this.raf = requestAnimationFrame(step);
    };
    this.raf = requestAnimationFrame(step);
  }

  private play(): void {
    if (this.playing) { this.stop(); this.renderReplay(); return; }
    if (this.sel >= this.rows.length - 1) this.sel = 0;
    this.playing = true;
    this.renderReplay();
    this.tick();
  }

  private tick(): void {
    if (!this.playing) return;
    const a = this.rows[this.sel], b = this.rows[this.sel + 1];
    if (!b) { this.stop(); this.renderReplay(); return; }
    // the real gap between the two records, at most 1 s; at least 250 ms so it can be followed
    this.timer = setTimeout(() => { this.select(this.sel + 1, true); this.tick(); }, Math.max(250, gapMs(a, b)));
  }

  private stop(): void {
    this.playing = false;
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    cancelAnimationFrame(this.raf);
  }

  private onClick(e: Event): void {
    const t = e.target as HTMLElement;
    const pick = t.closest<HTMLButtonElement>("button[data-i]");
    if (pick) { this.stop(); this.select(Number(pick.dataset.i)); return; }
    const act = t.closest<HTMLButtonElement>("button[data-act]")?.dataset.act;
    if (!act) return;
    if (act === "check") { void this.load().then(() => this.runReplay()); }
    else if (act === "refresh") { void this.refresh(); }
    else if (act === "older") { void this.loadOlder(); }
    else if (act === "play") this.play();
    else if (act === "prev") { this.stop(); this.select(this.sel - 1); }
    else if (act === "next") { this.stop(); this.select(this.sel + 1); }
    else if (act === "nextref") {
      this.stop();
      const i = nextMark(this.rows, this.sel, "refusal");
      if (i >= 0) this.select(i); else { this.alt.textContent = "No later refusal in these records."; }
    }
  }

  private async loadOlder(): Promise<void> {
    const first = this.rows[0]?.n;
    if (!first) return;
    try {
      const v = await api.audit(first);
      this.rows = [...(v.rows ?? []), ...this.rows];
      this.sel += (v.rows ?? []).length;
      this.older = v.older ?? 0;
    } catch { this.error = "The host app did not answer."; }
    this.renderAll();
  }

  /* Arrow keys on the timeline: left and right step, Home and End jump, Shift moves between refusals. */
  private onKey(e: KeyboardEvent): void {
    if (!(e.target as HTMLElement).closest(".au-timeline")) return;
    let to = -2;
    if (e.key === "ArrowRight" || e.key === "ArrowUp") to = e.shiftKey ? nextMark(this.rows, this.sel, "refusal") : this.sel + 1;
    else if (e.key === "ArrowLeft" || e.key === "ArrowDown") to = e.shiftKey ? nextMark(this.rows, this.sel, "refusal", -1) : this.sel - 1;
    else if (e.key === "Home") to = 0;
    else if (e.key === "End") to = this.rows.length - 1;
    if (to === -2) return;
    e.preventDefault();
    this.stop();
    if (to >= 0) this.select(to);
  }
}

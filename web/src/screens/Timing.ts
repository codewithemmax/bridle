/* Timing.ts: "Did the gate keep its 10 ms tick?" (context/3 section 5, board 07, D-58).
   Every number comes from traces/timing.json, written by tools/trace_parse.py from real
   tracelogger captures. All runs are listed; none is dropped. The caveat is permanent. */
import { icon } from "../shell/icons";

export interface Run {
  id: string; scenario: string; n: number; title: string; gate_prio: number; load: string; secs: number; at: string;
  expected: number; observed: number; late_ms: number[]; tick_off: number[];
  worst_ms: number | null; p99_ms: number | null; late: number; missing: number; missed: number;
}
export interface TimingData { label: string; example: boolean; period_ms?: number; deadline_ms?: number; runs: Run[]; }

const CAVEAT = "Measured in QEMU on a laptop, so this compares runs with each other. It is not a hardware guarantee.";
const W = 1100;
const H = 240;
const PAD = { l: 44, r: 16, t: 12, b: 28 };

export function ms(v: number | null): string {
  return v === null ? "–" : `${v.toFixed(2)} ms`;
}

/* The one-line summary of a run, for the list and the chart's text alternative. */
export function runLine(r: Run): { text: string; ok: boolean } {
  if (r.missed === 0) return { text: `Every tick on time · worst ${ms(r.worst_ms)}`, ok: true };
  if (r.observed === 0) return { text: `The gate never ran · ${r.expected.toLocaleString("en-GB")} ticks missed`, ok: false };
  return { text: `${r.missed} ticks missed · worst ${ms(r.worst_ms)}`, ok: false };
}

/* Y axis top: at least 6 ms, and enough for the worst tick up to 30 ms (higher is clipped). */
export function yTop(r: Run): number {
  return Math.min(30, Math.max(6, Math.ceil(r.worst_ms ?? 0)));
}

export class Timing {
  readonly el: HTMLElement;
  private data: TimingData | null = null;
  private sel = 0;

  constructor() {
    this.el = document.createElement("div");
    this.el.className = "screen timing";
    this.el.addEventListener("click", (e) => {
      const b = (e.target as HTMLElement).closest<HTMLButtonElement>("button[data-run]");
      if (b) { this.sel = Number(b.dataset.run); this.render(); }
    });
  }

  async show(): Promise<void> {
    if (!this.data) {
      try {
        const r = await fetch("/data/timing.json");
        this.data = r.ok ? ((await r.json()) as TimingData) : { label: "", example: false, runs: [] };
      } catch {
        this.data = { label: "", example: false, runs: [] };
      }
      const hogs = this.data.runs.findIndex((r) => r.scenario === "hogs");
      this.sel = Math.max(0, hogs);
    }
    this.render();
  }

  hide(): void { /* static data */ }

  render(): void {
    const d = this.data;
    if (!d) return;
    const deadline = d.deadline_ms ?? 2;
    if (!d.runs.length) {
      this.el.innerHTML = `<div class="tm-main"><h1>Did the gate keep its 10 ms tick?</h1><p class="lede">${CAVEAT}</p>` +
        `<p>No trace yet. Record one with scripts/trace.sh.</p></div>`;
      return;
    }
    const r = d.runs[this.sel] ?? d.runs[0];
    const line = runLine(r);
    const at = d.runs.map((x) => x.at).sort().pop() ?? "";

    const list = d.runs.map((x, i) => {
      const l = runLine(x);
      return `<li><button type="button" data-run="${i}" aria-pressed="${i === this.sel}">` +
        `<strong>${x.title} · run ${x.n}</strong><span class="${l.ok ? "" : "tone-text-refused"}">${l.text}</span></button></li>`;
    }).join("");

    const head = line.ok
      ? `<span class="chip tone-allowed">${icon("check", 18)}<span>On time</span></span><span class="tm-sentence">Every tick started within ${deadline} ms of when it was due</span>`
      : `<span class="chip tone-refused">${icon("cross", 18)}<span>Missed</span></span><span class="tm-sentence">${r.missed.toLocaleString("en-GB")} of ${r.expected.toLocaleString("en-GB")} ticks were late or never ran</span>`;
    const detail = `Worst ${ms(r.worst_ms)} late · ` +
      (r.p99_ms === null ? "fewer than 99% of ticks ran on time" : `99% of ticks within ${ms(r.p99_ms)}`) +
      ` · gate at priority ${r.gate_prio} · ${r.load === "none" ? "nothing else running" : r.load}`;

    const rows = d.runs.map((x, i) =>
      `<tr class="${i === this.sel ? "selected" : ""}"><td>${x.title} · run ${x.n}</td><td>${x.gate_prio}</td><td>${x.load}</td>` +
      `<td>${ms(x.worst_ms)}</td><td>${ms(x.p99_ms)}</td>` +
      `<td class="${x.missed === 0 ? "tone-text-allowed" : "tone-text-refused"}">${x.missed === 0 ? "None" : `${x.missed} of ${x.expected.toLocaleString("en-GB")}`}</td></tr>`).join("");

    this.el.innerHTML =
      `<nav class="tm-runs" aria-label="Trace runs"><h2>Trace runs, ${r.secs} s each</h2><ul>${list}</ul>` +
      `<p class="tm-how">Captured with tracelogger from armgate's user events 100 and 101, then read from traceprinter output. Last capture ${at.replace("T", " ")}.</p></nav>` +
      `<div class="tm-main"><h1>Did the gate keep its 10 ms tick?</h1><p class="lede">${CAVEAT}` +
      `${d.example ? " Values below are an example run until your own trace replaces them." : ""}</p>` +
      `<p class="tm-head">${head}</p><p class="tm-detail">${detail}</p>` +
      this.chart(r, deadline) +
      `<table class="tm-table"><thead><tr><th>Run</th><th>Gate priority</th><th>Load</th><th>Worst</th><th>99% within</th><th>Missed</th></tr></thead>` +
      `<tbody>${rows}</tbody></table></div>`;
  }

  private chart(r: Run, deadline: number): string {
    const top = yTop(r);
    const n = Math.max(1, r.expected);
    const x = (k: number) => PAD.l + (k / n) * (W - PAD.l - PAD.r);
    const y = (v: number) => PAD.t + (1 - Math.min(v, top) / top) * (H - PAD.t - PAD.b);
    // done: one polyline per unbroken stretch of ticks, so a gap where ticks never ran stays a gap
    const parts: string[] = [];
    let cur: string[] = [];
    r.late_ms.forEach((v, i) => {
      if (i > 0 && r.tick_off[i] - r.tick_off[i - 1] > 1 && cur.length) { parts.push(cur.join(" ")); cur = []; }
      cur.push(`${x(r.tick_off[i]).toFixed(1)},${y(v).toFixed(1)}`);
    });
    if (cur.length) parts.push(cur.join(" "));
    const done = parts.map((p) => `<polyline class="tm-done" points="${p}"/>`).join("");
    const misses = r.late_ms.map((v, i) => (v > deadline ? `<path class="tm-miss" d="M${x(r.tick_off[i]).toFixed(1)} ${(H - PAD.b).toFixed(1)}V${y(v).toFixed(1)}"/>` : "")).join("");
    const grid = [0, top / 3, (2 * top) / 3, top].map((v) =>
      `<path class="tm-grid" d="M${PAD.l} ${y(v).toFixed(1)}H${W - PAD.r}"/><text class="tm-axis" x="${PAD.l - 8}" y="${(y(v) + 5).toFixed(1)}" text-anchor="end">${Math.round(v)}${v === 0 ? " ms" : ""}</text>`).join("");
    const secs = r.secs;
    const xl = [0, secs / 2, secs].map((s, i) =>
      `<text class="tm-axis" x="${x((s * 1000) / 10).toFixed(1)}" y="${H - 6}" text-anchor="${["start", "middle", "end"][i]}">${s} s${i === 2 ? ` · ${r.expected.toLocaleString("en-GB")} ticks` : ""}</text>`).join("");
    // aiproxy killed halfway (scripts/trace.sh): mark when, so the reader sees the tick did not care
    const kx = x((r.secs * 1000) / 2 / 10).toFixed(1);
    const kill = r.scenario === "aikill"
      ? `<path class="tm-event" d="M${kx} ${PAD.t}V${H - PAD.b}"/><text class="tm-axis" x="${Number(kx) + 8}" y="${PAD.t + 16}">aiproxy killed</text>` : "";
    const none = r.observed === 0
      ? `<text class="tm-none" x="${(W / 2).toFixed(0)}" y="${(H / 2).toFixed(0)}" text-anchor="middle">The gate never ran: two busy processes at 62 took every CPU</text>` : "";
    const summary = `${runLine(r).text}. Deadline ${deadline} ms late. ${r.observed} of ${r.expected} ticks ran.`;
    return `<figure class="tm-chart"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${summary}">` +
      grid + `<path class="tm-asked" d="M${PAD.l} ${y(0).toFixed(1)}H${W - PAD.r}"/>` +
      `<path class="tm-deadline" d="M${PAD.l} ${y(deadline).toFixed(1)}H${W - PAD.r}"/>` +
      misses + done + kill + xl + none + `</svg>` +
      `<figcaption class="tm-legend"><span><i class="lg-asked"></i>Asked: the 10 ms schedule</span>` +
      `<span class="tone-text-rein"><i class="lg-done"></i>Done: how late each tick ran</span>` +
      `<span><i class="lg-deadline"></i>Deadline: ${deadline} ms late</span>` +
      `<span class="tone-text-refused"><i class="lg-miss"></i>Missed the deadline</span></figcaption></figure>`;
  }
}

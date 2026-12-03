/* Gate.ts: the gate panel (context/3 section 5, boards 00 to 02). Heartbeat bar, the two
   sentences, then limit bars for the joints and grip. Every number is the gate's own, from
   the state frame and decisions; limits come from limits.h (generated). */
import limits from "../generated/limits.json";
import { describe } from "../copy/describe";
import type { StateFrame, TelemetryStore } from "../store";
import { clock } from "./Decisions";

interface Bar { label: string; min: number; max: number; unit: string; value: (j: number[], g: number, f: StateFrame) => number; }

const BARS: Bar[] = [
  // S4 (D-62): simulated readings; NaN (shown as "–") until the gate reports them
  { label: "Temperature (simulated)", min: 0, max: 100, unit: " °C", value: (_j, _g, f) => f.temp ?? NaN },
  { label: "Distance to you (simulated)", min: 0, max: 100, unit: " cm", value: (_j, _g, f) => f.dist ?? NaN },
  { label: "Base", min: limits.LIM_J0_MIN, max: limits.LIM_J0_MAX, unit: "°", value: (j) => j[0] },
  { label: "Shoulder", min: limits.LIM_J1_MIN, max: limits.LIM_J1_MAX, unit: "°", value: (j) => j[1] },
  { label: "Elbow", min: limits.LIM_J2_MIN, max: limits.LIM_J2_MAX, unit: "°", value: (j) => j[2] },
  { label: "Wrist", min: limits.LIM_J3_MIN, max: limits.LIM_J3_MAX, unit: "°", value: (j) => j[3] },
  { label: "Grip", min: limits.LIM_GRIP_MIN_N, max: limits.LIM_GRIP_MAX_N, unit: " N", value: (_j, g) => g },
];

export function signed(v: number, digits = 1): string {
  return v.toFixed(digits).replace("-", "−");   // a real minus sign, as on the board
}

export class Gate {
  readonly el: HTMLElement;
  private store: TelemetryStore;
  private hb: HTMLElement;
  private s1: HTMLElement;
  private s2: HTMLElement;
  private bars: HTMLElement;

  constructor(store: TelemetryStore) {
    this.store = store;
    this.el = document.createElement("section");
    this.el.className = "gate";
    this.el.setAttribute("aria-labelledby", "gate-h");
    this.el.innerHTML = `<div class="section-head"><h2 id="gate-h">The gate</h2>` +
      `<span class="section-meta">armgate · FIFO 70 · every 10 ms</span></div>`;
    this.hb = document.createElement("div");
    this.s1 = document.createElement("p");
    this.s2 = document.createElement("p");
    this.s1.className = this.s2.className = "gate-sentence";
    this.bars = document.createElement("div");
    this.bars.className = "bars";
    this.el.append(this.hb, this.s1, this.s2, this.bars);
  }

  render(): void {
    const s = this.store;
    const f = s.frame;
    const live = s.live();
    const timeout = limits.LIM_HB_TIMEOUT_MS;

    // heartbeat: age of the planner's last heartbeat, on a 0 to 300 ms scale
    const hb = f ? f.hb : -1;
    const over = hb < 0 || hb > timeout;
    const frac = hb < 0 ? 1 : Math.min(hb / timeout, 1);
    const hbText = hb < 0 ? "none yet" : over ? `${timeout}+ ms` : `${hb} ms`;
    this.hb.className = `bar-row heartbeat${over ? " over" : ""}${live ? "" : " stale"}`;
    this.hb.innerHTML = `<span class="bar-label">Heartbeat</span>` +
      `<span class="hb-track" role="meter" aria-label="Heartbeat age" aria-valuemin="0" aria-valuemax="${timeout}" ` +
      `aria-valuenow="${Math.max(0, Math.min(hb, timeout))}"><span class="hb-fill" style="width:${(frac * 100).toFixed(1)}%"></span>` +
      `<span class="hb-limit"></span></span><span class="bar-value">${hbText}</span>`;

    // sentence one: timing and counts
    if (f) {
      const worst = (f.jmax / 1000).toFixed(1);
      const timing = f.miss === 0 ? `Every tick on time, worst ${worst} ms late` : `${f.miss} ticks ran late, worst ${worst} ms`;
      this.s1.textContent = `${timing} · ${f.ok} allowed, ${f.rej} refused`;
    } else {
      this.s1.textContent = "Waiting for the gate's first state frame.";
    }

    // sentence two: the last refusal
    const lastRej = s.decisions.find((d) => d.verdict === "REJ");
    if (lastRej) {
      const w = describe(lastRej);
      this.s2.innerHTML = `Last refused ${clock(lastRej.at)} · <span class="mono">${lastRej.rule ?? ""}</span> · ${w.text}`;
    } else {
      this.s2.textContent = "Nothing refused yet.";
    }

    // limit bars
    this.bars.innerHTML = BARS.map((b) => {
      const v = f ? b.value(f.j, f.g, f) : NaN;
      const pos = Number.isFinite(v) ? Math.max(0, Math.min(1, (v - b.min) / (b.max - b.min))) : 0.5;
      const val = Number.isFinite(v) ? `${signed(v)}${b.unit}` : "–";
      return `<div class="bar-row${live ? "" : " stale"}"><span class="bar-label">${b.label}</span>` +
        `<span class="limit-track" role="meter" aria-label="${b.label}, limits ${signed(b.min, 0)} to ${signed(b.max, 0)}${b.unit}" ` +
        `aria-valuemin="${b.min}" aria-valuemax="${b.max}" aria-valuenow="${Number.isFinite(v) ? v.toFixed(1) : b.min}">` +
        `<span class="limit-mark" style="left:${(pos * 100).toFixed(2)}%"></span></span>` +
        `<span class="bar-value">${val}</span></div>`;
    }).join("");
  }
}

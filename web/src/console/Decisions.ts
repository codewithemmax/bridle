/* Decisions.ts: every line the gate answered, newest first, as written to /dev/arm/cmd
   (context/3 section 5, boards 00 to 02). Rows: time, label, rein glyph, verdict chip, plain
   words, rule ID, and an expand button for the raw Sent and Reply lines (Enter opens it). */
import { describe } from "../copy/describe";
import { reinGlyph } from "../motif/rein";
import { icon } from "../shell/icons";
import type { Decision, TelemetryStore } from "../store";

const ROWS = 8;
const CHIP_ICON: Record<string, Parameters<typeof icon>[0]> = {
  Allowed: "check", Refused: "cross", Held: "pause", Fault: "triangle", "Not sent": "signal-off",
};

function esc(t: string): string {
  return t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c] as string));
}

export function clock(at: number): string {
  return new Date(at).toLocaleTimeString("en-GB");
}

export class Decisions {
  readonly el: HTMLElement;
  private list: HTMLOListElement;
  private store: TelemetryStore;
  private open = new Set<string>();
  private lastKey = "";

  constructor(store: TelemetryStore) {
    this.store = store;
    this.el = document.createElement("section");
    this.el.className = "decisions";
    this.el.setAttribute("aria-labelledby", "decisions-h");
    this.el.innerHTML = `<div class="section-head"><h2 id="decisions-h">Decisions</h2>` +
      `<span class="section-meta">Newest first, as written to /dev/arm/cmd</span></div>`;
    this.list = document.createElement("ol");
    this.list.className = "decision-list";
    this.list.setAttribute("aria-live", "polite");
    this.list.setAttribute("aria-relevant", "additions");
    this.el.append(this.list);
    this.list.addEventListener("click", (e) => {
      const b = (e.target as HTMLElement).closest<HTMLButtonElement>("button[data-key]");
      if (!b) return;
      const k = b.dataset.key as string;
      if (this.open.has(k)) this.open.delete(k); else this.open.add(k);
      this.lastKey = "";
      this.render();
      this.list.querySelector<HTMLButtonElement>(`button[data-key="${CSS.escape(k)}"]`)?.focus();
    });
  }

  private key(d: Decision): string {
    return `${d.at}|${d.seq}|${d.sent}`;
  }

  render(): void {
    const rows = this.store.decisions.slice(0, ROWS);
    const key = rows.map((d) => this.key(d)).join("~") + `|${[...this.open].join(",")}`;
    if (key === this.lastKey) return;               // only re-render when something changed
    this.lastKey = key;
    if (rows.length === 0) {
      this.list.innerHTML = `<li class="decision-empty">No commands yet. The gate's answers will appear here.</li>`;
      return;
    }
    this.list.innerHTML = rows.map((d, i) => this.row(d, i)).join("");
  }

  private row(d: Decision, i: number): string {
    const w = describe(d);
    const k = this.key(d);
    const isOpen = this.open.has(k);
    const frac = d.verdict === "OK" ? 1 : 0;
    const glyph = reinGlyph(96, d.verdict === "HOLD" ? "OK" : d.verdict, d.verdict === "HOLD" ? 0.5 : frac, d.verdict === "HOLD");
    const rule = w.rule ? `<span class="mono rule-id">${esc(w.rule)}</span>` : `<span class="no-rule" aria-label="no rule">–</span>`;
    const panelId = `raw-${i}`;
    const raw = isOpen
      ? `<div class="raw" id="${panelId}"><span>Sent</span><code class="mono">${esc(d.sent)}</code>` +
        `<span>Reply</span><code class="mono">${esc(d.reply)}</code></div>`
      : "";
    return `<li class="decision${isOpen ? " open" : ""}">` +
      `<span class="d-time">${clock(d.at)}</span><span class="d-label"${d.seq ? ` title="seq ${d.seq}"` : ""}>${esc(w.label)}</span>${glyph}` +
      `<span class="chip tone-${w.tone}">${icon(CHIP_ICON[w.chip] ?? "dots", 16)}<span>${w.chip}</span></span>` +
      `<span class="d-text">${esc(w.text)}</span>${rule}` +
      `<button class="icon-btn" type="button" data-key="${esc(k)}" aria-expanded="${isOpen}" aria-controls="${panelId}" ` +
      `aria-label="${isOpen ? "Hide" : "Show"} the raw lines for ${esc(w.label)}">${isOpen ? chevron("up") : chevron("right")}</button>` +
      raw + `</li>`;
  }
}

function chevron(dir: "up" | "right"): string {
  const d = dir === "up" ? "M6 15l6-6 6 6" : "M9 6l6 6-6 6";
  return `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" ` +
    `stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${d}"/></svg>`;
}

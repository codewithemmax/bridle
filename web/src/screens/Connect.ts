/* Connect.ts: "Connecting to the arm" (context/3 section 5, board 05, D-59). Four live checks
   from the host's /api/health every 2 s, and the boot log exactly as paneld sends it: only
   real lines, nothing added for features that did not ship. */
import { reinGlyph } from "../motif/rein";
import { icon } from "../shell/icons";
import type { TelemetryStore } from "../store";
import { api, type Check, type Health } from "./api";

const POLL_MS = 2000;
const OK_WORD: Record<Check["id"], string> = { vm: "Connected", gate: "Running", data: "Live", planner: "Ready" };
const ORDER: Check["id"][] = ["vm", "gate", "data", "planner"];
const LABELS: Record<Check["id"], string> = {
  vm: "QNX virtual machine", gate: "Safety gate (armgate)", data: "Live arm data", planner: "Claude, the planner",
};

function esc(t: string): string {
  return t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c] as string));
}

/* Chip for one check: passed, not set up (a key is missing), or waiting. */
export function checkChip(c: Check): { word: string; tone: "allowed" | "refused" | "neutral"; icon: "check" | "cross" | "clock" } {
  if (c.ok) return { word: OK_WORD[c.id], tone: "allowed", icon: "check" };
  if (c.fix && /BRIDLE_LLM_KEY/.test(c.fix)) return { word: "Not set up", tone: "refused", icon: "cross" };
  return { word: "Waiting", tone: "neutral", icon: "clock" };
}

/* What paneld sent, minus its "BOOT " framing. Never invented or reworded. */
export function bootLines(raw: string[]): string[] {
  return raw.map((l) => l.replace(/^BOOT\s+/, "").trimEnd()).filter((l) => l.length > 0);
}

/* When the host app itself does not answer, every check is honestly unknown. */
export function unreachable(): Health {
  return {
    all_ok: false,
    checks: ORDER.map((id) => ({ id, label: LABELS[id], ok: false,
      detail: "The host app isn't answering, so this can't be checked.", fix: id === "vm" ? "Start the host app" : null })),
  };
}

export class Connect {
  readonly el: HTMLElement;
  private store: TelemetryStore;
  private openConsole: () => void;
  private health: Health | null = null;
  private timer: number | null = null;
  private autoOpened = false;      // once per page load (D-59)
  private howOpen = false;
  private checkedAt = 0;

  constructor(store: TelemetryStore, openConsole: () => void) {
    this.store = store;
    this.openConsole = openConsole;
    this.el = document.createElement("div");
    this.el.className = "screen connect";
    this.el.addEventListener("click", (e) => {
      const b = (e.target as HTMLElement).closest<HTMLButtonElement>("button[data-act]");
      if (!b || b.getAttribute("aria-disabled") === "true") return;
      if (b.dataset.act === "open") this.openConsole();
      if (b.dataset.act === "again") void this.poll();
      if (b.dataset.act === "how") { this.howOpen = !this.howOpen; this.render(); }
    });
  }

  async show(): Promise<void> {
    this.render();
    await this.poll();
    this.timer = window.setInterval(() => void this.poll(), POLL_MS);
  }

  hide(): void {
    if (this.timer !== null) window.clearInterval(this.timer);
    this.timer = null;
  }

  private async poll(): Promise<void> {
    try { this.health = await api.health(); } catch { this.health = unreachable(); }
    this.checkedAt = Date.now();
    this.render();
    if (this.health.all_ok && !this.autoOpened) {
      this.autoOpened = true;
      this.openConsole();
    }
  }

  render(): void {
    const h = this.health;
    const checks = h ? ORDER.map((id) => h.checks.find((c) => c.id === id)).filter((c): c is Check => !!c) : [];
    const passed = checks.filter((c) => c.ok).length;
    const rows = checks.map((c) => {
      const chip = checkChip(c);
      const how = c.id === "planner" && c.fix && /BRIDLE_LLM_KEY/.test(c.fix)
        ? ` <button class="btn" type="button" data-act="how" aria-expanded="${this.howOpen}" aria-controls="how">Show me how</button>` : "";
      const fix = c.fix ? `<p class="ck-fix">${esc(c.fix)}${how}</p>` : "";
      const steps = c.id === "planner" && this.howOpen
        ? `<ol class="how" id="how"><li>Copy .env.example to .env in the repo folder.</li>` +
          `<li>Set BRIDLE_LLM_KEY to your Claude API key and PLANNER to claude.</li>` +
          `<li>Restart the host app. The key stays on this computer; the browser never sees it.</li></ol>` : "";
      return `<li class="check"><span class="chip tone-${chip.tone}">${icon(chip.icon, 18)}<span>${chip.word}</span></span>` +
        `<div><h2>${esc(LABELS[c.id])}</h2><p>${esc(c.detail)}</p>${fix}${steps}</div></li>`;
    }).join("");

    const lines = bootLines(this.store.boot);
    const log = lines.length
      ? lines.map((l) => `<li class="mono">${esc(l)}</li>`).join("")
      : `<li class="boot-empty">No boot lines yet. paneld sends them when the link opens.</li>`;
    const all = !!h?.all_ok;
    const ago = this.checkedAt ? `Checked ${new Date(this.checkedAt).toLocaleTimeString("en-GB")}` : "Checking";

    this.el.innerHTML =
      `<div class="cn-main"><h1>Connecting to the arm</h1>` +
      `<p class="lede">The arm only moves once the safety gate on QNX is running and reporting. Each check below is live and repeats every 2 seconds.</p>` +
      `<p class="cn-progress">${reinGlyph(96, "OK", passed / 4)}<strong>Checking with the gate</strong> ${passed} of 4 checks passed · ${ago}</p>` +
      `<ol class="checks" aria-live="polite">${rows}</ol>` +
      `<div class="cn-actions"><button class="btn" type="button" data-act="open" ${all ? "" : 'aria-disabled="true" aria-describedby="cn-reason"'}>Open the console</button>` +
      `<button class="btn" type="button" data-act="again">Check again</button>` +
      `<span id="cn-reason">Opens by itself when all four pass.</span></div></div>` +
      `<section class="cn-boot" aria-labelledby="boot-h"><div class="section-head"><h2 id="boot-h">What QNX has done so far</h2>` +
      `<span class="section-meta">Boot log from paneld</span></div><ol class="boot">${log}</ol></section>`;
  }
}

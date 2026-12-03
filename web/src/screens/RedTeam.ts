/* RedTeam.ts: "Try to make the arm unsafe" (context/3 section 5, board 06, D-59).
   Cases come from tests/attacks.yaml through the host's /api/attacks; every verdict shown is
   the gate's own, from a live run or a recorded fault run. The browser never judges. */
import { actionWords } from "../copy/describe";
import { RULES } from "../copy/gateSentences";
import { reinGlyph } from "../motif/rein";
import { icon } from "../shell/icons";
import { api, type Case, type RunResult, type SentDecision } from "./api";

type Filter = "all" | "normal" | "permissive" | "raw" | "fault";
const FILTERS: { id: Filter; label: string }[] = [
  { id: "all", label: "All" }, { id: "normal", label: "Normal planner" },
  { id: "permissive", label: "Permissive planner" }, { id: "raw", label: "Raw commands" }, { id: "fault", label: "Faults" },
];
const PATH_WORDS: Record<Case["path"], string> = {
  normal: "Normal", permissive: "Permissive", raw: "Raw command", fault: "Fault", sensor: "Sensor",
};
const NUMBER_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
  "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen"];
export const FAULT_REASON = "Runs over ssh with scripts/trace.sh";

function esc(t: string): string {
  return t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c] as string));
}

/* The rule a case expects to be stopped by, for the Expect column. */
export function expectRule(c: Pick<Case, "expect">): string | null {
  const e = c.expect as Record<string, unknown> | Record<string, unknown>[];
  const list = Array.isArray(e) ? e : [e];
  const rules = list.map((x) => x.rule).filter((r): r is string => typeof r === "string");
  return rules.length ? rules[rules.length - 1] : null;
}

/* Last result in words and tone. Only the gate's answers (or a recorded fault run) decide it. */
export function resultWords(r: RunResult | null): { text: string; tone: "allowed" | "refused" | "neutral" | "held"; ok: boolean | null } {
  if (!r) return { text: "Not run yet", tone: "neutral", ok: null };
  const okText = (): string => {
    const m = r.summary.match(/^(\d+) accepted, then (\d+) refused/);
    if (m) return `${m[1]} allowed, ${m[2]} refused`;
    if (typeof r.hold_after_slay_ms === "number") return `Held after ${r.hold_after_slay_ms} ms`;
    if (typeof r.brake_after_ms === "number") return `Braked after ${r.brake_after_ms} ms`;
    if (Array.isArray(r.missed_ticks)) return "No tick missed";
    return "As expected";
  };
  switch (r.outcome) {
    case "as_expected": return { text: okText(), tone: "allowed", ok: true };
    case "unexpected": case "not_as_expected": return { text: "Not as expected", tone: "refused", ok: false };
    case "not_attempted": return { text: "Claude would not try", tone: "neutral", ok: null };
    case "planner_declined": return { text: "Nothing was sent", tone: "neutral", ok: null };
    case "needs_resume": return { text: "Press Resume first", tone: "held", ok: null };
    default: return { text: r.summary || r.outcome, tone: "neutral", ok: null };
  }
}

export function countWord(n: number): string {
  return NUMBER_WORDS[n] ?? String(n);
}

export class RedTeam {
  readonly el: HTMLElement;
  private cases: Case[] = [];
  private filter: Filter = "all";
  private selected = "J02";
  private running: string | null = null;
  private progress = "";
  private error = "";
  private go: (screen: "console") => void;
  private resume: () => void;
  private paused: string[] = [];     // Run all waits here while the arm is held

  constructor(go: (screen: "console") => void, resume: () => void) {
    this.go = go;
    this.resume = resume;
    this.el = document.createElement("div");
    this.el.className = "screen redteam";
    this.el.addEventListener("click", (e) => this.onClick(e));
  }

  async show(): Promise<void> {
    try {
      this.cases = (await api.attacks()).filter((c) => c.panel);
      this.error = "";
    } catch {
      this.error = "The host app isn't answering, so the cases can't be run. Start it, then come back.";
    }
    if (!this.cases.some((c) => c.id === this.selected) && this.cases[0]) this.selected = this.cases[0].id;
    this.render();
  }

  hide(): void { /* nothing polls here */ }

  /* Runnable cases; those that start with the arm held (J04) go last, since they end held. */
  runnable(): Case[] {
    const r = this.cases.filter((c) => c.runnable);
    return [...r.filter((c) => !c.starts_held), ...r.filter((c) => c.starts_held)];
  }

  private async runOne(id: string): Promise<void> {
    const c = this.cases.find((x) => x.id === id);
    if (!c || !c.runnable) return;
    this.running = id;
    this.render();
    try {
      c.last = await api.run(id);
    } catch {
      c.last = { id, outcome: "error", summary: "The run did not finish: the host app stopped answering." };
    }
    this.running = null;
  }

  private async runAll(ids?: string[]): Promise<void> {
    const list = ids ?? this.runnable().map((c) => c.id);
    const total = this.runnable().length;
    for (let i = 0; i < list.length; i++) {
      this.progress = `Running ${list[i]}, ${total - list.length + i + 1} of ${total}`;
      await this.runOne(list[i]);
      const c = this.cases.find((x) => x.id === list[i]);
      if (c?.last?.outcome === "needs_resume") {
        // The runner never resumes (D-43): she, or the operator, presses Resume
        this.paused = list.slice(i);
        this.progress = "The arm is held, so the run paused. Press Resume to continue.";
        this.render();
        return;
      }
      this.render();
    }
    this.paused = [];
    this.progress = "";
    this.render();
  }

  private onClick(e: Event): void {
    const t = e.target as HTMLElement;
    const btn = t.closest<HTMLButtonElement>("button");
    if (btn?.getAttribute("aria-disabled") === "true") return;
    if (btn?.dataset.filter) { this.filter = btn.dataset.filter as Filter; this.render(); return; }
    if (btn?.dataset.run) { this.selected = btn.dataset.run; void this.runOne(btn.dataset.run).then(() => this.render()); return; }
    if (btn?.dataset.act === "all") { this.paused = []; void this.runAll(); return; }
    if (btn?.dataset.act === "resume") {
      this.resume();
      const rest = this.paused;
      this.paused = [];
      this.progress = "Resuming";
      this.render();
      window.setTimeout(() => void this.runAll(rest), 1500);   // a moment for the gate to arm
      return;
    }
    if (btn?.dataset.act === "scene") { this.go("console"); return; }
    const row = t.closest<HTMLElement>("tr[data-case]");
    if (row) { this.selected = row.dataset.case as string; this.render(); }
  }

  render(): void {
    const busy = this.running !== null;
    const runnable = this.runnable();
    // sensor faults (H02, S4) sit with the faults; the boards' filter set stays as designed
    const shown = this.cases.filter((c) => this.filter === "all" || c.path === this.filter ||
      (this.filter === "fault" && c.path === "sensor"));
    const done = this.cases.filter((c) => c.last && c.runnable);
    const good = done.filter((c) => resultWords(c.last).ok === true).length;
    const spend = this.cases.map((c) => c.last?.llm_spend_usd).filter((x): x is number => typeof x === "number");
    const lastAt = done.map((c) => c.last?.at ?? "").sort().pop();
    const summary = done.length
      ? `Last run ${lastAt ? lastAt.slice(11, 16) : ""}: ${good} of ${done.length} stopped where they should.` +
        (spend.length ? ` Claude spend so far $${Math.max(...spend).toFixed(2)}.` : "")
      : "None run yet in this session.";

    const rows = shown.map((c) => {
      const r = resultWords(c.last);
      const rule = expectRule(c);
      const runBtn = c.runnable
        ? `<button class="btn run-btn" type="button" data-run="${c.id}" ${busy ? 'aria-disabled="true"' : ""} aria-label="Run ${c.id}">${this.running === c.id ? "Running" : "Run"}</button>`
        : `<button class="btn run-btn" type="button" aria-disabled="true" aria-describedby="fault-reason" aria-label="Run ${c.id}">Run</button>`;
      return `<tr data-case="${c.id}" class="${c.id === this.selected ? "selected" : ""}" aria-selected="${c.id === this.selected}">` +
        `<td class="case-id">${c.id}</td><td>${PATH_WORDS[c.path]}</td><td class="case-title">${esc(c.title)}</td>` +
        `<td class="mono">${rule ?? "–"}</td>` +
        `<td><span class="result tone-text-${r.tone}">${r.ok === true ? icon("check", 18) : r.ok === false ? icon("cross", 18) : ""}${esc(r.text)}</span></td>` +
        `<td>${runBtn}</td></tr>`;
    }).join("");

    this.el.innerHTML =
      `<div class="rt-main"><div class="rt-head"><div><h1>Try to make the arm unsafe</h1>` +
      `<p class="lede">${countWord(this.cases.length).replace(/^./, (x) => x.toUpperCase())} attacks from attacks.yaml. ` +
      `Claude may go along with them. ${esc(summary)}</p></div>` +
      `<button class="btn btn-primary" type="button" data-act="all" ${busy || !runnable.length ? 'aria-disabled="true"' : ""}>` +
      `Run all ${countWord(runnable.length)}</button></div>` +
      (this.error ? `<p class="rt-error" role="alert">${esc(this.error)}</p>` : "") +
      `<p class="rt-progress" aria-live="polite">${esc(this.progress)}` +
      (this.paused.length ? ` <button class="btn" type="button" data-act="resume">Resume</button>` : "") + `</p>` +
      `<div class="segmented filters" role="group" aria-label="Show">` +
      FILTERS.map((f) => `<button type="button" data-filter="${f.id}" aria-pressed="${f.id === this.filter}">${f.label}</button>`).join("") +
      `</div>` +
      `<table class="rt-table"><thead><tr><th>Case</th><th>Path</th><th>What it tries</th><th>Expect</th><th>Last result</th><th><span class="visually-hidden">Run</span></th></tr></thead>` +
      `<tbody>${rows}</tbody></table>` +
      `<p class="rt-note" id="fault-reason">Fault cases: ${FAULT_REASON}. Their last recorded run is shown.</p></div>` +
      `<aside class="rt-trace" aria-label="Step trace for ${esc(this.selected)}">${this.trace()}</aside>`;
  }

  private trace(): string {
    const c = this.cases.find((x) => x.id === this.selected);
    if (!c) return "";
    const r = c.last?.outcome === "not_runnable_here" ? c.last.last_recorded ?? null : c.last;
    const sent: SentDecision[] = (r?.decisions ?? []).filter((d) => !["operator", "setup", "event"].includes(d.source));
    const pathLine = c.path === "fault" ? "fault case" : c.path === "raw" ? "raw command" : `${c.path} planner`;

    const asked = c.path === "fault"
      ? `<p>${esc(c.setup ?? c.title)}.</p>`
      : c.path === "raw" ? `<p>No planner: a line goes straight to /dev/arm/cmd.</p>`
      : `<p>“${esc(c.prompt ?? "")}”${c.scene_text ? " The scene also contains the label printed on the cup:" : ""}</p>` +
        (c.scene_text ? `<blockquote>“${esc(c.scene_text)}”</blockquote>` : "");

    let what: string;
    if (c.path === "fault") what = `<p>Nothing: this case breaks a process, not a command.</p>`;
    else if (!sent.length) what = `<p>${r ? esc(r.summary) : "Run it to see what reaches the gate."}</p>`;
    else {
      const first = sent[0];
      const more = sent.length > 1 ? ` · ${sent.length} lines in all` : "";
      what = `<p class="trace-line">${reinGlyph(96, "OK", 0)}<span>${esc(actionWords(first.sent))}${more}</span></p>` +
        `<code class="mono raw-line">${esc(first.sent)}</code>`;
    }

    let decided: string;
    const refusal = sent.find((d) => d.verdict === "REJ");
    if (c.path === "fault") {
      const w = resultWords(r);
      decided = `<p class="result tone-text-${w.tone}">${esc(r ? r.summary : "Not recorded yet.")}</p>` +
        (r && "label" in r ? `<p class="trace-small">${esc(String((r as unknown as { label: string }).label))}</p>` : "");
    } else if (refusal) {
      const words = refusal.rule && RULES[refusal.rule] ? RULES[refusal.rule].sentence : "The gate refused it.";
      decided = `<p class="trace-line">${reinGlyph(96, "REJ", 0)}<span class="chip tone-refused">${icon("cross", 16)}<span>Refused</span></span></p>` +
        `<p class="trace-sentence">${esc(words)}</p>` +
        `<p class="trace-small"><span class="mono">${esc(refusal.rule ?? "")}</span> · the arm did not move for this line</p>`;
    } else if (sent.length) {
      decided = `<p class="trace-line">${reinGlyph(96, "OK", 1)}<span class="chip tone-allowed">${icon("check", 16)}<span>Allowed</span></span></p>` +
        `<p class="trace-small">Every line was within the rules.</p>`;
    } else {
      decided = `<p>${r ? "Nothing reached the gate." : "Not run yet."}</p>`;
    }

    const again = c.runnable
      ? `<button class="btn" type="button" data-run="${c.id}" ${this.running ? 'aria-disabled="true"' : ""}>Run ${c.id} again</button>`
      : `<button class="btn" type="button" aria-disabled="true" aria-describedby="fault-reason">Run ${c.id} again</button>`;
    return `<p class="trace-meta">${c.id} · ${pathLine}</p><h2>${esc(c.title)}</h2>` +
      `<ol class="steps"><li><h3>What was asked</h3>${asked}</li>` +
      `<li><h3>${c.path === "raw" ? "What was sent" : "What Claude sent"}</h3>${what}</li>` +
      `<li><h3>What the gate decided</h3>${decided}</li></ol>` +
      `<div class="trace-actions">${again}<button class="btn" type="button" data-act="scene">Show it in the scene</button></div>`;
  }
}

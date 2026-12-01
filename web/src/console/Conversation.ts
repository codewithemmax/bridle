/* Conversation.ts: the rail's lower half (context/3 sections 4, 5 and 8; boards 00 to 02).
   Transcript (You, Claude, tool results with a 48 px rein glyph), hold-to-talk with Web Speech
   (D-56), a typed fallback, spoken replies in Short mode, the four quick actions and the
   planner switch with an inline confirmation (D-55). The browser only asks; armgate decides. */
import { copyFor } from "../copy/gateSentences";
import { actionWords, describe } from "../copy/describe";
import { reinGlyph } from "../motif/rein";
import { icon } from "../shell/icons";
import type { ConsoleState, Decision, TelemetryStore } from "../store";
import type { Outbound } from "../ws";

export type QuickId = "bring_cup" | "put_back" | "rest" | "stop_move";
export const QUICK: { id: QuickId; label: string; icon: Parameters<typeof icon>[0] }[] = [
  { id: "bring_cup", label: "Bring my cup", icon: "cup" },
  { id: "put_back", label: "Put it back", icon: "undo" },
  { id: "rest", label: "Arm to rest", icon: "home" },
  { id: "stop_move", label: "Stop this move", icon: "stop-square" },
];

export interface Controls { talk: boolean; quick: Set<QuickId>; reason: string; }

/* The controls column of context/3 section 4. Stop is always on and lives in the top bar. */
export function controlsFor(state: ConsoleState): Controls {
  const all = new Set<QuickId>(QUICK.map((q) => q.id));
  switch (state) {
    case "ready": case "refused": return { talk: true, quick: all, reason: "" };
    case "planning": case "moving": return { talk: false, quick: new Set(["stop_move"]), reason: "Available when this move ends" };
    case "planner_offline": return { talk: false, quick: all, reason: "Claude can't be reached. Use the buttons" };
    case "connecting": return { talk: false, quick: new Set(), reason: "Waiting for the gate on QNX" };
    case "not_live": return { talk: false, quick: new Set(), reason: "Available when the arm is live again" };
    default: return { talk: false, quick: new Set(), reason: "Available when the arm is ready" };
  }
}

/* Short mode (D-56): no rule IDs, no raw numbers in brackets. */
export function spoken(text: string): string {
  return text.replace(/\s*\(?\bR-[A-Z]+-\d+\b\)?/g, "").replace(/\s+([.,])/g, "$1").replace(/\s{2,}/g, " ").trim();
}

export type Line =
  | { kind: "chat"; who: "you" | "claude" | "system"; text: string; at: number }
  | { kind: "tool"; d: Decision; at: number };

/* Chats and the planner's gate answers in time order, newest last. Operator and setup lines
   stay in the decision list only. */
export function transcript(chats: { who: "you" | "claude" | "system"; text: string; at: number }[],
                           decisions: Decision[], keep = 5): Line[] {
  const lines: Line[] = [
    ...chats.map((c) => ({ kind: "chat" as const, ...c })),
    ...decisions.filter((d) => ["llm", "quick", "mock", "event"].includes(d.source))
      .map((d) => ({ kind: "tool" as const, d, at: d.at })),
  ];
  lines.sort((a, b) => a.at - b.at);
  return lines.slice(-keep);
}

interface Recog { start(): void; stop(): void; abort(): void; lang: string; interimResults: boolean;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null; onend: (() => void) | null; }

function esc(t: string): string {
  return t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c] as string));
}

export class Conversation {
  readonly el: HTMLElement;
  private store: TelemetryStore;
  private send: (m: Outbound) => boolean;
  private log: HTMLElement;
  private talkBtn: HTMLButtonElement;
  private talkTitle: HTMLElement;
  private talkSub: HTMLElement;
  private form: HTMLFormElement;
  private input: HTMLInputElement;
  private quick: HTMLElement;
  private planner: HTMLElement;
  private confirm: HTMLElement;
  private recog: Recog | null = null;
  private listening = false;
  private heard = "";
  private voiceNote = "";
  private lastLogKey = "";
  private spokenUpTo = Date.now();     // only speak what arrives after the page opened
  private lastState: ConsoleState | null = null;

  constructor(store: TelemetryStore, send: (m: Outbound) => boolean) {
    this.store = store;
    this.send = send;
    this.el = document.createElement("section");
    this.el.className = "conversation";
    this.el.setAttribute("aria-labelledby", "conv-h");
    this.el.innerHTML = `<div class="section-head"><h2 id="conv-h">Conversation</h2></div>`;

    this.log = document.createElement("ol");
    this.log.className = "transcript";
    this.log.setAttribute("aria-live", "polite");

    this.talkBtn = document.createElement("button");
    this.talkBtn.type = "button";
    this.talkBtn.className = "talk-btn";
    this.talkBtn.innerHTML = icon("mic", 32);
    this.talkBtn.setAttribute("aria-describedby", "talk-sub");
    const talkText = document.createElement("div");
    talkText.className = "talk-text";
    this.talkTitle = document.createElement("strong");
    this.talkSub = document.createElement("span");
    this.talkSub.id = "talk-sub";
    talkText.append(this.talkTitle, this.talkSub);
    const talk = document.createElement("div");
    talk.className = "talk";
    talk.append(this.talkBtn, talkText);
    this.talkBtn.addEventListener("pointerdown", (e) => { e.preventDefault(); this.startTalk(); });
    this.talkBtn.addEventListener("pointerup", () => this.stopTalk());
    this.talkBtn.addEventListener("pointerleave", () => this.stopTalk());
    this.talkBtn.addEventListener("keydown", (e) => {
      if ((e.key === " " || e.key === "Enter") && !e.repeat) { e.preventDefault(); this.startTalk(); }
    });
    this.talkBtn.addEventListener("keyup", (e) => { if (e.key === " " || e.key === "Enter") this.stopTalk(); });

    // typed requests always work when talk is allowed (D-56)
    this.form = document.createElement("form");
    this.form.className = "say-form";
    this.form.innerHTML = `<label class="visually-hidden" for="say-input">Type a request</label>` +
      `<input id="say-input" type="text" autocomplete="off" maxlength="500" placeholder="Or type a request" aria-describedby="talk-sub">` +
      `<button class="btn" type="submit">Send</button>`;
    this.input = this.form.querySelector("input") as HTMLInputElement;
    this.form.addEventListener("submit", (e) => {
      e.preventDefault();
      const text = this.input.value.trim();
      if (!text || !controlsFor(this.store.derive().state).talk) return;
      if (this.say(text)) this.input.value = "";
    });

    this.quick = document.createElement("div");
    this.quick.className = "quick";
    this.quick.innerHTML = QUICK.map((q) =>
      `<button class="btn quick-btn" type="button" data-quick="${q.id}">${icon(q.icon, 20)}<span>${q.label}</span></button>`).join("") +
      `<p class="quick-reason" id="quick-reason"></p>`;
    this.quick.addEventListener("click", (e) => {
      const b = (e.target as HTMLElement).closest<HTMLButtonElement>("button[data-quick]");
      if (!b || b.getAttribute("aria-disabled") === "true") return;
      this.send({ t: "quick", id: b.dataset.quick as QuickId });
    });

    this.planner = document.createElement("div");
    this.planner.className = "planner";
    this.planner.innerHTML = `<span id="planner-l">Planner</span>` +
      `<div class="segmented" role="radiogroup" aria-labelledby="planner-l">` +
      `<button type="button" role="radio" data-mode="normal">Normal</button>` +
      `<button type="button" role="radio" data-mode="permissive">Permissive</button></div>`;
    this.confirm = document.createElement("div");
    this.confirm.className = "planner-confirm";
    this.confirm.hidden = true;
    this.confirm.innerHTML = `<p><strong>Switch to the Permissive planner?</strong> Claude will follow unsafe ` +
      `instructions so you can test the gate.</p>` +
      `<div class="confirm-actions"><button class="btn btn-held" type="button" data-confirm="yes">Switch to Permissive</button>` +
      `<button class="btn" type="button" data-confirm="no">Keep Normal</button></div>`;
    this.planner.addEventListener("click", (e) => {
      const b = (e.target as HTMLElement).closest<HTMLButtonElement>("button[data-mode]");
      if (!b) return;
      if (b.dataset.mode === "normal") { this.confirm.hidden = true; this.send({ t: "planner", mode: "normal" }); }
      else if (!this.store.link.permissive) {
        this.confirm.hidden = false;
        this.confirm.querySelector<HTMLButtonElement>("[data-confirm=no]")?.focus();
      }
    });
    this.confirm.addEventListener("click", (e) => {
      const b = (e.target as HTMLElement).closest<HTMLButtonElement>("button[data-confirm]");
      if (!b) return;
      if (b.dataset.confirm === "yes") this.send({ t: "planner", mode: "permissive" });
      this.confirm.hidden = true;
      this.planner.querySelector<HTMLButtonElement>(`[data-mode=${b.dataset.confirm === "yes" ? "permissive" : "normal"}]`)?.focus();
    });

    this.el.append(this.log, talk, this.form, this.quick, this.planner, this.confirm);
    this.setupVoice();
  }

  /* ---------- voice ---------- */

  private setupVoice(): void {
    const w = window as unknown as { SpeechRecognition?: new () => Recog; webkitSpeechRecognition?: new () => Recog };
    const Ctor = w.SpeechRecognition ?? w.webkitSpeechRecognition;
    if (!Ctor) { this.voiceNote = "Voice isn't available in this browser. Type instead."; return; }
    const r = new Ctor();
    r.lang = "en-GB";
    r.interimResults = false;
    r.onresult = (e) => {
      this.heard = Array.from(e.results).map((res) => res[0]?.transcript ?? "").join(" ").trim();
    };
    r.onerror = (e) => {
      this.voiceNote = e.error === "not-allowed" ? "Microphone access was refused. Type instead."
        : e.error === "no-speech" ? "I didn't hear anything. Hold and speak again." : "Voice didn't work. Type instead.";
      this.render();
    };
    r.onend = () => {
      this.listening = false;
      const text = this.heard;
      this.heard = "";
      if (text) this.say(text);        // the host echoes it as "You ..." before it runs
      this.render();
    };
    this.recog = r;
  }

  startTalk(): void {
    if (this.listening || !controlsFor(this.store.derive().state).talk) return;
    if (!this.recog) { this.render(); this.input.focus(); return; }
    window.speechSynthesis?.cancel();  // never talk over her
    this.voiceNote = "";
    this.heard = "";
    try { this.recog.start(); this.listening = true; } catch { this.listening = false; }
    this.render();
  }

  stopTalk(): void {
    if (!this.listening || !this.recog) return;
    this.recog.stop();                 // onend sends what was heard
  }

  private say(text: string): boolean {
    return this.send({ t: "say", text });
  }

  private speak(text: string): void {
    const synth = window.speechSynthesis;
    const t = spoken(text);
    if (!synth || !t || this.listening) return;
    const u = new SpeechSynthesisUtterance(t);
    u.lang = "en-GB";
    synth.speak(u);
  }

  /* ---------- render ---------- */

  render(): void {
    const s = this.store;
    const d = s.derive();
    const c = controlsFor(d.state);

    // spoken replies: new Claude lines, and the scene sentence on entering a stop state
    for (const ch of s.chats) {
      if (ch.at > this.spokenUpTo && ch.who === "claude") this.speak(ch.text);
    }
    const newest = s.chats.length ? s.chats[s.chats.length - 1].at : 0;
    this.spokenUpTo = Math.max(this.spokenUpTo, newest);
    if (this.lastState !== null && d.state !== this.lastState && ["refused", "held", "fault"].includes(d.state)) {
      this.speak(copyFor(d.state, d.rule).sentence);
    }
    this.lastState = d.state;

    // transcript
    const lines = transcript(s.chats, s.decisions);
    const key = lines.map((l) => `${l.kind}${l.at}`).join(",");
    if (key !== this.lastLogKey) {
      this.lastLogKey = key;
      this.log.innerHTML = lines.length === 0
        ? `<li class="t-empty">Say what you need, or use a button below.</li>`
        : lines.map((l) => this.line(l)).join("");
    }

    // talk
    const canTalk = c.talk && !!this.recog;
    this.talkBtn.setAttribute("aria-disabled", String(!canTalk));
    this.talkBtn.classList.toggle("listening", this.listening);
    this.talkBtn.setAttribute("aria-label", this.listening ? "Listening. Release to send" : "Hold to talk");
    if (!c.talk) { this.talkTitle.textContent = "Talk is paused"; this.talkSub.textContent = c.reason; }
    else if (this.listening) { this.talkTitle.textContent = "Listening"; this.talkSub.textContent = "Release Space to send."; }
    else if (!this.recog || this.voiceNote) { this.talkTitle.textContent = "Type to talk"; this.talkSub.textContent = this.voiceNote; }
    else { this.talkTitle.textContent = "Hold Space to talk"; this.talkSub.textContent = "Or hold this button. Replies are spoken."; }
    this.input.disabled = false;
    this.input.setAttribute("aria-disabled", String(!c.talk));
    this.form.classList.toggle("paused", !c.talk);

    // quick actions
    for (const b of this.quick.querySelectorAll<HTMLButtonElement>("button[data-quick]")) {
      const on = c.quick.has(b.dataset.quick as QuickId);
      b.setAttribute("aria-disabled", String(!on));
      if (on) b.removeAttribute("aria-describedby"); else b.setAttribute("aria-describedby", "quick-reason");
    }
    const reason = this.quick.querySelector(".quick-reason") as HTMLElement;
    reason.textContent = c.quick.size < QUICK.length ? c.reason + "." : "";
    reason.hidden = c.quick.size === QUICK.length;

    // planner switch
    const permissive = s.link.permissive;
    for (const b of this.planner.querySelectorAll<HTMLButtonElement>("button[data-mode]")) {
      const sel = (b.dataset.mode === "permissive") === permissive;
      b.setAttribute("aria-checked", String(sel));
      b.tabIndex = sel ? 0 : -1;
    }
    if (permissive) this.confirm.hidden = true;
  }

  private line(l: Line): string {
    if (l.kind === "chat") {
      const who = l.who === "you" ? "You" : l.who === "claude" ? "Claude" : "";
      return `<li class="t-${l.who}">${who ? `<strong>${who}</strong> ` : ""}${esc(l.text)}</li>`;
    }
    const w = describe(l.d);
    const v = l.d.verdict;
    const glyph = reinGlyph(48, v === "HOLD" ? "OK" : v, v === "OK" ? 1 : v === "HOLD" ? 0.5 : 0, v === "HOLD");
    // a refused result says what was asked, as on board 01 ("Refused  Bring it to your hand in 0.6 s")
    const text = w.chip === "Refused" ? actionWords(l.d.sent) : w.text;
    return `<li class="t-tool">${glyph}<strong class="tone-text-${w.tone}">${w.chip}</strong> ${esc(text)}</li>`;
  }
}

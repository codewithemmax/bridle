/* store.ts: the one TelemetryStore (context/4 section 6). Everything the browser knows comes
   from the host's WebSocket (D-41); components subscribe and draw, nothing else holds state.
   The browser never decides: the console state below only describes what the gate said. */

import { EMPTY_TABLE, type TableFrame } from "./console/objects";

export type { TableFrame };

export type Mode = "ARMED" | "HOLD" | "FAULT";

export interface StateFrame {
  tick: number;
  mode: Mode;
  j: [number, number, number, number];
  g: number;
  hb: number;
  jit: number;
  jmax: number;
  miss: number;
  ok: number;
  rej: number;
  last: string;
  frac: number;
  temp?: number;                       // S4 simulated sensors (D-62)
  dist?: number;
  zone?: [number, number, number, number] | null;
  sok?: [boolean, boolean];
}

export interface Decision {
  seq: number | null;
  verdict: "OK" | "REJ" | "TIMEOUT" | "DOWN" | "HOLD" | "FAULT";   // HOLD / FAULT: events (D-52)
  rule: string | null;
  sent: string;
  reply: string;
  asked: { j: number[]; t: number } | null;
  source: string;
  at: number; // browser time received (ms since epoch)
}

export interface Chat { who: "you" | "claude" | "system"; text: string; at: number; }
export interface Link { qnx: boolean; planner: "mock" | "claude" | "offline"; permissive: boolean; }

export type ConsoleState =
  | "connecting" | "ready" | "planning" | "moving" | "refused" | "held" | "fault" | "not_live" | "planner_offline";

export interface Derived {
  state: ConsoleState;
  rule: string | null;      // the rule behind refused / held / fault, if known
  permissive: boolean;      // the band, shown on top of any state
}

export const NOT_LIVE_MS = 1000;        // context/3 section 4
export const PLANNING_MAX_MS = 60_000;
const DECISIONS_KEEP = 50;
const CHAT_KEEP = 100;
const BOOT_KEEP = 50;

type Listener = () => void;

export class TelemetryStore {
  frame: StateFrame | null = null;
  frameAt = 0;                 // performance.now() of the last state frame
  everLive = false;
  socketOpen = false;
  decisions: Decision[] = [];  // newest first
  chats: Chat[] = [];
  boot: string[] = [];
  link: Link = { qnx: false, planner: "offline", permissive: false };
  table: TableFrame = EMPTY_TABLE;   // U-18: the host's held flag, target and object spots
  pendingSay = false;          // the browser asked; no answer from the planner yet
  private listeners = new Set<Listener>();
  private now: () => number;

  constructor(now: () => number = () => performance.now()) { this.now = now; }

  subscribe(fn: Listener): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  notify(): void { for (const fn of this.listeners) fn(); }

  /* ---------- reducers, one per WebSocket message type (context/2 section 4) ---------- */

  apply(msg: Record<string, unknown>): void {
    switch (msg.t) {
      case "state": {
        const { t: _t, ...rest } = msg;
        this.frame = rest as unknown as StateFrame;
        this.frameAt = this.now();
        this.everLive = true;
        break;
      }
      case "decision": {
        const { t: _t, ...rest } = msg;
        const at = typeof rest.at === "number" ? rest.at : Date.now();   // the host's time, if sent
        this.decisions.unshift({ ...(rest as unknown as Decision), at });
        this.decisions.length = Math.min(this.decisions.length, DECISIONS_KEEP);
        if ((rest as { source?: string }).source !== "operator") this.pendingSay = false;
        break;
      }
      case "chat": {
        const c = msg as unknown as Chat;
        this.chats.push({ who: c.who, text: c.text, at: typeof c.at === "number" ? c.at : Date.now() });
        if (this.chats.length > CHAT_KEEP) this.chats.splice(0, this.chats.length - CHAT_KEEP);
        if (c.who !== "you") this.pendingSay = false;
        break;
      }
      case "boot_reset":                 // paneld reconnected and will resend its boot lines
        this.boot = [];
        break;
      case "boot":
        this.boot.push(String(msg.line));
        if (this.boot.length > BOOT_KEEP) this.boot.splice(0, this.boot.length - BOOT_KEEP);
        break;
      case "objects":
        this.table = {
          held: typeof msg.held === "string" ? msg.held : null,
          target: typeof msg.target === "string" ? msg.target : null,
          spots: (msg.spots ?? {}) as TableFrame["spots"],
        };
        break;
      case "link":
        this.link = { qnx: !!msg.qnx, planner: msg.planner as Link["planner"], permissive: !!msg.permissive };
        break;
      default:
        return;
    }
    this.notify();
  }

  socket(open: boolean): void {
    this.socketOpen = open;
    this.notify();
  }

  markSay(): void {
    this.pendingSay = true;
    this.notify();
  }

  /* ---------- derived ---------- */

  frameAgeMs(): number | null {
    return this.frame ? this.now() - this.frameAt : null;
  }

  live(): boolean {
    const age = this.frameAgeMs();
    return this.socketOpen && age !== null && age < NOT_LIVE_MS;
  }

  /* Planning: this page just asked, or the newest "You" line (from any tab, or before a reload)
     has no answer from the planner at or after its time. Capped so a lost answer can't stick. */
  waitingOnPlanner(): boolean {
    if (this.pendingSay) return true;
    const you = [...this.chats].reverse().find((c) => c.who === "you");
    if (!you || this.now() - you.at > PLANNING_MAX_MS) return false;
    const answered = this.chats.some((c) => c.who !== "you" && c.at >= you.at) ||
      this.decisions.some((d) => d.source !== "operator" && d.source !== "event" && d.at >= you.at);
    return !answered;
  }

  derive(): Derived {
    const permissive = this.link.permissive;
    if (!this.live()) {
      return { state: this.everLive ? "not_live" : "connecting", rule: null, permissive };
    }
    const f = this.frame as StateFrame;
    const lastRule = ruleFromLast(f.last);
    if (f.mode === "FAULT") return { state: "fault", rule: lastRule, permissive };
    if (f.mode === "HOLD") return { state: "held", rule: lastRule, permissive };
    if (f.frac < 1) return { state: "moving", rule: null, permissive };
    // a tick-side stop (S4): the gate stopped a move by itself; no decision row carries it
    const tickStop = /^REJ:(R-HEAT-01|R-PROX-01):/.exec(f.last ?? "");
    if (tickStop) return { state: "refused", rule: tickStop[1], permissive };
    if (this.waitingOnPlanner()) return { state: "planning", rule: null, permissive };
    const newest = this.decisions.find((d) => d.source !== "operator");
    if (newest && newest.verdict === "REJ") return { state: "refused", rule: newest.rule, permissive };
    if (this.link.planner === "offline") return { state: "planner_offline", rule: null, permissive };
    return { state: "ready", rule: null, permissive };
  }
}

/* last= is "OK:-:44", "REJ:R-ZONE-02:44", "HOLD:R-WDG-01:0" or "FAULT:motor-lost:0". */
export function ruleFromLast(last: string | undefined): string | null {
  if (!last) return null;
  const parts = last.split(":");
  return parts.length >= 2 && parts[1] !== "-" ? parts[1] : null;
}

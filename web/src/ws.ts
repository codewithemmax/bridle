/* ws.ts: the browser's only link to the host app (D-41). Messages go into the store; the
   few things the browser can ask for go out. Stop and Resume reach the gate through paneld
   (the operator path); the planner never sees them. */
import type { TelemetryStore } from "./store";

const RETRY_MIN_MS = 500;
const RETRY_MAX_MS = 5000;
const LIVE_CHECK_MS = 200;

export type Outbound =
  | { t: "say"; text: string }
  | { t: "quick"; id: "bring_cup" | "put_back" | "rest" | "stop_move" }
  | { t: "estop" }
  | { t: "resume" }
  | { t: "planner"; mode: "normal" | "permissive" };

export class Link {
  private ws: WebSocket | null = null;
  private retry = RETRY_MIN_MS;
  private wasLive = false;
  private store: TelemetryStore;
  private url: string;

  constructor(store: TelemetryStore, url = defaultUrl()) {
    this.store = store;
    this.url = url;
  }

  start(): void {
    this.open();
    // Not live is about time passing with no frame, so check it on a timer too.
    setInterval(() => {
      const live = this.store.live();
      if (live !== this.wasLive) {
        this.wasLive = live;
        this.store.notify();
      }
    }, LIVE_CHECK_MS);
  }

  send(msg: Outbound): boolean {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return false;
    this.ws.send(JSON.stringify(msg));
    if (msg.t === "say") this.store.markSay();
    return true;
  }

  private open(): void {
    const ws = new WebSocket(this.url);
    this.ws = ws;
    ws.onopen = () => {
      this.retry = RETRY_MIN_MS;
      this.store.socket(true);
    };
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(String(ev.data));
        if (msg && typeof msg === "object") this.store.apply(msg);
      } catch {
        /* a malformed message is ignored; the next state frame corrects the view */
      }
    };
    ws.onclose = () => {
      this.store.socket(false);
      setTimeout(() => this.open(), this.retry);
      this.retry = Math.min(this.retry * 2, RETRY_MAX_MS);
    };
  }
}

function defaultUrl(): string {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${location.host}/ws`;
}

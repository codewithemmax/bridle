/* TopBar.ts: Bridle, the six screens, the QNX proof line, the state chip and Stop
   (context/3 section 5). Stop is never disabled and sends ESTOP on the operator path. */
import { copyFor } from "../copy/gateSentences";
import type { TelemetryStore } from "../store";
import { icon } from "./icons";
import { SCREENS, SCREEN_LABELS, type Screen } from "./keys";

export interface TopBarHandlers { stop(): void; go(screen: Screen): void; }

export class TopBar {
  readonly el: HTMLElement;
  private proof: HTMLElement;
  private tick: HTMLElement;
  private chip: HTMLElement;
  private tabs = new Map<Screen, HTMLAnchorElement>();
  private store: TelemetryStore;

  constructor(store: TelemetryStore, handlers: TopBarHandlers) {
    this.store = store;
    this.el = document.createElement("header");
    this.el.className = "topbar";
    this.el.setAttribute("role", "banner");

    const brand = document.createElement("div");
    brand.className = "brand";
    brand.textContent = "Bridle";

    const nav = document.createElement("nav");
    nav.className = "nav";
    nav.setAttribute("aria-label", "Screens");
    SCREENS.forEach((s, i) => {
      const a = document.createElement("a");
      a.href = `#${s}`;
      a.textContent = SCREEN_LABELS[s];
      a.setAttribute("aria-keyshortcuts", String(i + 1));
      a.addEventListener("click", (e) => { e.preventDefault(); handlers.go(s); });
      this.tabs.set(s, a);
      nav.append(a);
    });

    const proofBox = document.createElement("div");
    proofBox.className = "proof";
    this.proof = document.createElement("div");
    this.proof.className = "proof-line";
    this.tick = document.createElement("div");
    this.tick.className = "proof-tick";
    proofBox.append(this.proof, this.tick);

    this.chip = document.createElement("span");
    this.chip.className = "chip";
    this.chip.setAttribute("role", "status");

    const stop = document.createElement("button");
    stop.className = "stop";
    stop.type = "button";
    stop.setAttribute("aria-keyshortcuts", "Escape");
    stop.innerHTML = '<span class="stop-disc" aria-hidden="true"></span>' +
      '<span class="stop-words"><span class="stop-word">Stop</span><span class="stop-key">Esc key</span></span>';
    stop.addEventListener("click", () => handlers.stop());

    this.el.append(brand, nav, proofBox, this.chip, stop);
  }

  setScreen(screen: Screen): void {
    for (const [s, a] of this.tabs) {
      if (s === screen) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    }
  }

  render(): void {
    const { state, rule } = this.store.derive();
    const c = copyFor(state, rule);
    this.chip.className = `chip tone-${c.tone}`;
    this.chip.innerHTML = `${icon(c.icon, 18)}<span>${c.chip}</span>`;
    const f = this.store.frame;
    const live = this.store.live();
    this.proof.textContent = live ? "QNX 8.0 on QEMU x86_64 · armgate" : "QNX 8.0 on QEMU x86_64 · no live data";
    const age = this.store.frameAgeMs();
    this.tick.innerHTML = f
      ? `Tick <strong>${f.tick.toLocaleString("en-GB").replace(/,/g, " ")}</strong> · link ${Math.round(age ?? 0)} ms`
      : "Waiting for the first state frame";
  }
}

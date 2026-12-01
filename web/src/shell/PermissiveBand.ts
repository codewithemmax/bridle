/* PermissiveBand.ts: full-width band while the Permissive planner is on (context/3 section 4).
   Held tint + triangle + words; the one action is "Switch to Normal". */
import type { TelemetryStore } from "../store";
import { icon } from "./icons";

export class PermissiveBand {
  readonly el: HTMLElement;
  private store: TelemetryStore;
  private btn: HTMLButtonElement;

  constructor(store: TelemetryStore, switchToNormal: () => void) {
    this.store = store;
    this.el = document.createElement("div");
    this.el.className = "band tone-held";
    this.el.setAttribute("role", "alert");
    this.el.hidden = true;
    const words = document.createElement("span");
    words.innerHTML = `${icon("triangle", 20)}<strong>Permissive planner is on.</strong> The gate still checks every move.`;
    const btn = (this.btn = document.createElement("button"));
    btn.type = "button";
    btn.className = "btn";
    btn.textContent = "Switch to Normal";
    btn.addEventListener("click", switchToNormal);
    this.el.append(words, btn);
  }

  render(): void {
    const was = !this.el.hidden;
    this.el.hidden = !this.store.link.permissive;
    if (!was && !this.el.hidden) this.btn.focus();     // context/3 section 8: focus its one action
  }
}

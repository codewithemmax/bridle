/* Settings.ts: board 09, T-6.10 (D-73). Every control here changes this browser only; none
   of them reach the gate, the host app or limits.h. The safety limits are read-only and come
   from limits.h through tools/gen_web_data.py. About says only what is true today. */
import limits from "../generated/limits.json";
import { icon } from "../shell/icons";
import { settings, type Settings } from "../settings/settings";
import type { TelemetryStore } from "../store";

type Opt<K extends keyof Settings> = { v: Settings[K]; label: string; note?: string };
const TEXT: Opt<"text">[] = [{ v: "standard", label: "Standard" }, { v: "large", label: "Large" }, { v: "largest", label: "Largest" }];
const VOICE: Opt<"voice">[] = [
  { v: "hold", label: "Hold to talk", note: "Space or the big button" },
  { v: "tap", label: "Tap to start, tap to stop", note: "for a weaker grip" },
  { v: "switch", label: "One switch", note: "steps through the four quick actions" },
];
const SPOKEN: Opt<"spoken">[] = [{ v: "short", label: "Short" }, { v: "detailed", label: "Detailed" }];

const L = limits as Record<string, number>;
const PLACEHOLDER = "Placeholder · set in limits.h";
/* Rule IDs as in src/common/rules.h. The three sensor limits are placeholders (OQ-4). */
export const LIMIT_ROWS: { name: string; value: string; rule: string; placeholder?: boolean }[] = [
  { name: "Joint speed", value: `${L.LIM_VEL_MAX_DPS}°/s`, rule: "R-VEL-01" },
  { name: "Speed near you", value: `${L.LIM_VEL_NEAR_DPS}°/s`, rule: "R-ZONE-02" },
  { name: "Grip force", value: `${L.LIM_GRIP_MAX_N} N`, rule: "R-GRIP-01" },
  { name: "Commands per second", value: `${L.LIM_RATE_PER_S}`, rule: "R-RATE-01" },
  { name: "Planner heartbeat", value: `${L.LIM_HB_TIMEOUT_MS} ms`, rule: "R-WDG-01" },
  { name: "Tick deadline", value: `${L.LIM_TICK_DEADLINE_US / 1000} ms`, rule: "R-DL-01" },
  { name: "Highest temperature (simulated)", value: `${L.LIM_TEMP_MAX_C} °C`, rule: "R-HEAT-01", placeholder: true },
  { name: "Closest distance to you (simulated)", value: `${L.LIM_PROX_MIN_CM} cm`, rule: "R-PROX-01", placeholder: true },
  { name: "Sensor timeout", value: `${L.LIM_SNS_TIMEOUT_MS} ms`, rule: "R-SNS-01", placeholder: true },
];

/* Each line checked against the repo (D-73): u05 evidence for priorities, users and owners. */
export const ABOUT: [string, string][] = [
  ["Operating system", "QNX 8.0, running in QEMU on x86_64"],
  ["Safety gate", `armgate, FIFO priority 70, every ${L.LIM_TICK_US / 1000} ms`],
  ["Who may move the arm", "Only armgate can write /dev/motor. The planner process runs as uid 2003 and is refused by file permissions."],
  ["Planner", "Claude runs on the host. It reaches the gate only through aiproxy, which writes text lines to the /dev/arm resource manager."],
];
export const SIM_STATEMENT = "Simulation only: the arm, motors and sensors are simulated. Not a certified safety system.";

const SECTIONS: [string, string][] = [
  ["set-reading", "Reading and display"], ["set-voice", "Voice"], ["set-planner", "Planner"],
  ["set-limits", "Safety limits"], ["set-about", "About this system"],
];

function radios<K extends keyof Settings>(key: K, opts: Opt<K>[], labelId: string, cls: string): string {
  return `<div class="${cls}" role="radiogroup" aria-labelledby="${labelId}" data-key="${key}">` +
    opts.map((o) => `<button type="button" role="radio" data-v="${o.v}">` +
      (cls === "set-radios" ? `<span class="dot" aria-hidden="true"></span><strong>${o.label}</strong> <span class="note">· ${o.note}</span>` : o.label) +
      `</button>`).join("") + `</div>`;
}

export class SettingsScreen {
  readonly el: HTMLElement;
  private live: HTMLElement;
  private plannerNow: HTMLElement;
  private plannerWas: boolean | null = null;

  private store: TelemetryStore;

  constructor(store: TelemetryStore, openConsole: () => void) {
    this.store = store;
    this.el = document.createElement("div");
    this.el.className = "screen settings";
    const nav = SECTIONS.map(([id, t]) => `<li><a href="#${id}" data-to="${id}">${t}</a></li>`).join("");
    this.el.innerHTML = `
<nav class="set-nav" aria-label="Settings sections">
  <h1>Settings</h1>
  <ul>${nav}</ul>
  <p class="set-foot">Settings live in this browser. None of them reach the gate.</p>
</nav>
<div class="set-body">
  <p class="set-sim">${icon("triangle", 20)} ${SIM_STATEMENT}</p>
  <div class="set-cols">
    <div class="set-col">
      <section class="set-sec o1" aria-labelledby="set-reading">
        <h2 id="set-reading" tabindex="-1">Reading and display</h2>
        <h3 id="set-text-l">Text size</h3>
        ${radios("text", TEXT, "set-text-l", "segmented set-size")}
        <p class="hint">Large is 150%: the console becomes two columns. Largest is 200%: one column, with the arm first.</p>
        <h3 id="set-col-l">Colours</h3>
        <div class="set-cards" role="radiogroup" aria-labelledby="set-col-l" data-key="colours">
          <button type="button" role="radio" data-v="standard"><span class="swatch std" aria-hidden="true"></span>
            <span><strong>Standard</strong><span class="note">Warm ground, dark ink</span></span><span class="tick" aria-hidden="true">${icon("check", 20)}</span></button>
          <button type="button" role="radio" data-v="hc"><span class="swatch hc" aria-hidden="true"></span>
            <span><strong>High contrast</strong><span class="note">Black on white, thicker lines</span></span><span class="tick" aria-hidden="true">${icon("check", 20)}</span></button>
        </div>
        <p class="hint">Until you choose here, colours follow your system's contrast setting. <button type="button" class="linkish" data-system="colours">Use my system setting</button></p>
        <div class="set-row">
          <div><h3 id="set-motion-l">Reduce motion</h3>
            <p class="hint" id="set-motion-d">The arm jumps to each new position instead of gliding. The rein appears whole when the move ends.</p>
            <p class="hint"><button type="button" class="linkish" data-system="motion">Use my system setting</button></p></div>
          <button type="button" class="btn set-switch" role="switch" aria-labelledby="set-motion-l" aria-describedby="set-motion-d"><span class="knob" aria-hidden="true"></span><span class="sw-word"></span></button>
        </div>
      </section>
      <section class="set-sec o5" aria-labelledby="set-about">
        <h2 id="set-about" tabindex="-1">About this system</h2>
        <p class="hint">${SIM_STATEMENT}</p>
        <dl class="set-about">${ABOUT.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl>
      </section>
    </div>
    <div class="set-col">
      <section class="set-sec o2" aria-labelledby="set-voice">
        <h2 id="set-voice" tabindex="-1">Voice</h2>
        <h3 id="set-voice-l">How you start talking</h3>
        ${radios("voice", VOICE, "set-voice-l", "set-radios")}
        <p class="hint">Esc is always Stop, in every mode. One switch never runs an action by itself.</p>
        <div class="set-row">
          <div><h3 id="set-spoken-l">Spoken replies</h3>
            <p class="hint">"Too fast near you. Slowing down." Rule IDs are read only in detailed mode.</p></div>
          ${radios("spoken", SPOKEN, "set-spoken-l", "segmented")}
        </div>
      </section>
      <section class="set-sec o3" aria-labelledby="set-planner">
        <h2 id="set-planner" tabindex="-1">Planner</h2>
        <p>Permissive lets Claude follow unsafe requests so you can watch the gate refuse them. Turning it on asks you to confirm, and a band stays across the console until you turn it off.</p>
        <p class="set-planner-now"></p>
        <p><a href="#console" class="set-open">Open the console</a> to switch the planner.</p>
      </section>
      <section class="set-sec o4" aria-labelledby="set-limits">
        <h2 id="set-limits" tabindex="-1">Safety limits</h2>
        <p class="hint">Compiled into armgate from limits.h. Nothing on this screen can change them.</p>
        <table class="set-limits"><caption class="visually-hidden">Safety limits from limits.h</caption>
          <thead><tr><th scope="col">Limit</th><th scope="col">Value</th><th scope="col">Rule</th></tr></thead>
          <tbody>${LIMIT_ROWS.map((r) => `<tr><th scope="row">${r.name}${r.placeholder ? `<span class="note">${PLACEHOLDER}</span>` : ""}</th>` +
            `<td class="val">${r.value}</td><td class="mono">${r.rule}</td></tr>`).join("")}</tbody>
        </table>
      </section>
    </div>
  </div>
  <p class="visually-hidden" aria-live="polite" id="set-live"></p>
</div>`;
    this.live = this.el.querySelector("#set-live") as HTMLElement;
    this.plannerNow = this.el.querySelector(".set-planner-now") as HTMLElement;

    this.el.addEventListener("click", (e) => {
      const t = e.target as HTMLElement;
      const to = t.closest<HTMLAnchorElement>("a[data-to]");
      if (to) { e.preventDefault(); this.jump(to.dataset.to as string); return; }
      if (t.closest(".set-open")) { e.preventDefault(); openConsole(); return; }
      const r = t.closest<HTMLButtonElement>("[role=radio]");
      const g = r?.closest<HTMLElement>("[role=radiogroup]");
      if (r && g) { this.choose(g.dataset.key as keyof Settings, r.dataset.v as string, r); return; }
      if (t.closest(".set-switch")) {
        const on = !settings.effective().reduce;
        settings.set({ motion: on ? "reduce" : "full" });
        this.say(`Reduce motion ${on ? "on" : "off"}.`);
        return;
      }
      const sys = t.closest<HTMLButtonElement>("[data-system]");
      if (sys) {
        settings.set({ [sys.dataset.system as "colours" | "motion"]: "system" });
        this.say(`${sys.dataset.system === "colours" ? "Colours" : "Motion"} follow your system setting.`);
        (this.el.querySelector(sys.dataset.system === "colours" ? ".set-cards [aria-checked=true]" : ".set-switch") as HTMLElement | null)?.focus();
      }
    });
    // radio groups: arrow keys move and choose (roving tabindex)
    this.el.addEventListener("keydown", (e) => {
      const r = (e.target as HTMLElement).closest<HTMLButtonElement>("[role=radio]");
      const g = r?.closest<HTMLElement>("[role=radiogroup]");
      if (!r || !g) return;
      const d = ["ArrowRight", "ArrowDown"].includes(e.key) ? 1 : ["ArrowLeft", "ArrowUp"].includes(e.key) ? -1 : 0;
      if (!d) return;
      e.preventDefault();
      const all = [...g.querySelectorAll<HTMLButtonElement>("[role=radio]")];
      const next = all[(all.indexOf(r) + d + all.length) % all.length];
      this.choose(g.dataset.key as keyof Settings, next.dataset.v as string, next);
      next.focus();
    });
    settings.subscribe(() => this.sync());
    this.sync();
  }

  private choose(key: keyof Settings, v: string, b: HTMLElement): void {
    settings.set({ [key]: v } as Partial<Settings>);
    const label = b.querySelector("strong")?.textContent ?? b.textContent?.trim() ?? v;
    const name = { text: "Text size", colours: "Colours", voice: "Voice", spoken: "Spoken replies", motion: "Motion" }[key];
    this.say(`${name}: ${label}.`);
  }

  private say(t: string): void { this.live.textContent = t; }

  private jump(id: string): void {
    const h = this.el.querySelector<HTMLElement>(`#${id}`);
    h?.scrollIntoView({ block: "start", behavior: "auto" });
    h?.focus({ preventScroll: true });
    for (const a of this.el.querySelectorAll<HTMLAnchorElement>("a[data-to]")) {
      if (a.dataset.to === id) a.setAttribute("aria-current", "true"); else a.removeAttribute("aria-current");
    }
  }

  /* Reflect the stored settings; the colours card and the switch show what is in effect. */
  private sync(): void {
    const s = settings.get();
    const e = settings.effective();
    const cur: Record<string, string> = { text: s.text, colours: e.hc ? "hc" : "standard", voice: s.voice, spoken: s.spoken };
    for (const g of this.el.querySelectorAll<HTMLElement>("[role=radiogroup]")) {
      for (const b of g.querySelectorAll<HTMLButtonElement>("[role=radio]")) {
        const on = b.dataset.v === cur[g.dataset.key as string];
        b.setAttribute("aria-checked", String(on));
        b.tabIndex = on ? 0 : -1;
      }
    }
    const sw = this.el.querySelector(".set-switch") as HTMLElement;
    sw.setAttribute("aria-checked", String(e.reduce));
    (sw.querySelector(".sw-word") as HTMLElement).textContent = e.reduce ? "On" : "Off";
    (this.el.querySelector("[data-system=colours]") as HTMLElement).hidden = s.colours === "system";
    (this.el.querySelector("[data-system=motion]") as HTMLElement).hidden = s.motion === "system";
  }

  /* Called on every store change while Settings is open: only the planner line can change. */
  render(): void {
    const p = this.store.link.permissive;
    if (p === this.plannerWas) return;
    this.plannerWas = p;
    this.plannerNow.innerHTML = p
      ? `<strong class="tone-text-held">${icon("triangle", 20)} The planner is Permissive now.</strong>`
      : `<strong>${icon("check", 20)} The planner is Normal now.</strong>`;
  }

  show(): void { this.plannerWas = null; this.render(); this.sync(); }
  hide(): void { /* nothing to stop */ }
}

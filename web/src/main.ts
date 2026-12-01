/* main.ts: wires the store, the WebSocket link and the shell. Screens other than the
   console arrive in U-09 and U-10. */
import "./tokens.css";
import "./style.css";
import "./shell/shell.css";
import "./console/console.css";
import { TelemetryStore } from "./store";
import { Link } from "./ws";
import { TopBar } from "./shell/TopBar";
import { PermissiveBand } from "./shell/PermissiveBand";
import { keyAction, SCREEN_LABELS, type Screen } from "./shell/keys";
import { Scene } from "./console/Scene";
import { Decisions } from "./console/Decisions";
import { Gate } from "./console/Gate";
import { Conversation } from "./console/Conversation";

/* High contrast (D-54): follows prefers-contrast: more; ?theme=hc forces it for testing. */
const contrast = matchMedia("(prefers-contrast: more)");
function applyTheme(): void {
  const forced = new URLSearchParams(location.search).get("theme");
  const hc = forced === "hc" || (forced !== "standard" && contrast.matches);
  if (hc) document.documentElement.dataset.theme = "hc"; else delete document.documentElement.dataset.theme;
}
applyTheme();

const store = new TelemetryStore();
const link = new Link(store);

const stop = () => { link.send({ t: "estop" }); };
let screen: Screen = (location.hash.slice(1) as Screen) in SCREEN_LABELS ? (location.hash.slice(1) as Screen) : "console";

const top = new TopBar(store, { stop, go: (s) => show(s) });
const band = new PermissiveBand(store, () => link.send({ t: "planner", mode: "normal" }));
const main = document.createElement("main");
main.className = "page";
const scene = new Scene(store, {
  resume: () => { link.send({ t: "resume" }); },
  focusStop: () => { document.querySelector<HTMLButtonElement>(".topbar .stop")?.focus(); },
});
const consoleView = document.createElement("div");
consoleView.className = "console";
const sceneCol = document.createElement("div");
sceneCol.className = "scene-col";
const decisions = new Decisions(store);
const gate = new Gate(store);
sceneCol.append(scene.el, decisions.el);
const rail = document.createElement("aside");
rail.className = "rail";
rail.setAttribute("aria-label", "The gate and the conversation");
const conversation = new Conversation(store, (m) => link.send(m));
rail.append(gate.el, conversation.el);
consoleView.append(sceneCol, rail);

function show(s: Screen): void {
  screen = s;
  history.replaceState(null, "", `#${s}`);
  top.setScreen(s);
  main.innerHTML = "";
  if (s === "console") {
    main.append(consoleView);
  } else {
    const p = document.createElement("p");
    p.className = "screen-placeholder";
    p.textContent = `${SCREEN_LABELS[s]} arrives in a later unit.`;
    main.append(p);
  }
  render();
}

function render(): void {
  top.render();
  band.render();
  if (screen === "console") { scene.render(); decisions.render(); gate.render(); conversation.render(); }
}

/* Space is hold-to-talk on the console, unless focus is on a control Space already activates. */
function spaceIsTalk(e: KeyboardEvent): boolean {
  const t = e.target as HTMLElement | null;
  const busy = !!t && (["INPUT", "TEXTAREA", "BUTTON", "SELECT", "A"].includes(t.tagName) || t.isContentEditable);
  return e.key === " " && screen === "console" && !busy;
}
document.addEventListener("keyup", (e) => { if (spaceIsTalk(e)) { e.preventDefault(); conversation.stopTalk(); } });

document.addEventListener("keydown", (e) => {
  if (spaceIsTalk(e)) { e.preventDefault(); if (!e.repeat) conversation.startTalk(); return; }
  const t = e.target as HTMLElement | null;
  const typing = !!t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable);
  const a = keyAction(e.key, typing);
  if (!a) return;
  e.preventDefault();
  if (a.kind === "stop") stop();
  else show(a.screen);
});

document.querySelector("#app")?.append(top.el, band.el, main);
store.subscribe(render);
contrast.addEventListener("change", () => { applyTheme(); scene.recolour(); render(); });
show(screen);
link.start();

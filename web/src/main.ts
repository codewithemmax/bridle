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
import { Connect } from "./screens/Connect";
import { RedTeam } from "./screens/RedTeam";
import { Timing } from "./screens/Timing";
import "./screens/screens.css";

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
let screen: Screen = (location.hash.slice(1) as Screen) in SCREEN_LABELS ? (location.hash.slice(1) as Screen) : "connect";   // D-59: Connect first; it opens the console when all four checks pass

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

interface Page { el: HTMLElement; show(): Promise<void> | void; hide(): void; }
const connect = new Connect(store, () => show("console"));
const pages: Partial<Record<Screen, Page>> = {
  connect, "red-team": new RedTeam(() => show("console"), () => { link.send({ t: "resume" }); }), timing: new Timing(),
};
let bootSeen = -1;

function show(s: Screen): void {
  if (screen !== s) pages[screen]?.hide();
  screen = s;
  history.replaceState(null, "", `#${s}`);
  top.setScreen(s);
  main.innerHTML = "";
  const page = pages[s];
  if (s === "console") {
    main.append(consoleView);
  } else if (page) {
    main.append(page.el);
    void page.show();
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
  // Connect shows the boot log: re-render only when it grows, so focus is not lost each frame
  if (screen === "connect" && store.boot.length !== bootSeen) { bootSeen = store.boot.length; connect.render(); }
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

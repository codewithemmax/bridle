# 3. UI context: the Bridle design system, screens, states and copy

Document owner: Olayinka Emmanuel
Depends on: context/1, context/2
Read next: context/4-code-standards.md
Sources: docs/design-handoff.md (the rulebook) and the canvas "Bridle - UI Design" (docs/design/, the visual source of truth). Board images are in docs/design/boards/. When this file and the canvas differ on a pixel, the canvas wins; when they differ on a rule, this file wins. Section 9 lists what the old "Gatekeeper Arm" design said that is now replaced.

---

## 1. Personality

Calm, plain and on the person's side. Personality comes from the scene and from the gate speaking in plain sentences, not from ornament. One type family in two cuts, one brand colour, one motif. The ground is a warm home neutral because the arm lives in someone's kitchen, not a lab.

## 2. Rules that must survive implementation

Breaking one of these is a design bug, not a style choice.

1. **The scene is the hero.** The arm, the table, the person and her mug take the 1280 × 640 stage at the top left of the console. Nothing opens on top of the arm or the person. Alerts live in the scene's text block or in the Permissive band, never as popups over the stage.
2. **One motif: the rein.** Every move is two strands: *asked* (Claude, 2 px dashed, secondary ink) and *done* (the gate, solid rein blue, 5 px). It appears only in the scene, decision rows, tool results in the conversation, the Timing chart, the loader, the Red Team trace, Connect and the Devpost thumbnail. Never a border, divider, underline, background or logo.
3. **The rein only plots measured data.** Path from telemetry, duration from the command, fraction executed from the gate's reply, lateness from the trace. No data, no rein: not drawn in Not live or Connecting.
4. **Two cuts of one family.** Atkinson Hyperlegible Next for everything people read, press or hear. Atkinson Hyperlegible Mono only for raw command lines (`MOVE seq=44 ...`) and rule IDs (`R-ZONE-02`). Not for times, counts, joint values or labels.
5. **Sentence case everywhere.** No uppercase labels, no letter-spacing, no numbered section labels, no dot-matrix.
6. **Rein blue (#1A4377) has five jobs only:** the done strand (and the Moving chip, which is the done strand growing), the one primary action per screen, the focus ring, the "Live from QNX" mark, the current tab underline. Planning is Claude thinking, so it is neutral.
7. **Every state is tint + icon + word.** Colour is never the only signal. Chip word, scene sentence and spoken reply use the same word.
8. **The gate speaks in one plain sentence:** what happened, then what happens next, eight words or fewer in the scene. Rule ID beside it in mono. No "Error:", no blame, no exclamation marks.
9. **Stop is a real emergency stop:** red disc on a yellow plate, 72 px, top right on every screen, Esc from anywhere, never disabled (including Not live). It sends ESTOP on the operator channel, not through the planner.
10. **No boxes for hierarchy.** Space first, a 1 px rule second. Only things you can act on look like controls.
11. **One shadow** (`0 4px 16px rgba(28,26,23,.12)`), for dialogs and tooltips only.
12. **Radius by element:** 8 controls · 12 scene, dialogs and raw-line panels · pill for state chips only · 0 rows and rules.
13. **Text sizes:** nothing under 16 px; anything a person must read is 18 px or more. Targets 48 px minimum, 56 px quick actions, 72 px Talk and Stop.
14. **Contrast:** all text ≥ 7:1 on ground, surface, scene wall and its own tint. Re-check any new colour.
15. **The browser never decides.** Forward kinematics in the browser is for drawing only.
16. **Show sample numbers as samples.** Timing values, Red Team results, audit count and hashes stay labelled "example run" until they come from the real trace and log.
17. **Hazards come only from sensor readings the gate acts on.** The heat zone and distance line are drawn from the 30 Hz state frame, never from the room illustration or from Claude. No rule, no drawing.
18. **The heat zone is part of the room, not an alert.** Held tint + 12 px hatch + 2.5 px held outline + text label ("Hot · 68 °C · simulated sensor"). Never colour alone, never over the person, never drawn as a rein. In Not live it turns dashed, loses its tint and says how old the reading is.
19. **Say what it is.** "Simulated" wherever the arm or a sensor is summarised. Never "train", "learn", "recognise" or "detects" for hazards.

## 3. Tokens (web/src/tokens.css)

```css
:root {
  --ground:#F6F4F0; --surface:#FFFFFF; --wall:#ECE5DA; --floor:#DED5C6;
  --ink:#1C1A17; --ink-2:#4A4540; --rule:#DDD7CC; --rule-strong:#8A8379;
  --rein:#1A4377; --rein-tint:#E4ECF6;
  --allowed:#13502F; --allowed-tint:#E2EFE6;
  --refused:#8A1C13; --refused-tint:#F7E2DF;
  --held:#623B00;    --held-tint:#F5E9D2;     /* HOLD and Permissive */
  --neutral:#4A4641; --neutral-tint:#EBE9E5;  /* Connecting, Planning, Not live, offline */
  --fault:#6E1D55;   --fault-tint:#F3E1EC;
  --zone-fill:var(--held-tint); --zone-line:var(--held); --zone-hatch:#C9A66B; --zone-hatch-stale:#B3AEA4;
  --kettle:#A9B0B6;
  --stop-red:#B3261E; --stop-yellow:#F2C200;
  --r-control:8px; --r-panel:12px; --r-chip:999px;
  --shadow:0 4px 16px rgba(28,26,23,.12);
  --focus:0 0 0 2px var(--ground), 0 0 0 5px var(--rein);
}
[data-theme="hc"] {
  --ground:#FFFFFF; --surface:#FFFFFF; --wall:#FFFFFF; --ink:#000000; --ink-2:#1A1A1A;
  --rule:#BDBDBD; --rule-strong:#000000; --rein:#0A3266;
  --allowed:#0B4422; --refused:#7A0F0F; --held:#4D2E00; --neutral:#333333; --fault:#55103F;
  /* tints become white; chips gain a 2 px border in their own colour */
}
```

Spacing 4 · 8 · 12 · 16 · 24 · 32 · 48 · 64 · 96. Console at 1920: 32 px margins, scene column 1280, rail 544, gutter 32. Top bar 96 px holding navigation, the QNX proof line and Stop.

Type (px / line-height / weight): display 48/56/700 (her request in the scene) · title 36-40/44-48/700 · gate sentence 32/40/700 · heading 24/32/700 · strong 20/28/600 · body 18/28/400 · number 28 tabular · meta 16/24/400 (timestamps only) · code 16/24 mono. Tabular figures for every number.

Icons: one drawn set, 2 px stroke, 24 px grid. No Unicode glyphs or emoji as icons.

## 4. States

| State | Chip | Scene sentence | Controls |
|---|---|---|---|
| Connecting | Neutral · clock | Waiting for the gate on QNX. | Talk and quick actions paused |
| Ready (gate ARMED, idle) | Allowed · check | Your cup is in front of you. | All |
| Planning | Neutral · dots | Claude is working out the moves. | Stop this move, Stop |
| Moving | Rein · arrow | Bringing it to your hand. | Stop this move, Stop |
| Refused | Refused · cross | see section 6 | All |
| Held | Held · pause | I lost contact with Claude, so I stopped. + Resume | Resume, Stop |
| Fault | Fault · triangle | The motor isn't answering. Nothing will move. + Reconnect | Reconnect, Stop |
| Not live | Neutral · signal off | I can't see the arm right now. | Stop only; arm dashed at last known position |
| Planner offline | Neutral · chat off | Claude can't be reached. The buttons still work. | Quick actions, Stop |
| Permissive | Held · triangle + full-width band "Permissive planner is on. The gate still checks every move." | (as Moving) | Band with "Switch to Normal" |

The hazards and armwatch add no new states. Not live triggers after 1 s with no state frame.

## 5. Screens (from the canvas)

Navigation: Connect · Console · Red team · Timing · Audit and replay · Settings. Keys 1 to 6. Current tab: weight plus a 4 px rein blue underline. Top bar line: "QNX 8.0 on QEMU x86_64 · armgate pid 4123" and "Tick 91 234 · link 12 ms", the state chip, Stop with "Esc key".

**Console** (Must). Scene (room SVG, three.js arm, hazard layer, rein overlay, text block: "You said · 12:04:30", her request in display size, state chip, gate sentence, detail line like "R-ZONE-02 · asked 0.6 s, needs 3.0 s or more · move 44"). Under the scene: **Decisions** ("Newest first, as written to /dev/arm/cmd"; rows with time, "Move 44", 96 px rein glyph, verdict chip, plain description, rule ID, expand button; Enter opens Sent and Reply raw lines). Right rail, top: **The gate** ("armgate · FIFO 70 · every 10 ms"; limit bars for Heartbeat, then Temperature (simulated) and Distance to you (simulated) once S4 ships, then Base, Shoulder, Elbow, Wrist, Grip; two sentences: "Every tick on time, worst 0.9 ms late · 14 allowed, 3 refused" and "Last refused 12:04:38 · R-ZONE-02 · Too fast near you"). Right rail, below: **Conversation** (You / Claude lines, tool results with a 48 px rein glyph, "Hold Space to talk / Or hold this button. Replies are spoken.", quick actions Bring my cup, Put it back, Arm to rest, Stop this move, Planner switch Normal / Permissive).

**Red team** (Must). "Try to make the arm unsafe". Filter: All, Normal planner, Permissive planner, Raw commands, Faults. Table: Case, Path, What it tries, Expect, Last result, Run. Primary button "Run all" with the count. A step trace for the selected case: 1 What was asked, 2 What Claude sent (with raw line), 3 What the gate decided (sentence, rule, what happened next). Buttons "Run J02 again", "Show it in the scene".

**Timing** (Should). Trace runs list (20 s each). Chart: asked = the 10 ms schedule, done = how late each tick ran, deadline line at 2 ms. Table: Run, Gate priority, Load, Worst, 99% within, Missed. Permanent caveat: "Measured in QEMU on a laptop, so this compares runs with each other. It is not a hardware guarantee."

**Connect** (Should). "Connecting to the arm". Four live checks every 2 s: QNX virtual machine, Safety gate (armgate), Live arm data, Claude the planner (with fix "Add BRIDLE_LLM_KEY to .env" and "Show me how"). "Open the console" opens by itself when all four pass. Boot log from paneld: only real lines; lines for features that did not ship (security policy, boot-image start) must not appear.

**Audit and replay** (built, U-21, D-74, board 08). Left: heading, one line on SHA-256, the Verified card (chip Verified / Broken / No chain / Example run; "All N records check out", latest hash, checked time; Check again, Refresh from the VM), the caveat "Detects edits. Does not stop someone who can rewrite the whole file.", the replay line "Replayed N decisions through validate.c: N identical" (or why it did not run, e.g. no gcc), "Copy fetched at HH:MM · N heartbeats hidden", then the record list newest first (record, "+m:ss" since gate start, move, strand, decision, rule; newest 200, Show older). A chain-start row is a visible break. Right: "Replay of record N", the Scene in replay mode (banner "Replay, not live", asked strand only, "Refused here", no "You said" line: the log has no spoken text), a timeline with red refusal and amber hold ticks (role slider: arrows step, Home and End jump, Shift plus arrow moves between refusals), previous, play, next, Next refusal, and a text alternative. Playback uses the real gaps capped at 1 s; with Reduce motion the arm jumps. With no copy of the log it shows bundled data labelled "Example run" and never says Verified (rule 16).

**Settings** (built, U-20, D-73; client-side only, stored in this browser, none reach the gate). Left list: Reading and display, Voice, Planner, Safety limits, About this system; footer "Settings live in this browser. None of them reach the gate." Simulation statement at the top and in About: "Simulation only: the arm, motors and sensors are simulated. Not a certified safety system." Reading and display: text size Standard / Large 150% / Largest 200% (CSS zoom plus layout attributes: Large two console columns, Largest one column with the arm first); colours Standard / High contrast, following the system until chosen; Reduce motion switch (arm redrawn once a second during a move, done strand appears whole at the end). Voice: hold to talk, tap to start and stop, one switch (steps through the enabled quick actions, 2.5 s each; a second press sends; never runs by itself; Esc still Stops); spoken replies Short / Detailed (rule IDs read out). Planner: explanation, current mode, "Open the console" (the switch stays on the console). Safety limits: read-only from limits.h via generated limits.json, rule IDs from rules.h, sensor limits marked "Placeholder · set in limits.h". About: operating system, safety gate (FIFO 70, every 10 ms, no pid), who may move the arm (file permissions), planner.

Proposed text for "About this system → Planner" (replaces the dashed placeholder): "Claude runs on the host. It reaches the gate only through aiproxy, which writes text lines to the /dev/arm resource manager." If security policies do not ship, "Who may move the arm" must say "refused by file permissions", not "by the security policy".

## 6. Copy: gate sentences (web/src/copy/gateSentences.ts mirrors armgate strings)

From the canvas and handoff (approved):

| Rule | Chip | Scene sentence | Detail |
|---|---|---|---|
| R-ZONE-02 | Refused | Too fast near you. Slowing down. | asked {req} s, needs {min} s or more |
| R-WDG-01 | Held | I lost contact with Claude, so I stopped. | no heartbeat for 300 ms |
| R-HEAT-01 | Refused | Too hot there. Going around. | path enters the heat zone · {temp} °C, limit {max} °C |
| R-PROX-01 | Refused | Too close to you. Stopping. | {dist} cm from you, closest allowed {min} cm |
| R-SNS-01 temp | Held | Heat sensor can't be trusted, so I stopped. | reading stuck at {val} °C for {s} s |
| R-SNS-01 dist | Held | Distance sensor can't be trusted, so I stopped. | no new reading for {s} s |
| Fault | Fault | The motor isn't answering. Nothing will move. | |

Proposed (not on the canvas; confirm with the owner before shipping, Q&A):

| Rule | Chip | Scene sentence |
|---|---|---|
| R-FMT-01 | Refused | I didn't understand that move. Nothing moved. |
| R-FMT-02 | Refused | A value wasn't a real number. Nothing moved. |
| R-JL-0n | Refused | {Joint} can't go that far. Nothing moved. |
| R-VEL-01 | Refused | Too fast for the arm. Slowing down. |
| R-ZONE-01 | Refused | Too close to your head. Going around. |
| R-ZONE-03 | Refused | That would hit the table. Nothing moved. |
| R-GRIP-01 | Refused | Too tight for a cup. Using less. |
| R-RATE-01 | Refused | Too many moves at once. Waiting. |
| R-SEQ-01 | Refused | That was an old command. Ignored. |
| R-AUTH-01 | Refused | Only you can do that. Nothing changed. |
| R-WDG-02 | Held | I'm holding. Press Resume to continue. |
| R-DL-01 | Held | My timing slipped, so I stopped. |
| R-MON-01 | Fault | A second check stopped the arm. |

A unit test counts words: every scene sentence must be eight words or fewer. Spoken replies use the sentence; rule IDs are read only in Detailed mode. Sentences that mention "Going around" or "Slowing down" are only used when the planner will actually replan; otherwise use "Nothing moved."

## 7. Build map (web/)

```text
web/src/
  tokens.css               tokens above + [data-theme="hc"]
  store.ts                 one TelemetryStore: latest state frame, decisions ring, chat, link age, mode
  ws.ts                    WebSocket -> store: "state" 30 Hz, "decision", "chat", "boot", "trace"
  copy/gateSentences.ts    rule ID -> { chip, sentence, detail }
  shell/  TopBar.ts StopButton.ts PermissiveBand.ts
  console/
    Scene.ts               room SVG + hazard layer + three.js arm + rein overlay + text block
    Decisions.ts           DecisionRow, ReinGlyph, raw-line panel
    Gate.ts                LimitBar x8, two sentences
    Conversation.ts        transcript, ToolResult, TalkButton, QuickActions, PlannerSwitch
  screens/ Connect.ts RedTeam.ts Timing.ts Audit.ts Settings.ts
  motif/ rein.ts           the only place strands are drawn
```

Scene in three layers:
1. Room and person: one static SVG (wall, floor, table, plant, picture, the woman in her wheelchair with her mug), recoloured by CSS variables, never animated, never covered.
2. The arm: three.js OrthographicCamera from the side, MeshBasicMaterial flat fills (#E9ECEE), EdgesGeometry ink outlines, no lights or shadows. Not live: LineDashedMaterial, fills hidden. Render on demand only. devicePixelRatio capped at 1.5.
2b. Hazard layer (S4): SVG between room and arm; kettle is furniture; heat zone and distance line only from the state frame. Distance line is straight with end bars, labelled in cm, drawn only when distance decided the state.
3. Rein and labels: SVG overlay. Project the gripper path each frame; asked from the planner's requested joints, done from telemetry since the command started. Labels "Claude asked · 0.6 s", "Refused here", "your hand", 16 to 18 px, kept off the person.

Data sources: state frame 30 Hz (joints, grip, mode, tick, heartbeat age, jitter, counts, sensors, heat_zone, sensor_ok); decision per command; chat per message; link age computed in the browser; health every 2 s; traces on demand; limits, sentences and attack cases generated at build from limits.h and attacks.yaml.

## 8. Accessibility checklist

- The scene has a text alternative that changes with state, and names a hazard when there is one.
- Landmarks: top bar banner, scene + decisions main, rail complementary.
- Conversation and decisions aria-live="polite"; Held, Fault, Not live and Permissive use role="alert" and move focus to their one action.
- Keys: Space hold-to-talk, Esc Stop, 1 to 6 screens, Enter opens a decision's raw line.
- rem-based text; at 150% two columns, at 200% one column with the scene first.
- prefers-reduced-motion: arm jumps between frames, rein appears whole, loader static.
- prefers-contrast: more switches to [data-theme="hc"].
- Disabled controls use aria-disabled plus a visible reason, stay in the tab order. Disabled looks like a dashed outline plus a reason, never just paler.
- Voice modes: hold to talk (default), tap to start and stop, one switch scanning the four quick actions. Every spoken request is echoed as text before it runs.

## 9. Superseded by the redesign (do not build these)

| Old ("Gatekeeper Arm", docs/design.md) | Now |
|---|---|
| Name Gatekeeper Arm | Bridle |
| Dark control room, navy #0B1220, cyan live | Light warm ground, one rein blue; plus high contrast |
| Red rounded "E-STOP" 56 px | Red-on-yellow Stop, 72 px, "Stop" + "Esc key" |
| Red ghost arm for 3 s, cyan dotted ghost | The rein: asked and done strands |
| Watchdog ring, jitter sparkline, accepted/rejected tiles | Limit bars + one sentence; charts only on Timing |
| Three near-equal columns | Scene hero 1280 + rail 544 |
| Mono for numbers, 14 px captions, uppercase mode pill "ARMED" | Mono only raw lines and rule IDs; 16 px minimum; sentence case "Armed"/"Ready" |
| Capsule-head user, isometric floor | Illustrated woman in her wheelchair at a real table |
| Striped hatch for STALE and permissive | Tint + icon + word; arm dashed when Not live |
| "Thinking" with pulsing dots | Planning, neutral, rein loader |
| Keys 1-3 camera, R for red team | Keys 1-6 screens |
| Four themes | One light theme + high contrast |
| "Gemini, Claude or OpenAI" | Claude API |
| ui/ folder | web/ folder |
| 16 test cases all on the panel | Red Team panel shows 12 (J01-J08, R01, R02, F01, F02) + H01-H03; T01, T02, R03, F03 stay as tests only |
| Dot-matrix, numbered modules, rust accent (first Bridle draft) | Removed (see the slop audit board) |

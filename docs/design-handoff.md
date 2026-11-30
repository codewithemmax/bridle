# Bridle — design handoff

Bridle is a simulated assistive robot arm controlled by voice. Claude proposes every move; a C safety gate on QNX 8.0 decides whether it happens. Two simulated sensors (temperature and distance to the person) feed the gate's fixed rules. This file is for the TypeScript + three.js build. The canvas “Bridle — UI Design” is the visual source of truth; this file is the rulebook.

Calm, plain and on the person’s side. Personality comes from the scene and from the gate speaking in plain sentences, not from ornament.

---

## Rules that must survive implementation

If a pull request breaks one of these, it is a design bug, not a style choice.

1. **The scene is the hero.** The arm, the table, the person and her mug take the 1280 × 640 stage at the top left of the console. Nothing opens on top of the arm or the person. Alerts live in the scene’s text block or in the Permissive band, never as popups over the stage.
2. **One motif: the rein.** Every move is drawn as two strands: *asked* (Claude, 2 px dashed, secondary ink) and *done* (the gate, solid rein blue). It appears only in the scene, decision rows, tool results in the conversation, the Timing chart, the loader, the Red Team trace, Connect and the Devpost thumbnail. It is never a border, divider, underline, background or logo.
3. **The rein only plots measured data.** Path from telemetry, duration from the command, fraction executed from the gate’s reply, lateness from the trace. No data, no rein: in STALE and Connecting it is not drawn.
4. **Two cuts of one family.** Atkinson Hyperlegible Next for everything people read, press or hear. Atkinson Hyperlegible Mono **only** for raw command lines (`MOVE seq=44 …`) and rule IDs (`R-ZONE-02`). Not for times, counts, joint values or labels.
5. **Sentence case everywhere.** No uppercase labels, no letter-spacing, no numbered section labels, no dot-matrix.
6. **Rein blue (#1A4377) has five jobs and no others:** the done strand (and the Moving chip, which is the done strand growing), the one primary action per screen (Hold to talk on the console), the focus ring, the “Live from QNX” mark, the current tab underline. Planning is Claude thinking, so it is neutral, not blue.
7. **Every state is tint + icon + word.** Colour is never the only signal. The chip word, the scene sentence and the spoken reply use the same word.
8. **The gate speaks in one plain sentence:** what happened, then what happens next, eight words or fewer in the scene (“Too fast near you. Slowing down.”). The rule ID sits beside it in mono. No “Error:”, no blame, no exclamation marks.
9. **Stop is a real emergency stop:** red disc on a yellow plate, 72 px, top right on every screen, Esc from anywhere, never disabled (including STALE). It sends ESTOP on the operator channel, not through the planner.
10. **No boxes for hierarchy.** Groups are separated by space first, a 1 px rule second. Only things you can act on look like controls.
11. **One shadow** (`0 4px 16px rgba(28,26,23,.12)`), for dialogs and tooltips only.
12. **Radius by element type:** 8 controls · 12 the scene, dialogs and raw-line panels · pill for state chips only · 0 rows and rules.
13. **Text sizes:** nothing under 16 px; anything a person must read is 18 px or more. Targets 48 px minimum, 56 px quick actions, 72 px Talk and Stop.
14. **Contrast:** all text ≥ 7:1 on ground, surface, scene wall and its own tint (values below). Re-check any new colour before merging.
15. **The browser never decides.** Forward kinematics in the browser is for drawing only. Every verdict comes from armgate.
16. **Show sample numbers as samples.** Timing values, Red Team results, the audit record count and hashes stay labelled “example run” until they come from your real trace and log.
17. **Hazards come only from sensor readings the gate acts on.** The heat zone and the distance line are drawn from the 30 Hz state frame, never from the room illustration or from Claude. If the gate has no rule for it, it is not drawn.
18. **The heat zone is part of the room, not an alert.** Held tint + 12 px hatch + 2.5 px held outline + a text label (“Hot · 68 °C · simulated sensor”). Never colour alone, never over the person, never drawn as a rein. In Not live it turns dashed, loses its tint and says how old the reading is.
19. **Say what it is.** “Simulated” wherever the arm or a sensor is summarised (sensor bar labels, Settings, Connect, Red Team, thumbnail). Never “train”, “learn”, “recognise” or “detects” for hazards: the gate reads numbers and applies fixed rules.

---

## Tokens

```css
:root {
  /* surfaces */
  --ground:#F6F4F0;      /* page: a home, not a lab */
  --surface:#FFFFFF;     /* selected rows, raw-line panels, dialogs */
  --wall:#ECE5DA;        /* inside the scene only */
  --floor:#DED5C6;
  /* ink */
  --ink:#1C1A17;         /* 15.8 on ground */
  --ink-2:#4A4540;       /* 8.6 on ground · asked strand */
  --rule:#DDD7CC;        /* decorative hairlines */
  --rule-strong:#8A8379; /* control outlines, 3.4 on ground */
  /* brand */
  --rein:#1A4377;        /* 9.0 on ground · white on it 9.9 */
  --rein-tint:#E4ECF6;
  /* states: text colour / tint (text on its tint ≥ 7.5) */
  --allowed:#13502F;  --allowed-tint:#E2EFE6;
  --refused:#8A1C13;  --refused-tint:#F7E2DF;
  --held:#623B00;     --held-tint:#F5E9D2;     /* HOLD and Permissive */
  --neutral:#4A4641;  --neutral-tint:#EBE9E5;  /* Connecting, Planning, Not live, offline */
  --fault:#6E1D55;    --fault-tint:#F3E1EC;
  /* heat zone (scene only): reuses held; hatch is decorative, never carries text */
  --zone-fill:var(--held-tint); --zone-line:var(--held); --zone-hatch:#C9A66B; --zone-hatch-stale:#B3AEA4;
  --kettle:#A9B0B6;
  /* stop only */
  --stop-red:#B3261E; --stop-yellow:#F2C200;   /* ink on yellow 10.3 */
  /* shape */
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

Spacing: 4 · 8 · 12 · 16 · 24 · 32 · 48 · 64 · 96. Console at 1920: 32 px margins, scene column 1280, rail 544, gutter 32.

Type scale (px / line-height / weight): display 48/56/700 (the request in the scene) · title 36–40/44–48/700 · gate sentence 32/40/700 · heading 24/32/700 · strong 20/28/600 · body 18/28/400 · meta 16/24/400 (timestamps only) · code 16/24 mono.

---

## States

| State | Chip | Scene sentence | Controls |
| --- | --- | --- | --- |
| Connecting | Neutral · clock | Waiting for the gate on QNX. | Talk and quick actions paused |
| Ready | Allowed · check | Your cup is in front of you. | All |
| Planning | Neutral · dots | Claude is working out the moves. | Stop this move, Stop |
| Moving | Rein · arrow | Bringing it to your hand. | Stop this move, Stop |
| Refused | Refused · cross | Too fast near you. Slowing down. (`R-ZONE-02`) · Too hot there. Going around. (`R-HEAT-01`) · Too close to you. Stopping. (`R-PROX-01`) | All |
| Held | Held · pause | I lost contact with Claude, so I stopped. (`R-WDG-01`) · Heat sensor can’t be trusted, so I stopped. (`R-SNS-01`, temperature) · Distance sensor can’t be trusted, so I stopped. (`R-SNS-01`, distance) + Resume | Resume, Stop |
| Fault | Fault · triangle | The motor isn’t answering. Nothing will move. + Reconnect | Reconnect, Stop |
| Not live | Neutral · signal off | I can’t see the arm right now. | Stop only; arm drawn dashed at last known position; heat zone and sensor bars dashed with the reading’s age |
| Planner offline | Neutral · chat off | Claude can’t be reached. The buttons still work. | Quick actions, Stop |
| Permissive | Held · triangle, plus full-width band | (as Moving) | Band with “Switch to Normal” |

The hazards add no states. Every new sentence is eight words or fewer (rule 8).

---

## Simulated hazards

Exactly two, both simulated, both read by armgate every 10 ms tick. No fire, smoke, water, sparks or corrosives.

| Rule | Reads | Fires when | State | Gate sentence | Raw reply (mono) |
| --- | --- | --- | --- | --- | --- |
| `R-HEAT-01` | temperature sensor at the kettle | a move’s path enters the heat zone, checked on every command **and every tick**, so a reading that crosses the limit mid-move stops the arm under the same rule | Refused | Too hot there. Going around. | `REJ seq=47 rule=R-HEAT-01 temp=68.0 max=50.0` |
| `R-ZONE-02` | distance to the person | a move near her is faster than the near-you speed (existing rule, now fed by the distance reading) | Refused | Too fast near you. Slowing down. | `REJ seq=44 rule=R-ZONE-02 req_t=600 min_t=3000 …` |
| `R-PROX-01` | distance to the person | the gripper gets closer than the closest-distance limit | Refused (arm stopped mid-move) | Too close to you. Stopping. | `REJ seq=48 rule=R-PROX-01 dist=9.0 min=10.0 at=2100` |
| `R-SNS-01` | either sensor’s sample counter and value | a reading stops updating, or stays bit-identical, for longer than the sensor timeout | Held | Heat sensor can’t be trusted, so I stopped. / Distance sensor can’t be trusted, so I stopped. | `mode=HOLD rule=R-SNS-01 sensor=temp val=21.0 unchanged_ms=520 timeout=500` |

- **Heat zone.** armgate computes the zone box when the reading is over the limit and sends it in the state frame; the browser draws exactly that box, beside the kettle and away from the person. Below the limit there is no zone. With a stuck reading there is no zone either (the gate does not trust the reading), only the label “Heat sensor stuck at 21 °C”.
- **Distance line.** A straight dimension line with end bars from the gripper to her, labelled in cm. Drawn only when distance decided the state (Too close, or a distance-sensor hold). Refused colour when under the limit, held and dashed when untrusted. It is never curved, so it is never mistaken for a rein.
- **Stuck readings.** The simulated sensors add a tiny jitter so a healthy reading never repeats exactly; the H02 fault injector freezes it. Without the jitter, a cold kettle would trip `R-SNS-01`.
- **Fails safe.** Any doubt about a sensor holds the arm. Resume is offered, and the gate checks the sensor again before it allows the next move.
- **Limits** (max temperature, closest distance to you, sensor timeout) live in `limits.h`. The values on the canvas (50 °C, 10 cm, 500 ms) are placeholders and are marked “Placeholder · set in limits.h” in Settings.

### copy/gateSentences.ts (new entries)

```ts
'R-HEAT-01': { chip: 'Refused', sentence: 'Too hot there. Going around.',
               detail: (d) => `path enters the heat zone · ${d.temp} °C, limit ${d.max} °C` },
'R-PROX-01': { chip: 'Refused', sentence: 'Too close to you. Stopping.',
               detail: (d) => `${d.dist} cm from you, closest allowed ${d.min} cm` },
'R-SNS-01':  { chip: 'Held',
               sentence: (d) => d.sensor === 'temp'
                 ? 'Heat sensor can’t be trusted, so I stopped.'
                 : 'Distance sensor can’t be trusted, so I stopped.',
               detail: (d) => d.sensor === 'temp'
                 ? `reading stuck at ${d.val} °C for ${d.unchanged_ms / 1000} s`
                 : `no new reading for ${d.age_ms / 1000} s` },
```

A unit test counts words: every `sentence` must be eight words or fewer.

---

## Build map (TypeScript)

```
web/src/
  tokens.css               the block above, plus [data-theme="hc"]
  store.ts                 one TelemetryStore: latest state frame, decisions ring,
                           chat, link age (computed), mode
  ws.ts                    WebSocket → store: "state" 30 Hz, "decision", "chat", "boot", "trace"
  copy/gateSentences.ts    rule ID → { chip word, sentence, detail } (mirrors armgate strings)
  shell/  TopBar.ts  StopButton.ts  PermissiveBand.ts
  console/
    Scene.ts               SVG room + person (static) · hazard layer · three.js arm canvas · rein overlay · text block
    Decisions.ts           DecisionRow, ReinGlyph, raw-line panel
    Gate.ts                LimitBar ×8 (heartbeat, Temperature (simulated), Distance to you (simulated), 5 joints), two sentences
    Conversation.ts        transcript, ToolResult (ReinGlyph 48 px), TalkButton, QuickActions, PlannerSwitch
  screens/ Connect.ts RedTeam.ts Timing.ts Audit.ts Settings.ts
  motif/ rein.ts           draws both strands from data; the only place strands are made
```

### The scene, in three layers

1. **Room and person**: one static SVG (wall, floor, table, plant, picture, the woman in her wheelchair). Drawn once, recoloured by the theme’s CSS variables. She is never animated and never changes with state, except that nothing ever covers her.
2. **The arm**: three.js with an `OrthographicCamera` facing the side view used on the canvas, `MeshBasicMaterial` flat fills (light grey metal #E9ECEE), `EdgesGeometry` line outlines in ink. No lights, shadows or post-processing. In STALE switch to `LineDashedMaterial` and hide the fills. Render on demand (new frame or resize only), `devicePixelRatio` capped at 1.5 for the Core i3.
2b. **The hazard layer**: SVG, between the room and the arm. The kettle is static room furniture; the heat zone and the distance line come only from the state frame (rule 17). Zone at the kettle, outline 2.5 px, radius 12, hatch at 45° every 12 px. Its label sits under the table edge, 18 px bold held, second line 16 px.
3. **The rein and labels**: an SVG overlay. Project the gripper path to screen space each frame; draw *asked* from the planner’s requested joints and *done* from the telemetry history since the command started. Labels (“Claude asked · 0.6 s”, “Refused here”, “your hand”) are text in the overlay, 16–18 px, kept off the person.

### Live vs static

| Data | Source | Rate |
| --- | --- | --- |
| Joints, grip, mode, tick, heartbeat age, jitter, counts | `/dev/arm/state` → paneld → ws `state` | 30 Hz |
| Simulated sensors: `temp_c`, `temp_seq`, `temp_age_ms`, `dist_cm`, `dist_seq`, `dist_age_ms`, `heat_zone` (box or null, from armgate), `sensor_ok` per sensor | same `state` frame | 30 Hz |
| Decisions, raw line + reply, requested pose | ws `decision` | per command |
| Transcript, tool calls, planner status | ws `chat` | per message |
| Link age, Not live | browser, from last frame time (> 1 s) | every frame |
| Start-up checks, boot log | `GET /api/health`, ws `boot` | every 2 s |
| Trace runs, chain check | `GET /api/traces`, `POST /api/verify` | on demand |
| Limits (incl. max temperature, closest distance, sensor timeout), rule sentences, attack cases (15, incl. H01–H03), room illustration, kettle | static, generated from `limits.h` and `attacks.yaml` at build | once |

---

## Accessibility checklist

- The scene’s text alternative names the hazard when there is one (“A kettle on the table, away from her, reads 68 °C and is marked as a hot zone.”). Sensor bars say over/under the limit in words, not only colour.
- Landmarks: top bar `banner`, scene + decisions `main`, rail `complementary`; the scene SVG has a text alternative that changes with state (“…The robot arm holds her mug. Too fast near you. Slowing down.”).
- Conversation and decisions are `aria-live="polite"`; Held, Fault, Not live and Permissive use `role="alert"` and move focus to their one action.
- Keys: Space hold-to-talk, Esc Stop, 1–6 screens, Enter opens a decision’s raw line.
- Text scales with `rem`; at 150% the console becomes two columns, at 200% one column with the scene first.
- `prefers-reduced-motion`: the arm jumps between frames, the rein appears whole, the loader is static strands + text.
- `prefers-contrast: more` switches to `[data-theme="hc"]`.
- Disabled controls use `aria-disabled` plus a visible reason; never remove them from the tab order.

---

## Don’t

- Don’t add gauges, ring charts, sparklines or KPI tiles. If a number matters, write it in a sentence.
- Don’t colour anything rein blue that isn’t one of its five jobs.
- Don’t put the rein on a card edge, a progress bar or the logo.
- Don’t draw leader lines to joints; joint values live in the limit bars.
- Don’t use monospace for anything a person reads as words.
- Don’t replace the illustrated person with an avatar, an icon or a 3D mannequin.
- Don’t show a hazard the gate can’t act on.
- Don’t add hazards beyond heat and distance, and never fire, smoke, water, sparks or corrosives.

---

## Build order

Build in this order; stop wherever the deadline lands.

1. **Console**: scene (room, arm, rein, hazard layer), decisions, gate panel with all eight bars, conversation, talk, quick actions, Stop.
2. **Red team**: the fifteen cases, including H01–H03, and the step trace.
3. **Timing**: run list, rein chart, example-run table.
4. **Connect**: four checks and the boot log.
5. **Audit and replay** and **Settings** come last and can be cut. If Settings is cut, put the simulation statement (“Simulation only. Sensor values are idealised; real sensors add noise, delay and drift. Not a certified safety system.”) and the planner-to-gate sentence in the Devpost write-up and the README instead.

### Still to fill in

- About this system → Planner: one plain sentence naming how the planner reaches the gate (for example, QNX message passing through the `/dev/arm` resource manager). The canvas shows a dashed placeholder there; replace it and drop the dashed style.
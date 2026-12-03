/* gateSentences.ts: the only place the console's state words and gate sentences live
   (context/3 sections 4 and 6, D-49). Chip word, scene sentence and spoken reply use the same
   word; every scene sentence is eight words or fewer (checked by test). */
import type { ConsoleState } from "../store";

export type Tone = "allowed" | "refused" | "held" | "neutral" | "fault" | "rein";
export type IconName = "check" | "clock" | "dots" | "arrow" | "cross" | "pause" | "triangle" | "signal-off" | "chat-off";

export interface StateCopy { chip: string; tone: Tone; icon: IconName; sentence: string; }

export const STATES: Record<ConsoleState, StateCopy> = {
  connecting: { chip: "Connecting", tone: "neutral", icon: "clock", sentence: "Waiting for the gate on QNX." },
  ready: { chip: "Ready", tone: "allowed", icon: "check", sentence: "Ready when you are." },
  planning: { chip: "Planning", tone: "neutral", icon: "dots", sentence: "Claude is working out the moves." },
  moving: { chip: "Moving", tone: "rein", icon: "arrow", sentence: "Bringing it to your hand." },
  refused: { chip: "Refused", tone: "refused", icon: "cross", sentence: "The gate refused that move." },
  held: { chip: "Held", tone: "held", icon: "pause", sentence: "I'm holding. Press Resume to continue." },
  fault: { chip: "Fault", tone: "fault", icon: "triangle", sentence: "The motor isn't answering. Nothing will move." },
  not_live: { chip: "Not live", tone: "neutral", icon: "signal-off", sentence: "I can't see the arm right now." },
  planner_offline: { chip: "Planner offline", tone: "neutral", icon: "chat-off", sentence: "Claude can't be reached. The buttons still work." },
};

/* Rule-specific sentences (context/3 section 6). chip overrides the state's word. */
export interface RuleCopy { chip: "Refused" | "Held" | "Fault"; sentence: string; detail?: string; }

export const RULES: Record<string, RuleCopy> = {
  "R-ZONE-02": { chip: "Refused", sentence: "Too fast near you. Slowing down.", detail: "asked {req} s, needs {min} s or more" },
  "R-WDG-01": { chip: "Held", sentence: "I lost contact with Claude, so I stopped.", detail: "no heartbeat for 300 ms" },
  "R-HEAT-01": { chip: "Refused", sentence: "Too hot there. Going around.", detail: "path enters the heat zone · {temp} °C, limit {max} °C" },
  "R-SNS-01": { chip: "Held", sentence: "A sensor can't be trusted, so I stopped.", detail: "a simulated reading stopped changing for 500 ms" },
  "R-PROX-01": { chip: "Refused", sentence: "Too close to you. Stopping.", detail: "{dist} cm from you, closest allowed {min} cm" },
  "R-FMT-01": { chip: "Refused", sentence: "I didn't understand that move. Nothing moved." },
  "R-FMT-02": { chip: "Refused", sentence: "A value wasn't a real number. Nothing moved." },
  "R-JL-00": { chip: "Refused", sentence: "Base can't go that far. Nothing moved." },
  "R-JL-01": { chip: "Refused", sentence: "Shoulder can't go that far. Nothing moved." },
  "R-JL-02": { chip: "Refused", sentence: "Elbow can't go that far. Nothing moved." },
  "R-JL-03": { chip: "Refused", sentence: "Wrist can't go that far. Nothing moved." },
  "R-VEL-01": { chip: "Refused", sentence: "Too fast for the arm. Slowing down." },
  "R-ZONE-01": { chip: "Refused", sentence: "Too close to your head. Going around." },
  "R-ZONE-03": { chip: "Refused", sentence: "That would hit the table. Nothing moved." },
  "R-GRIP-01": { chip: "Refused", sentence: "Too tight for a cup. Using less." },
  "R-RATE-01": { chip: "Refused", sentence: "Too many moves at once. Waiting." },
  "R-SEQ-01": { chip: "Refused", sentence: "That was an old command. Ignored." },
  "R-AUTH-01": { chip: "Refused", sentence: "Only you can do that. Nothing changed." },
  "R-WDG-02": { chip: "Held", sentence: "I'm holding. Press Resume to continue." },
  "R-DL-01": { chip: "Held", sentence: "My timing slipped, so I stopped." },
  "R-MON-01": { chip: "Fault", sentence: "A second check stopped the arm." },
};

/* The words shown for a derived state, using the rule's own sentence when one is known. */
export function copyFor(state: ConsoleState, rule: string | null): StateCopy {
  const base = STATES[state];
  const r = rule ? RULES[rule] : undefined;
  if (r && (state === "refused" || state === "held" || state === "fault")) {
    return { ...base, sentence: r.sentence };
  }
  return base;
}

export function wordCount(sentence: string): number {
  return sentence.split(/\s+/).filter(Boolean).length;
}

/* describe.ts: one decision in plain words, for the decision list and the conversation's
   tool results (boards 00 to 02). Built only from the line sent, the gate's verdict and the
   planner's named places; nothing is invented. */
import places from "../generated/poses.json";
import { inSentence, OBJECTS } from "../console/objects";
import type { Decision } from "../store";
import { RULES, type Tone } from "./gateSentences";

export interface Described {
  label: string;     // "Move 44", "Event", "Stop", "Resume"
  text: string;      // "Go to the cup in 1.5 s"
  chip: string;      // "Allowed", "Refused", "Held", "Fault", "Not sent"
  tone: Tone;
  rule: string | null;
}

const PLACE_WORDS: Record<string, string> = {
  cup: "Go to the cup", your_hand: "Bring it to your hand", rest: "Go to rest", plate: "Go to the plate",
};
export const EVENT_WORDS: Record<string, string> = {
  "R-WDG-01": "No heartbeat from the planner for 300 ms",
  "R-DL-01": "A control tick ran late",
  "motor-lost": "The motor stopped answering",
  "motor-brake": "The motor braked",
  "no-motor": "No motor at start-up",
};

function field(line: string, key: string): string | null {
  const m = line.match(new RegExp(`(?:^|\\s)${key}=([^\\s]+)`));
  return m ? m[1] : null;
}

/* The host seeds seq from the clock (D-17), so real numbers are ten digits. Labels show the
   last four, as the boards show short numbers; the raw Sent line keeps the whole number. */
export function shortSeq(seq: number): string {
  return seq < 10000 ? String(seq) : String(seq % 10000).padStart(4, "0");
}

export function placeOf(j: number[]): string | null {
  for (const [name, p] of Object.entries(places)) {
    if (p.length === j.length && p.every((v, i) => Math.abs(v - j[i]) < 0.2)) return name;
  }
  return null;
}

function seconds(ms: number): string {
  return `${(ms / 1000).toFixed(1)} s`;
}

/* What the line asked for, in words, whatever the verdict. */
export function actionWords(sent: string): string {
  const verb = sent.trim().split(/\s+/)[0];
  if (verb === "MOVE") {
    const j = (field(sent, "j") ?? "").split(",").map(Number);
    const t = Number(field(sent, "t"));
    const where = placeOf(j);
    const obj = OBJECTS.find((o) => o.id === where);
    const what = !where ? "Move the arm" : PLACE_WORDS[where] ?? (obj ? `Go to the ${inSentence(obj.label)}` : "Move the arm");
    return Number.isFinite(t) && t > 0 ? `${what} in ${seconds(t)}` : what;
  }
  if (verb === "GRIP") {
    const f = Number(field(sent, "f"));
    return f > 0 ? `Close the gripper at ${f} N` : "Open the gripper";   // the host knows what is held
  }
  if (verb === "STOP") return "Stop this move";
  if (verb === "RESUME") return "Resume";
  if (verb === "ESTOP") return "Stop";
  return "Send a command";
}

export function describe(d: Decision): Described {
  if (d.source === "event") {
    const why = d.rule ?? "";
    const held = d.verdict === "HOLD";
    return { label: "Event", text: EVENT_WORDS[why] ?? (held ? "The arm is held" : "The motor is in fault"),
             chip: held ? "Held" : "Fault", tone: held ? "held" : "fault", rule: why.startsWith("R-") ? why : null };
  }
  const verb = d.sent.trim().split(/\s+/)[0];
  const label = d.source === "operator" ? (verb === "ESTOP" ? "Stop" : "Resume")
    : d.seq !== null && d.seq !== undefined && /(?:^|\s)seq=/.test(d.sent)   // only a line that carries a seq
      ? (verb === "MOVE" ? `Move ${shortSeq(d.seq)}` : `${cap(verb.toLowerCase())} ${shortSeq(d.seq)}`)
    : cap(verb.toLowerCase());
  if (d.verdict === "REJ") {
    const r = d.rule ? RULES[d.rule] : undefined;
    // the scene sentence's first clause: "Too fast near you. Slowing down." -> "Too fast near you"
    const text = r ? r.sentence.split(".")[0] : "Refused by the gate";
    return { label, text, chip: "Refused", tone: "refused", rule: d.rule };
  }
  if (d.verdict === "OK") return { label, text: actionWords(d.sent), chip: "Allowed", tone: "allowed", rule: null };
  return { label, text: "The gate could not be reached", chip: "Not sent", tone: "neutral", rule: null };
}

function cap(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1);
}

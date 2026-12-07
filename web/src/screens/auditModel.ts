/* auditModel.ts: the pure parts of the Audit and replay screen (U-21, D-74): rows, marks,
   next refusal, timing, the Verified card. Everything here comes from /api/audit, which reads
   a copy of gate.log. The chain is tamper-EVIDENT, not tamper-proof (see the caveat). */
import { describe, type Described } from "../copy/describe";
import { RULES } from "../copy/gateSentences";
import type { Decision } from "../store";

export interface AuditRow {
  n: number; kind: string; ms: number; path: string; verdict: string; rule: string; sent: string; reply: string;
  mode: string; j: number[] | null; seq: number | null; heartbeat: boolean; hash: string | null; status: string; why: string;
}
export interface AuditSummary {
  verified: boolean; first_break: number | null; breaks: { n: number; why: string }[]; markers: number[];
  records: number; checked: number; decisions: number; heartbeats: number; refused: number; plans: number;
  before_chain: number; latest_hash: string | null; anchored: boolean; note: string; first_ms: number; last_ms: number;
}
export interface AuditView {
  available: boolean; example?: boolean; fetched_at?: string | null; files?: string[];
  summary?: AuditSummary; rows?: AuditRow[]; older?: number;
}
export interface ReplayResult {
  available: boolean; reason?: string; replayed?: number; identical?: number; different?: number;
  plans_identical?: number; plans_different?: number; old_format?: number; at?: string;
}

export const CAVEAT = "Detects edits. Does not stop someone who can rewrite the whole file.";
export type Mark = "refusal" | "hold" | "fault" | "break";

export function markOf(r: AuditRow): Mark | null {
  if (r.kind === "chain-start") return "break";
  if (r.kind !== "decision" || r.verdict !== "REJ") return null;
  const chip = r.rule ? RULES[r.rule]?.chip : undefined;
  return chip === "Held" ? "hold" : chip === "Fault" ? "fault" : "refusal";
}

/* The gate's clock is milliseconds since armgate started, not wall-clock time. */
export function timeLabel(ms: number): string {
  const s = Math.floor(ms / 1000);
  return `+${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function field(line: string, key: string): string | null {
  const m = line.match(new RegExp(`(?:^|\\s)${key}=([^\\s]+)`));
  return m ? m[1] : null;
}

/* A log row as the console's Decision, so describe() and the rein glyph read it the same way. */
export function rowDecision(r: AuditRow): Decision {
  const j = (field(r.sent, "j") ?? "").split(",").map(Number);
  const t = Number(field(r.sent, "t"));
  const asked = r.sent.startsWith("MOVE") && j.length === 4 && j.every(Number.isFinite) && t > 0 ? { j, t } : null;
  const verdict = r.verdict === "OK" ? "OK" : "REJ";
  return { seq: r.seq, verdict, rule: r.rule || null, sent: r.sent, reply: r.reply, asked,
           source: r.path === "admin" ? "operator" : "planner", at: 0 };
}

export function describeRow(r: AuditRow): Described {
  if (r.kind === "chain-start") {
    return { label: "Break", text: "The chain starts again here", chip: "Break", tone: "neutral", rule: null };
  }
  const d = describe(rowDecision(r));
  const mark = markOf(r);
  if (mark === "hold") return { ...d, chip: "Held", tone: "held" };
  return d;
}

/* Index of the next (dir 1) or previous (-1) row with this mark; -1 when there is none. */
export function nextMark(rows: AuditRow[], from: number, mark: Mark, dir: 1 | -1 = 1): number {
  for (let i = from + dir; i >= 0 && i < rows.length; i += dir) if (markOf(rows[i]) === mark) return i;
  return -1;
}

export interface Tick { i: number; pct: number; mark: Mark; n: number; }
/* One tick per marked row, placed by position in the list (record gaps differ and the clock
   restarts with the gate, so time would mislead). */
export function timelineMarks(rows: AuditRow[]): Tick[] {
  const last = Math.max(1, rows.length - 1);
  const out: Tick[] = [];
  rows.forEach((r, i) => { const m = markOf(r); if (m) out.push({ i, pct: (i / last) * 100, mark: m, n: r.n }); });
  return out;
}

/* Real gap between two records, at most 1 s, for playback. */
export function gapMs(a: AuditRow, b: AuditRow): number {
  const g = b.ms - a.ms;
  return Number.isFinite(g) && g > 0 ? Math.min(1000, g) : 0;
}

export function shortHash(h: string): string { return `${h.slice(0, 4)} ${h.slice(4, 8)} … ${h.slice(-4)}`; }

export function hiddenNote(s: AuditSummary): string {
  return `${s.heartbeats.toLocaleString("en-GB")} heartbeats hidden` +
    (s.plans ? ` · ${s.plans.toLocaleString("en-GB")} dry runs counted apart` : "");
}

export interface Card { tone: "allowed" | "refused" | "neutral"; chip: string; title: string; line: string; }
export function verifiedCard(v: AuditView, checkedAt: string): Card {
  const s = v.summary;
  if (v.example || !s) {
    return { tone: "neutral", chip: "Example run", title: "Made-up records, not checked",
      line: "There is no copy of the gate's log yet. Press Refresh from the VM." };
  }
  if (s.first_break !== null) {
    return { tone: "refused", chip: "Broken", title: `Chain broken at record ${s.first_break}`,
      line: s.breaks[0]?.why ?? "A record does not match the one before it." };
  }
  if (!s.verified) {
    return { tone: "neutral", chip: "No chain", title: "These records come from before the chain",
      line: "Nothing to check: they carry no hash." };
  }
  const extra = s.markers.length ? ` · ${s.markers.length} restart break${s.markers.length > 1 ? "s" : ""} shown` : "";
  return { tone: "allowed", chip: "Verified", title: `All ${s.checked.toLocaleString("en-GB")} records check out`,
    line: `Latest hash ${s.latest_hash ? shortHash(s.latest_hash) : "none"} · checked ${checkedAt}${extra}` };
}

/* Bundled example for a screen with no copy of the log. Labelled "Example run" wherever it shows
   (context/3 rule 16); none of it is from the gate. */
const ex = (n: number, ms: number, sent: string, verdict: "OK" | "REJ", rule = "", j: number[] = [0, 0, 0, 0]): AuditRow => ({
  n, kind: "decision", ms, path: "cmd", verdict, rule, sent, reply: verdict === "OK" ? "OK" : `REJ rule=${rule}`,
  mode: "ARMED", j, seq: n, heartbeat: false, hash: null, status: "before_chain", why: "",
});
export const EXAMPLE: AuditView = {
  available: true, example: true, fetched_at: null, older: 0,
  rows: [
    ex(1, 12000, "MOVE seq=1 j=-10,48,-103,-35 t=2500", "OK"),
    ex(2, 15000, "GRIP seq=2 f=8", "OK"),
    ex(3, 18000, "MOVE seq=3 j=-10,48,-103,-35 t=600", "REJ", "R-ZONE-02"),
    ex(4, 24000, "MOVE seq=4 j=0,0,0,200 t=2000", "REJ", "R-JL-01"),
    ex(5, 31000, "MOVE seq=5 j=0,60,-100,-20 t=3000", "OK"),
    ex(6, 41000, "ESTOP", "OK"),
    ex(7, 52000, "MOVE seq=7 j=20,60,-100,-20 t=300", "REJ", "R-VEL-01"),
  ],
  summary: {
    verified: false, first_break: null, breaks: [], markers: [], records: 7, checked: 0, decisions: 7, heartbeats: 0,
    refused: 3, plans: 0, before_chain: 7, latest_hash: null, anchored: false, note: "", first_ms: 12000, last_ms: 52000,
  },
};

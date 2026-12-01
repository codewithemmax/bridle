/* rein.ts: the one motif and the only place strands are drawn (context/3 rules 2 and 3).
   asked = what Claude asked for (2 px dashed, secondary ink), projected from the requested
   joints along the gate's own 16 samples; done = what the arm did (solid rein blue, 5 px),
   built only from state frames since that command started. No data, no rein. */
import { samples, tip, toPx, type Joints, type P2 } from "../console/geometry";
import type { Decision, StateFrame } from "../store";

const MIN_STEP_PX = 1.5;
const PERSON_LEFT_PX = 880;   // her outstretched hand; labels end before it

export interface ReinState {
  key: string;            // identifies the command being drawn
  verdict: "OK" | "REJ";
  asked: P2[];            // projected request
  done: P2[];             // projected telemetry since the command started
  tAsked: number;         // ms the planner asked for
}

/* A new rein for a planner decision that carries a request; null if there is nothing to plot. */
export function startRein(d: Decision, from: Joints): ReinState | null {
  if (!d.asked || d.asked.j.length !== 4 || (d.verdict !== "OK" && d.verdict !== "REJ")) return null;
  const to = d.asked.j as Joints;
  return {
    key: `${d.seq}|${d.sent}`,
    verdict: d.verdict,
    asked: samples(from, to).map((j) => toPx(tip(j))),
    done: d.verdict === "OK" ? [toPx(tip(from))] : [],
    tAsked: d.asked.t,
  };
}

/* Grow the done strand from a state frame (only while the move is being executed). */
export function growRein(r: ReinState, f: StateFrame): void {
  if (r.verdict !== "OK") return;
  const p = toPx(tip(f.j));
  const last = r.done[r.done.length - 1];
  if (!last || Math.hypot(p.x - last.x, p.y - last.y) >= MIN_STEP_PX) r.done.push(p);
}

export function pathD(pts: P2[]): string {
  return pts.map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join("");
}

/* The scene overlay's SVG for a rein. Labels stay short and off the person. */
export function reinSvg(r: ReinState): string {
  const a = r.asked;
  const end = a[a.length - 1];
  const start = a[0];
  const askLabel = `Claude asked · ${(r.tAsked / 1000).toFixed(1)} s`;
  let out = `<path class="rein-asked" d="${pathD(a)}"/>`;
  if (r.verdict === "OK" && r.done.length > 1) out += `<path class="rein-done" d="${pathD(r.done)}"/>`;
  if (r.verdict === "REJ") {
    out += `<path class="rein-refused" d="M${start.x.toFixed(1)} ${(start.y - 18).toFixed(1)}V${(start.y + 18).toFixed(1)}"/>` +
      `<text class="rein-label refused" x="${(start.x + 10).toFixed(0)}" y="${(start.y - 22).toFixed(0)}">Refused here</text>`;
  }
  // Labels end to the left of the strand and above it, so they never sit on the person
  // (context/3 section 7); she is to the right of the arm.
  const minX = Math.min(...a.map((p) => p.x));
  const minY = Math.min(...a.map((p) => p.y));
  const lx = Math.max(Math.min(minX - 16, PERSON_LEFT_PX - 16), 220);
  out += `<text class="rein-label" text-anchor="end" x="${lx.toFixed(0)}" y="${Math.max(minY - 18, 120).toFixed(0)}">${askLabel}</text>`;
  return out;
}

/* Small rein glyph for decision rows (96 px) and tool results (48 px): asked dashed across
   the full width, done solid for the fraction the gate executed, marks for refused / held. */
export function reinGlyph(width: 96 | 48, verdict: string, frac: number, held = false): string {
  const h = width === 96 ? 16 : 12;
  const y1 = 4;
  const y2 = h - 3;
  const done = Math.max(0, Math.min(1, frac)) * (width - 4);
  let s = `<svg class="rein-glyph" width="${width}" height="${h}" viewBox="0 0 ${width} ${h}" aria-hidden="true">` +
    `<path class="rein-asked" d="M2 ${y1}H${width - 2}"/>`;
  if (verdict === "OK" && done > 0) s += `<path class="rein-done" d="M2 ${y2}H${(2 + done).toFixed(1)}"/>`;
  if (verdict === "REJ") s += `<path class="rein-refused" d="M3 1V${h - 1}"/>`;
  if (held) s += `<path class="rein-held" d="M${(2 + done).toFixed(1)} 1V${h - 1}"/>`;
  return s + "</svg>";
}

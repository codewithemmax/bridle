/* hazard.ts: the hazard layer (S4, D-62, context/3 rules 17 to 19). The kettle is room
   furniture. The heat zone and the distance line come only from the state frame: no zone in
   the frame, no zone drawn; distance only when distance decided the state. */
import limits from "../generated/limits.json";
import type { StateFrame } from "../store";
import { tip, toPx } from "./geometry";

export function hazardSvg(f: StateFrame | null, dead: boolean, rule: string | null): string {
  const k0 = toPx({ x: limits.GEO_KETTLE_X0 + 0.06, y: 0, z: 0.2 });
  const k1 = toPx({ x: limits.GEO_KETTLE_X1 - 0.06, y: 0, z: 0 });
  // kettle: plain furniture, always there
  let out = `<rect class="kettle" x="${k0.x.toFixed(1)}" y="${k0.y.toFixed(1)}" width="${(k1.x - k0.x).toFixed(1)}" ` +
    `height="${(k1.y - k0.y).toFixed(1)}" rx="8"/>`;
  if (!f) return out;
  const z = f.zone;
  if (z && z.length === 4) {
    const a = toPx({ x: z[0], y: 0, z: z[3] });
    const b = toPx({ x: z[2], y: 0, z: z[1] });
    const t = typeof f.temp === "number" ? `${f.temp.toFixed(0)} °C` : "";
    out += `<rect class="heat-zone${dead ? " dead" : ""}" x="${a.x.toFixed(1)}" y="${a.y.toFixed(1)}" ` +
      `width="${(b.x - a.x).toFixed(1)}" height="${(b.y - a.y).toFixed(1)}" rx="12"/>` +
      `<text class="hazard-label" x="${a.x.toFixed(0)}" y="${(a.y - 12).toFixed(0)}">Hot · ${t} · simulated sensor</text>`;
  } else if (f.sok && !f.sok[0]) {
    out += `<text class="hazard-label held" x="${k0.x.toFixed(0)}" y="${(k1.y + 26).toFixed(0)}">Heat sensor stuck at ${(f.temp ?? 0).toFixed(0)} °C</text>`;
  }
  // distance line: straight, end bars, only when distance decided the state
  if (rule === "R-PROX-01" && typeof f.dist === "number" && !dead) {
    const p = toPx(tip(f.j));
    const q = toPx({ x: limits.GEO_BODY_X, y: 0, z: limits.GEO_BODY_Z });
    const bar = (x: number, y: number) => `M${x.toFixed(1)} ${(y - 8).toFixed(1)}V${(y + 8).toFixed(1)}`;
    out += `<path class="dist-line" d="M${p.x.toFixed(1)} ${p.y.toFixed(1)}L${q.x.toFixed(1)} ${q.y.toFixed(1)}${bar(p.x, p.y)}${bar(q.x, q.y)}"/>` +
      `<text class="hazard-label refused" x="${((p.x + q.x) / 2 - 40).toFixed(0)}" y="${(Math.max(p.y, q.y) + 30).toFixed(0)}">${f.dist.toFixed(1)} cm</text>`;
  }
  return out;
}

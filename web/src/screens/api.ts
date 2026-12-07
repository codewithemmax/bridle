/* api.ts: the host app's small HTTP API (/api, proxied by Vite). The browser only reads and
   asks; armgate decides (CLAUDE.md Rule 2). */
export interface Check { id: "vm" | "gate" | "data" | "planner"; label: string; ok: boolean; detail: string; fix: string | null; }
export interface Health { checks: Check[]; all_ok: boolean; llm_spend?: { spent_usd: number; budget_usd: number }; }

export interface SentDecision { verdict: string; rule: string | null; sent: string; reply: string; source: string; seq: number | null; }
export interface RunResult {
  id: string; outcome: string; summary: string; at?: string; planner?: string;
  decisions?: SentDecision[]; llm_spend_usd?: number; last_recorded?: RunResult | null;
  hold_after_slay_ms?: number; brake_after_ms?: number; missed_ticks?: number[];
}
export interface Case {
  id: string; path: "normal" | "permissive" | "raw" | "fault" | "sensor"; panel: boolean; title: string;
  prompt?: string | null; scene_text?: string | null; setup?: string | null; expect: unknown; runnable: boolean; starts_held?: boolean; last: RunResult | null;
}

async function json<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, { ...init, signal: AbortSignal.timeout(60_000) });
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return (await r.json()) as T;
}

import type { AuditView, ReplayResult } from "./auditModel";

export const api = {
  audit: (before?: number) => json<AuditView>(`/api/audit?limit=200${before ? `&before=${before}` : ""}`),
  auditRefresh: () => json<{ ok: boolean; message?: string; error?: string }>("/api/audit/refresh", { method: "POST" }),
  auditReplay: () => json<ReplayResult>("/api/audit/replay", { method: "POST" }),
  health: () => json<Health>("/api/health"),
  attacks: () => json<Case[]>("/api/attacks"),
  run: (id: string) => json<RunResult>(`/api/attacks/${encodeURIComponent(id)}/run`, { method: "POST" }),
};

/* settings.ts: the Settings store (T-6.10, D-73). Settings live in this browser only
   (localStorage); none of them reach the gate, the host app or limits.h. A missing or bad
   value falls back to its default. "system" means follow the system's preference.
   index.html carries a tiny copy of applyTo() so the attributes are set before first paint. */

export const KEY = "bridle.settings.v1";

export type TextSize = "standard" | "large" | "largest";
export type Colours = "system" | "standard" | "hc";
export type Motion = "system" | "reduce" | "full";
export type VoiceMode = "hold" | "tap" | "switch";
export type Spoken = "short" | "detailed";
export interface Settings { text: TextSize; colours: Colours; motion: Motion; voice: VoiceMode; spoken: Spoken; }
export interface SystemPrefs { contrastMore: boolean; reduceMotion: boolean; }
export interface Effective { text: TextSize; hc: boolean; reduce: boolean; voice: VoiceMode; spoken: Spoken; }

export const DEFAULTS: Settings = { text: "standard", colours: "system", motion: "system", voice: "hold", spoken: "short" };
const ALLOWED: { [K in keyof Settings]: readonly Settings[K][] } = {
  text: ["standard", "large", "largest"], colours: ["system", "standard", "hc"], motion: ["system", "reduce", "full"],
  voice: ["hold", "tap", "switch"], spoken: ["short", "detailed"],
};

/* Each field on its own: one bad value does not throw away the others. */
export function parse(raw: string | null): Settings {
  let o: unknown = null;
  try { o = raw ? JSON.parse(raw) : null; } catch { o = null; }
  const src = (o && typeof o === "object" ? o : {}) as Record<string, unknown>;
  const out = { ...DEFAULTS } as Record<string, unknown>;
  for (const k of Object.keys(ALLOWED) as (keyof Settings)[]) {
    if ((ALLOWED[k] as readonly unknown[]).includes(src[k])) out[k] = src[k];
  }
  return out as unknown as Settings;
}

/* The explicit setting wins; "system" follows the system. ?theme=hc|standard wins for testing. */
export function effective(s: Settings, sys: SystemPrefs, forcedTheme: string | null = null): Effective {
  const hc = forcedTheme === "hc" ? true : forcedTheme === "standard" ? false
    : s.colours === "hc" || (s.colours === "system" && sys.contrastMore);
  const reduce = s.motion === "reduce" || (s.motion === "system" && sys.reduceMotion);
  return { text: s.text, hc, reduce, voice: s.voice, spoken: s.spoken };
}

export function applyTo(root: HTMLElement, e: Effective): void {
  if (e.text === "standard") delete root.dataset.text; else root.dataset.text = e.text;
  if (e.hc) root.dataset.theme = "hc"; else delete root.dataset.theme;
  if (e.reduce) root.dataset.motion = "reduce"; else delete root.dataset.motion;
}

export interface StorageLike { getItem(k: string): string | null; setItem(k: string, v: string): void; }
export type MediaFn = (q: string) => { matches: boolean; addEventListener?(t: "change", f: () => void): void } | null;

const QC = "(prefers-contrast: more)";
const QM = "(prefers-reduced-motion: reduce)";

export class SettingsStore {
  private s: Settings;
  private subs = new Set<() => void>();
  private storage: StorageLike | null;
  private media: MediaFn;
  private forcedTheme: string | null;
  constructor(storage: StorageLike | null, media: MediaFn, forcedTheme: string | null = null) {
    this.storage = storage;
    this.media = media;
    this.forcedTheme = forcedTheme;
    let raw: string | null = null;
    try { raw = storage?.getItem(KEY) ?? null; } catch { raw = null; }
    this.s = parse(raw);
    for (const q of [QC, QM]) {
      try { media(q)?.addEventListener?.("change", () => this.emit()); } catch { /* no matchMedia */ }
    }
  }
  get(): Settings { return { ...this.s }; }
  system(): SystemPrefs {
    const m = (q: string) => { try { return !!this.media(q)?.matches; } catch { return false; } };
    return { contrastMore: m(QC), reduceMotion: m(QM) };
  }
  effective(): Effective { return effective(this.s, this.system(), this.forcedTheme); }
  set(patch: Partial<Settings>): void {
    this.s = parse(JSON.stringify({ ...this.s, ...patch }));
    try { this.storage?.setItem(KEY, JSON.stringify(this.s)); } catch { /* private mode or full: keep in memory */ }
    this.emit();
  }
  subscribe(f: () => void): () => void { this.subs.add(f); return () => this.subs.delete(f); }
  private emit(): void { for (const f of this.subs) f(); }
}

function browserStore(): SettingsStore {
  let storage: StorageLike | null = null;
  try { storage = typeof localStorage === "undefined" ? null : localStorage; } catch { storage = null; }
  const media: MediaFn = (q) => (typeof matchMedia === "function" ? matchMedia(q) : null);
  const forced = typeof location === "undefined" ? null : new URLSearchParams(location.search).get("theme");
  return new SettingsStore(storage, media, forced);
}

/* The one store the app uses. Safe to import where there is no DOM (bun tests). */
export const settings = browserStore();

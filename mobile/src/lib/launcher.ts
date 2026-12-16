import { fold } from './search';

/**
 * Pinea's home screen, the part that needs no phone: which apps match what was typed, what Enter does with it, and
 * which apps are opened most. The Android side (the app list, opening one) is in launcherNative.ts.
 */

export interface LaunchApp {
  packageName: string;
  /** The launcher activity: an app can have more than one entry. */
  activity: string;
  label: string;
  /** A small PNG as a data URL; missing when Android gave none. */
  icon?: string;
}

/** How many times each entry was opened from the home screen, by appKey. */
export type Counts = Record<string, number>;

export type Decision = { kind: 'none' } | { kind: 'app'; app: LaunchApp } | { kind: 'pyn'; text: string };

export function appKey(app: Pick<LaunchApp, 'packageName' | 'activity'>): string {
  return `${app.packageName}/${app.activity}`;
}

const collator = new Intl.Collator('tr', { sensitivity: 'base', numeric: true });

/** Alphabetical, the Turkish way (Ç after C, İ after I). */
export function sortApps(apps: LaunchApp[]): LaunchApp[] {
  return [...apps].sort((a, b) => collator.compare(a.label, b.label) || a.packageName.localeCompare(b.packageName));
}

/** 3: the label starts with it, 2: a word of the label does, 1: it is somewhere in the label (or the package). */
function score(app: LaunchApp, query: string): number {
  const label = fold(app.label);
  if (label.startsWith(query)) return 3;
  if (label.split(/[\s\-_.]+/).some((word) => word.startsWith(query))) return 2;
  // The package name only from three letters on: every one of them has a 'c' or an 'a' in it.
  if (label.includes(query) || (query.length >= 3 && app.packageName.toLowerCase().includes(query))) return 1;
  return 0;
}

/** The apps that match the typed text, best first; Turkish letters and case do not matter. */
export function matchApps(apps: LaunchApp[], query: string): LaunchApp[] {
  const wanted = fold(query.trim());
  if (!wanted) return [];
  return sortApps(apps)
    .map((app) => ({ app, points: score(app, wanted) }))
    .filter((one) => one.points > 0)
    .sort((a, b) => b.points - a.points)
    .map((one) => one.app);
}

/**
 * What Enter does: one word that names an app opens it ("whats" opens WhatsApp); anything else is a question for Pyn,
 * unless it is exactly an app's name ("Google Haritalar").
 */
export function decide(query: string, apps: LaunchApp[]): Decision {
  const text = query.trim();
  if (!text) return { kind: 'none' };
  const hits = matchApps(apps, text);
  const exact = hits.find((app) => fold(app.label) === fold(text));
  if (exact) return { kind: 'app', app: exact };
  if (!/\s/.test(text) && hits.length) return { kind: 'app', app: hits[0] };
  return { kind: 'pyn', text };
}

/** One more opening of an entry; returns a new map. */
export function recordOpen(counts: Counts, app: LaunchApp): Counts {
  const key = appKey(app);
  return { ...counts, [key]: (counts[key] ?? 0) + 1 };
}

/** The entries opened most, still on the phone, most first; ties by name. */
export function favourites(apps: LaunchApp[], counts: Counts, size = 5): LaunchApp[] {
  return sortApps(apps)
    .filter((app) => (counts[appKey(app)] ?? 0) > 0)
    .sort((a, b) => (counts[appKey(b)] ?? 0) - (counts[appKey(a)] ?? 0))
    .slice(0, size);
}

/** Counts read back from storage; anything that is not a map of numbers is an empty start. */
export function parseCounts(text: string | null): Counts {
  if (!text) return {};
  try {
    const value: unknown = JSON.parse(text);
    if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
    const out: Counts = {};
    for (const [key, count] of Object.entries(value)) if (typeof count === 'number' && count > 0) out[key] = count;
    return out;
  } catch {
    return {};
  }
}

/** The home screen's greeting by the hour. */
export function greeting(now: Date): string {
  const hour = now.getHours();
  if (hour >= 5 && hour < 12) return 'Günaydın';
  if (hour >= 12 && hour < 18) return 'İyi günler';
  if (hour >= 18 && hour < 23) return 'İyi akşamlar';
  return 'İyi geceler';
}

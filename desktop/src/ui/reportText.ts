import { ISSUES_PAGE } from '@shared/api';

/** What a problem told from the settings holds (ReportProblem.tsx). */

/** "Windows 10.0", "Linux x86_64": the system as the browser part of the app names it, without what else it says. */
export function systemOf(agent: string): string {
  const said = agent.match(/\(([^)]*)\)/)?.[1] ?? '';
  const windows = said.match(/Windows NT ([\d.]+)/);
  if (windows) return `Windows ${windows[1]}`;
  const mac = said.match(/Mac OS X ([\d_.]+)/);
  if (mac) return `macOS ${mac[1].replaceAll('_', '.')}`;
  return said.includes('Linux') ? 'Linux' : 'bilinmiyor';
}

export function reportText(words: string, about: { app: string; engine: string | null; system: string; language: string }): string {
  return `${words.trim()}\n\n---\nCortex ${about.app} · motor ${about.engine ?? 'yok'} · ${about.system} · ${about.language}`.trimStart();
}

/** GitHub refuses an address of about 8,000 letters, and a Turkish one takes six in it. */
const LINK_MAX = 7_000;

/** The address of a report filled in. Too long for one, its words are cut and the versions kept; the whole is copied by hand. */
export function reportLink(words: string, body: string): string {
  const title = words.trim().split('\n')[0].slice(0, 80) || 'Sorun bildirimi';
  const start = `${ISSUES_PAGE}/new?title=${encodeURIComponent(title)}&body=`;
  const about = body.slice(body.lastIndexOf('---\n'));
  let said = [...body.slice(0, body.length - about.length)];
  const whole = () => `${start}${encodeURIComponent(said.join('') + about)}`;
  if (whole().length > LINK_MAX) {
    while (said.length && whole().length > LINK_MAX - 10) said = said.slice(0, Math.floor(said.length * 0.9));
    said = [...said, ...'…\n\n'];
  }
  return whole();
}

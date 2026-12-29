import { net, session } from 'electron';

/** The main process's own session, in memory only: no page is ever opened in it. */
const OWN = 'cortex-own-requests';

/**
 * A request through Chromium's network stack (Electron's session.fetch): it uses Windows' proxy settings (a PAC file, a
 * company proxy) and its certificate store, which Node's own fetch does not. On a company network GitHub's sign-in, the
 * Git download and the tools' packages failed with "GitHub'a ulaşılamadı" while the browser on the same machine reached
 * them (2026-11-05). Only once the app is ready, as every caller here is.
 *
 * In a session of its own. The window's (electron/main.ts, holdSession) cancels every request that leaves this computer,
 * and `net.fetch` goes through that one: from 1.0.56 to 1.0.77 the app blocked itself. Signing in to GitHub, installing
 * a tool or git, and a meeting's note by OpenCode, Gemini or Qwen all said "check your internet connection"; the unit
 * tests' Electron is a stand-in without that rule, so none of them saw it (26 December). e2e/smoke.mjs holds it now.
 */
export function netFetch(url: string, init?: RequestInit): Promise<Response> {
  // Not from Chromium's HTTP cache, which Node's fetch never had: GitHub answers `private, max-age=60`, and the repository
  // list read again a moment after "Yeni repo aç" came from the cache without the new one (the review of 1.0.56). Large
  // downloads (Git, tool packages) are not written to it either.
  // `cache` is Chromium's (seen in Electron 43); Node's RequestInit type does not name it.
  return session.fromPartition(OWN).fetch(url, { ...init, cache: 'no-store' } as Parameters<Electron.Session['fetch']>[1]);
}

/**
 * Where a request with a sign-in is sent on to, not followed; null when it is not sent on, or not answered. Electron takes
 * the Authorization header along to the address a redirect names, another company's or not (tried in Electron, 29
 * December), so a file behind a sign-in is asked for here first and then fetched from its address with netFetch, without it.
 */
export function whereTo(url: string, headers: Record<string, string>): Promise<string | null> {
  return new Promise((resolve) => {
    const request = net.request({ url, session: session.fromPartition(OWN), redirect: 'manual', cache: 'no-store' });
    const end = (to: string | null) => {
      clearTimeout(timer);
      resolve(to);
      request.abort();
    };
    const timer = setTimeout(() => end(null), 30_000);
    for (const [name, value] of Object.entries(headers)) request.setHeader(name, value);
    request.on('redirect', (_status, _method, to) => end(to));
    request.on('response', () => end(null));
    request.on('error', () => end(null));
    request.end();
  });
}

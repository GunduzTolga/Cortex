import { session } from 'electron';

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

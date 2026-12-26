import { BrowserWindow, ipcMain, session } from 'electron';
import path from 'node:path';
import { type Capture, MicLink, micMayAsk, micMayCheck, micUrlAllowed } from './micCapture';
import type { MeetingSound } from './meeting';
import type { CallMicrophone } from './voiceCall';
import { readSettings } from './settings';

/**
 * The window that records, never shown (micCapture.ts says why Cortex holds the microphone). It is made when the
 * helper first wants sound and closed a minute after it last did, so a machine with little memory does not keep a
 * page open for nothing; the wake listener keeps it while it listens. Where the person let the microphone listen
 * all the time it is made as the app starts (`startMicCapture`): the wake listener asks for sound within seconds,
 * and a window made only then, cold, took longer to send its first sound than the helper waited for it.
 *
 * It runs in a session of its own (PARTITION, kept in memory only): the app's session refuses every permission and
 * stays that way, and this one grants the microphone to this window and nothing else to anything.
 */
const PARTITION = 'cortex-mikrofon';
/** How long the window stays after the helper last wanted sound: the wake listener opens it again within seconds. */
const IDLE_CLOSE = 60_000;

/** What the window records: the microphone, and whether what the app plays is taken out of its sound (the voice call, mic/preload.ts). */
interface Recording {
  microphone: string | null;
  echo: boolean;
}

let win: BrowserWindow | null = null;
let ready = false;
let pending: Recording | null = null;
let idle: NodeJS.Timeout | null = null;
let link: MicLink | null = null;
let sessionHeld = false;
/**
 * Who wants the sound: the voice helper's link (the wake listener, a dictation) and the voice call
 * (services/voiceCall.ts). The window records while either does, from the microphone the last one asked for, and each
 * is given every piece.
 */
let linkWants: Recording | null = null;
let call: { sound: (samples: Float32Array) => void; trouble: (why: string) => void; named?: (name: string) => void } | null = null;
/** The name of the microphone it records from now, for one who asks after it was opened. */
let device = '';
/** A meeting being written down (services/meeting.ts): the microphone, and beside it what the computer plays. */
let meeting: { microphone: string | null; system: boolean; sound: Parameters<MeetingSound['start']>[1]; trouble: Parameters<MeetingSound['start']>[2] } | null = null;
/** What the window was last told to record; null while it records nothing. */
let recording: Recording | null = null;

function holdMicSession(): Electron.Session {
  const own = session.fromPartition(PARTITION, { cache: false });
  if (sessionHeld) return own;
  sessionHeld = true;
  const isOwn = (contents: Electron.WebContents | null) => !!contents && !!win && !win.isDestroyed() && contents === win.webContents;
  own.setPermissionRequestHandler((contents, permission, answer, details) =>
    answer(micMayAsk(permission, (details as Electron.MediaAccessPermissionRequest).mediaTypes, isOwn(contents), meeting?.system)),
  );
  // What the computer plays, and no picture of it: only to this window, and only while a meeting asks for it.
  own.setDisplayMediaRequestHandler((request, answer) => {
    const asks = !!win && !win.isDestroyed() && request.frame === win.webContents.mainFrame;
    answer(asks && meeting?.system && request.audioRequested && !request.videoRequested ? { audio: 'loopback' } : {});
  });
  own.setPermissionCheckHandler((contents, permission, _origin, details) => micMayCheck(permission, details.mediaType, isOwn(contents)));
  own.setDevicePermissionHandler(() => false);
  own.webRequest.onBeforeRequest((details, answer) => answer({ cancel: !micUrlAllowed(details.url) }));
  return own;
}

function make(): BrowserWindow {
  ready = false;
  const made = new BrowserWindow({
    show: false,
    width: 200,
    height: 100,
    skipTaskbar: true,
    title: 'Cortex',
    webPreferences: {
      session: holdMicSession(),
      preload: path.join(__dirname, 'mic-preload.cjs'),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      nodeIntegrationInWorker: false,
      webviewTag: false,
      webSecurity: true,
      allowRunningInsecureContent: false,
      // Hidden, its sound must not stop when Chromium slows pages nobody sees.
      backgroundThrottling: false,
    },
  });
  const contents = made.webContents;
  contents.setWindowOpenHandler(() => ({ action: 'deny' }));
  contents.on('will-navigate', (event) => event.preventDefault());
  contents.on('will-attach-webview', (event) => event.preventDefault());
  contents.on('render-process-gone', () => {
    // The page died: the helper is told, records itself for a while, and the next request makes a new window.
    link?.word({ hata: 'kayıt penceresi kapandı' });
    call?.trouble('kayıt penceresi kapandı');
    meeting?.trouble('me', 'kayıt penceresi kapandı');
    if (win === made) {
      win = null;
      recording = null;
    }
    if (!made.isDestroyed()) made.destroy();
  });
  made.on('closed', () => {
    if (win === made) win = null;
  });
  void made.loadFile(path.join(__dirname, 'mic.html'));
  return made;
}

const fromWindow = (event: Electron.IpcMainEvent) => !!win && !win.isDestroyed() && event.sender === win.webContents;

/** What the recording window says: registered once, when recording starts (a test loading this module registers nothing). */
let listening = false;
function listen(): void {
  if (listening) return;
  listening = true;
  ipcMain.on('mic:ready', (event) => {
    if (!fromWindow(event)) return;
    ready = true;
    if (pending) event.sender.send('mic:start', pending.microphone, pending.echo);
    pending = null;
    if (meeting?.system) event.sender.send('mic:system-start');
  });

  ipcMain.on('mic:sound', (event, data: unknown) => {
    if (!fromWindow(event)) return;
    const samples = data instanceof Float32Array ? data : data instanceof ArrayBuffer && data.byteLength % 4 === 0 ? new Float32Array(data) : null;
    if (!samples) return;
    link?.sound(samples);
    call?.sound(samples);
    meeting?.sound('me', samples);
  });

  ipcMain.on('mic:system-sound', (event, data: unknown) => {
    if (fromWindow(event) && data instanceof Float32Array) meeting?.sound('other', data);
  });

  ipcMain.on('mic:system-word', (event, word: unknown) => {
    if (!fromWindow(event) || !word || typeof word !== 'object') return;
    const { hata } = word as Record<string, unknown>;
    if (typeof hata === 'string' && hata) meeting?.trouble('other', hata.slice(0, 200));
  });

  ipcMain.on('mic:word', (event, word: unknown) => {
    if (!fromWindow(event) || !word || typeof word !== 'object') return;
    const { aygit, hata } = word as Record<string, unknown>;
    if (typeof aygit === 'string') {
      device = aygit.slice(0, 120);
      link?.word({ aygit: device });
      call?.named?.(device);
    }
    if (typeof hata === 'string' && hata) {
      link?.word({ hata: hata.slice(0, 200) });
      call?.trouble(hata.slice(0, 200));
      recording = null;
      meeting?.trouble('me', hata.slice(0, 200));
    }
  });
}

/** The window records `wanted`: made if it is not, told only if it records from another microphone, another way, or not at all. */
function record(wanted: Recording): void {
  if (idle) clearTimeout(idle);
  idle = null;
  if (!win || win.isDestroyed()) {
    win = make();
    recording = null;
  }
  if (recording?.microphone === wanted.microphone && recording.echo === wanted.echo) return;
  recording = wanted;
  if (ready) win.webContents.send('mic:start', wanted.microphone, wanted.echo);
  else pending = wanted;
}

/**
 * The window lets the microphone go, once nobody wants its sound; `now`, it is closed at once instead of a minute
 * after (the voice call ended: no wake listener waits on a warm window, and a hidden window left open is a window more).
 */
function release(now = false): void {
  if (call || meeting) return;
  if (linkWants) {
    // The helper goes on with the plain sound it was given before the call.
    record(linkWants);
    return;
  }
  pending = null;
  recording = null;
  if (now && !link?.wanted) {
    if (idle) clearTimeout(idle);
    idle = null;
    const closing = win;
    win = null;
    if (closing && !closing.isDestroyed()) closing.destroy();
    return;
  }
  if (win && !win.isDestroyed() && ready) win.webContents.send('mic:stop');
  closeWhenIdle();
}

const windowCapture: Capture = {
  start(microphone) {
    linkWants = { microphone, echo: false };
    // During a call it hears what the call does: the window records one way at a time.
    if (!call && !meeting) record(linkWants);
  },
  stop() {
    linkWants = null;
    release();
  },
};

/**
 * The voice call's microphone: the same window, on every platform (voice typing's wake listener is Windows only, the
 * call is not tied to it). Its sound goes to the call while it holds the microphone, to the helper too while it wants it.
 */
export const callMicrophone: CallMicrophone = {
  start(microphone, sound, trouble, echo, named) {
    listen();
    call = { sound, trouble, named };
    // Recording already, the same way: it says no name again.
    if (recording?.microphone === microphone && recording.echo === echo && device) named?.(device);
    record({ microphone, echo });
  },
  stop() {
    if (!call) return;
    call = null;
    release(true);
  },
};

/** A meeting's sound: the microphone as the wake listener takes it, plain, and what the computer plays. */
export const meetingSound: MeetingSound = {
  start({ microphone, system }, sound, trouble) {
    listen();
    const had = meeting?.system;
    meeting = { microphone, system, sound, trouble };
    record({ microphone, echo: false });
    if (win && !win.isDestroyed() && ready && system && !had) win.webContents.send('mic:system-start');
  },
  again(side) {
    if (!meeting) return;
    if (side === 'me') record({ microphone: meeting.microphone, echo: false });
    else if (meeting.system && win && !win.isDestroyed() && ready) win.webContents.send('mic:system-start');
  },
  stop() {
    if (!meeting) return;
    meeting = null;
    if (win && !win.isDestroyed() && ready) win.webContents.send('mic:system-stop');
    release(true);
  },
};

/** The window closed once the helper has not wanted sound for IDLE_CLOSE. */
function closeWhenIdle(): void {
  if (idle) clearTimeout(idle);
  idle = setTimeout(() => {
    idle = null;
    if (link?.wanted || call || meeting) return;
    const closing = win;
    win = null;
    if (closing && !closing.isDestroyed()) closing.destroy();
  }, IDLE_CLOSE);
  idle.unref?.();
}

/** Whether the recording window is made as the app starts: where the wake listener will ask for sound at once. */
export function madeAtStart(platform: NodeJS.Platform, wakeConsent: boolean): boolean {
  return platform === 'win32' && wakeConsent;
}

/** Whether a window is the hidden one that records: the app's own code looking for its window passes it by. */
export function isMicWindow(one: BrowserWindow): boolean {
  return one === win;
}

/** From the app's start until it quits; Windows only, where the listener is. */
export function startMicCapture(): void {
  if (process.platform !== 'win32' || link) return;
  listen();
  link = new MicLink(windowCapture);
  link.start();
  // Made now, its page loaded before sound is asked for; unused for a minute, it closes as any idle one does.
  if (madeAtStart(process.platform, readSettings().wakeConsent) && (!win || win.isDestroyed())) {
    win = make();
    closeWhenIdle();
  }
}

/** The app quits: the microphone let go at once, the helper takes it back when it next needs it. */
export function stopMicCapture(): void {
  link?.stop();
  link = null;
  linkWants = null;
  call = null;
  recording = null;
  if (idle) clearTimeout(idle);
  idle = null;
  const closing = win;
  win = null;
  if (closing && !closing.isDestroyed()) closing.destroy();
}

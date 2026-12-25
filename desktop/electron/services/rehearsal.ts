import { type ChildProcess, spawn } from 'node:child_process';
import { ASKED_AS, type RehearsalAsk, type RehearsalEvent, rehearsalEventOf } from '../../shared/rehearsal';
import { type CallLaunch, type CallMicrophone, END_WAIT, soundLine, stopReason, VoiceCallRefusal } from './voiceCall';

/**
 * "Sesi dene" (shared/rehearsal.ts): the vault engine's voice helper started for it (`beyin.py ses deneme`), given what
 * the hidden recording window hears (micWindow.ts) a line at a time as the voice call gives it, and what it writes read
 * back as events. The microphone is held as soon as the helper runs: that it is heard is the first thing shown, before
 * any model has loaded. Closing the helper's input ends it.
 */
export class Rehearsal {
  private child: ChildProcess | null = null;
  private out = '';
  private err = '';
  private recording = false;
  private over = false;

  constructor(
    private readonly launch: CallLaunch,
    private readonly microphone: CallMicrophone,
    private readonly tell: (event: RehearsalEvent) => void,
    private readonly english: () => boolean = () => false,
    private readonly run: typeof spawn = spawn,
  ) {}

  get running(): boolean {
    return this.child !== null && !this.over;
  }

  start(): void {
    if (this.child) return;
    const child = this.run(this.launch.command, this.launch.args, { cwd: this.launch.cwd, env: this.launch.env, stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true });
    this.child = child;
    child.stdout?.setEncoding('utf8');
    child.stderr?.setEncoding('utf8');
    child.stdout?.on('data', (data: string) => this.heard(data));
    child.stderr?.on('data', (data: string) => {
      this.err = (this.err + data).slice(-4_000);
    });
    child.stdin?.on('error', () => undefined); // the helper gone mid-write: its exit says so
    child.on('error', (err) => this.finish(err.message));
    child.on('exit', (code) => this.finish(code === 0 ? null : stopReason(this.err, this.english())));
  }

  ask(what: RehearsalAsk): void {
    if (this.running) this.write(`${JSON.stringify({ komut: ASKED_AS[what] })}\n`);
  }

  end(): void {
    const child = this.child;
    if (!child || this.over) return;
    this.write(`${JSON.stringify({ komut: 'kapat' })}\n`);
    child.stdin?.end();
    const timer = setTimeout(() => {
      if (child.exitCode === null && child.signalCode === null) child.kill();
    }, END_WAIT);
    timer.unref?.();
    this.finish(null);
  }

  private heard(data: string): void {
    this.out += data;
    let at: number;
    while ((at = this.out.indexOf('\n')) >= 0) {
      const line = this.out.slice(0, at).trim();
      this.out = this.out.slice(at + 1);
      if (!line.startsWith('{')) continue;
      let said: unknown;
      try {
        said = JSON.parse(line);
      } catch {
        continue;
      }
      const event = rehearsalEventOf(said);
      if (!event || this.over) continue;
      this.tell(event);
      if (event.type === 'loading') this.record((said as Record<string, unknown>).mikrofon);
    }
    if (this.out.length > 1 << 20) this.out = ''; // no line is that long: not the helper speaking
  }

  /** The microphone the voice setting names (null, the default), held until the end. */
  private record(named: unknown): void {
    if (this.recording) return;
    this.recording = true;
    this.microphone.start(
      typeof named === 'string' && named ? named : null,
      (samples) => {
        if (this.running) this.write(soundLine(samples));
      },
      (why) => this.tell({ type: 'trouble', message: why }),
      false,
      (name) => this.tell({ type: 'microphone', name }),
    );
  }

  private write(line: string): void {
    const input = this.child?.stdin;
    if (!input || input.destroyed || input.writableEnded) return;
    input.write(line);
  }

  private finish(message: string | null): void {
    if (this.over) return;
    this.over = true;
    if (this.recording) this.microphone.stop();
    this.recording = false;
    this.tell({ type: 'ended', message });
  }
}

let current: Rehearsal | null = null;

/** The one there is: a new one ends the one before, whose end is not told. */
export function startRehearsal(launch: CallLaunch | null, microphone: CallMicrophone, tell: (event: RehearsalEvent) => void, english: () => boolean): void {
  const before = current;
  current = null;
  before?.end();
  if (!launch) throw new VoiceCallRefusal('Trying the voice needs voice typing set up first (Settings → Voice typing).');
  const one: Rehearsal = new Rehearsal(
    launch,
    microphone,
    (event) => {
      if (current !== one) return;
      if (event.type === 'ended') current = null;
      tell(event);
    },
    english,
  );
  current = one;
  one.start();
}

export function askRehearsal(what: RehearsalAsk): void {
  current?.ask(what);
}

export function endRehearsal(): void {
  current?.end();
}

export function inRehearsal(): boolean {
  return current?.running === true;
}

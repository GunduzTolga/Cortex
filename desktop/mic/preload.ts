import { ipcRenderer } from 'electron';

/**
 * The hidden recording window's whole work (electron/services/micWindow.ts): the microphone opened when main says `mic:start`,
 * its sound at 16 kHz in 30 ms pieces to main (`mic:sound`), let go on `mic:stop`. The page itself (mic.html) has no
 * script; nothing crosses into it.
 *
 * Chromium's echo cancelling, noise suppression and gain are off: Whisper and the wake listener were tuned on the
 * microphone's plain sound, as the helper records it itself. A voice call that hears the person while Pyn speaks asks
 * for echo cancelling alone (`echo`): it takes what this app plays, in any of its windows, out of the sound, and
 * leaves the rest as it is. Measured in a virtual room with Pyn's voice as loud as the person's: Pyn at -24 dB without
 * it, -90 dB with it, the person's voice the same in both.
 *
 * A meeting being written down (services/meeting.ts) also asks for what the computer plays (`mic:system-start`): sent
 * the same way, apart from the microphone's (`mic:system-sound`). Sound only is asked for; no screen is looked at.
 */
const RATE = 16_000;
const FRAME = 480;

// Runs in the audio thread; made in memory, so the page needs no file of its own for it.
const TAP = `
class CortexTap extends AudioWorkletProcessor {
  process(inputs) {
    const channel = inputs[0] && inputs[0][0];
    if (channel && channel.length) this.port.postMessage(channel.slice(0));
    return true;
  }
}
registerProcessor('cortex-tap', CortexTap);
`;

interface Open {
  stream: MediaStream;
  context: AudioContext;
}

/** One source of sound, open or not, cut into pieces for main on a channel of its own. */
class Source {
  open: Open | null = null;
  // Each start a turn: a stop, or a newer start, while it was still being opened lets the older one go.
  turn = 0;
  private piece = new Float32Array(FRAME);
  private filled = 0;

  constructor(private readonly channel: 'mic:sound' | 'mic:system-sound') {}

  take(samples: Float32Array): void {
    let at = 0;
    while (at < samples.length) {
      const count = Math.min(FRAME - this.filled, samples.length - at);
      this.piece.set(samples.subarray(at, at + count), this.filled);
      this.filled += count;
      at += count;
      if (this.filled === FRAME) {
        ipcRenderer.send(this.channel, this.piece);
        this.piece = new Float32Array(FRAME);
        this.filled = 0;
      }
    }
  }

  close(): void {
    this.turn += 1;
    const open = this.open;
    this.open = null;
    this.filled = 0;
    if (!open) return;
    for (const track of open.stream.getTracks()) track.stop();
    void open.context.close().catch(() => undefined);
  }
}

const mic = new Source('mic:sound');
const system = new Source('mic:system-sound');

/** The microphone whose name holds the setting's words (as the helper picks one), else the system's default. */
async function deviceFor(microphone: string | null): Promise<string | undefined> {
  if (!microphone) return undefined;
  const want = microphone.toLocaleLowerCase('tr');
  const devices = await navigator.mediaDevices.enumerateDevices();
  return devices.find((device) => device.kind === 'audioinput' && device.label.toLocaleLowerCase('tr').includes(want))?.deviceId;
}

async function tap(context: AudioContext, source: MediaStreamAudioSourceNode, to: Source): Promise<void> {
  // Pulled by a stream that goes nowhere: nothing is played on the speakers.
  const sink = context.createMediaStreamDestination();
  try {
    const url = URL.createObjectURL(new Blob([TAP], { type: 'application/javascript' }));
    try {
      await context.audioWorklet.addModule(url);
    } finally {
      URL.revokeObjectURL(url);
    }
    const node = new AudioWorkletNode(context, 'cortex-tap', { numberOfInputs: 1, numberOfOutputs: 1, channelCount: 1 });
    node.port.onmessage = (event: MessageEvent<Float32Array>) => to.take(event.data);
    source.connect(node).connect(sink);
  } catch {
    // An audio worklet that would not load: the older processor node does the same on this thread.
    const node = context.createScriptProcessor(1024, 1, 1);
    node.onaudioprocess = (event) => to.take(new Float32Array(event.inputBuffer.getChannelData(0)));
    source.connect(node).connect(sink);
  }
}

async function start(microphone: string | null, echo: boolean): Promise<void> {
  mic.close();
  const mine = mic.turn;
  let stream: MediaStream | null = null;
  try {
    const deviceId = await deviceFor(microphone).catch(() => undefined);
    stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        ...(deviceId ? { deviceId: { exact: deviceId } } : {}),
        channelCount: 1,
        echoCancellation: echo,
        noiseSuppression: false,
        autoGainControl: false,
      },
      video: false,
    });
    if (mine !== mic.turn) {
      for (const track of stream.getTracks()) track.stop();
      return;
    }
    // Chromium turns the microphone's rate into the helper's.
    const context = new AudioContext({ sampleRate: RATE });
    mic.open = { stream, context };
    await tap(context, context.createMediaStreamSource(stream), mic);
    if (mine !== mic.turn) return;
    const track = stream.getAudioTracks()[0];
    // A microphone pulled out: said, and the helper records itself until the next start.
    track?.addEventListener('ended', () => {
      if (mine === mic.turn) ipcRenderer.send('mic:word', { hata: 'mikrofon çıkarıldı' });
    });
    ipcRenderer.send('mic:word', { aygit: track?.label ?? '' });
  } catch (err) {
    if (stream) for (const track of stream.getTracks()) track.stop();
    if (mine !== mic.turn) return;
    mic.close();
    const name = err instanceof Error ? `${err.name}: ${err.message}` : String(err);
    ipcRenderer.send('mic:word', { hata: name.slice(0, 200) });
  }
}

/** What the computer plays, given by main only while a meeting asks for it (micWindow.ts, setDisplayMediaRequestHandler). */
async function startSystem(): Promise<void> {
  system.close();
  const mine = system.turn;
  let stream: MediaStream | null = null;
  try {
    stream = await navigator.mediaDevices.getDisplayMedia({ video: false, audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
    if (mine !== system.turn) {
      for (const track of stream.getTracks()) track.stop();
      return;
    }
    const context = new AudioContext({ sampleRate: RATE });
    system.open = { stream, context };
    await tap(context, context.createMediaStreamSource(stream), system);
    if (mine !== system.turn) return;
    // The speaker it was heard from gone (a headset pulled out): said; the microphone goes on.
    stream.getAudioTracks()[0]?.addEventListener('ended', () => {
      if (mine === system.turn) ipcRenderer.send('mic:system-word', { hata: 'bilgisayarın sesi kesildi' });
    });
    ipcRenderer.send('mic:system-word', { acik: true });
  } catch (err) {
    if (stream) for (const track of stream.getTracks()) track.stop();
    if (mine !== system.turn) return;
    system.close();
    const name = err instanceof Error ? `${err.name}: ${err.message}` : String(err);
    ipcRenderer.send('mic:system-word', { hata: name.slice(0, 200) });
  }
}

ipcRenderer.on('mic:start', (_event, microphone: unknown, echo: unknown) => void start(typeof microphone === 'string' ? microphone : null, echo === true));
ipcRenderer.on('mic:stop', () => mic.close());
ipcRenderer.on('mic:system-start', () => void startSystem());
ipcRenderer.on('mic:system-stop', () => system.close());
// Another speaker or headset in the middle of a meeting: what is heard is the one Windows plays through now.
let changed: ReturnType<typeof setTimeout> | undefined;
navigator.mediaDevices.addEventListener('devicechange', () => {
  clearTimeout(changed);
  if (system.open) changed = setTimeout(() => system.open && void startSystem(), 1000);
});
ipcRenderer.send('mic:ready');

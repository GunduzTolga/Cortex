import { strict as assert } from 'node:assert';
import test from 'node:test';
import { GlbError, inlineGlbImages } from '../src/avatar/glb';
import { shapeKey } from '../src/avatar/face';
import { arkitOf, piecesOf, speakableText, timelineOf, timeOfChar, visemesAt } from '../src/avatar/visemes';

/** The karakter's lip-sync and model reading (src/avatar/): what can be held without a window or a GPU. */

test('a Turkish sentence is read letter by letter into mouth shapes', () => {
  const { cues } = timelineOf('Merhaba');
  assert.deepEqual(
    cues.map((cue) => cue.viseme),
    ['PP', 'E', 'RR', 'kk', 'aa', 'PP', 'aa'],
  );
  // Turkish letters, upper case included: "Işık" is I-SS-I-kk, "ŞÖĞÜT" CH-O-U-DD with ğ held on the ö.
  assert.deepEqual(timelineOf('Işık').cues.map((cue) => cue.viseme), ['I', 'CH', 'I', 'kk']);
  const sogut = timelineOf('söğüt').cues;
  assert.deepEqual(sogut.map((cue) => cue.viseme), ['SS', 'O', 'U', 'DD']);
  assert.ok(sogut[1].end - sogut[1].start > sogut[2].end - sogut[2].start, 'ğ lengthens the vowel before it');
});

test('the same shape twice is held once, and pauses come from punctuation, not from the end', () => {
  const anne = timelineOf('anne').cues;
  assert.deepEqual(anne.map((cue) => cue.viseme), ['aa', 'nn', 'E']);
  const two = timelineOf('Evet. Tamam.');
  assert.ok(two.cues.some((cue) => cue.viseme === 'sil'), 'a full stop is a pause');
  assert.notEqual(two.cues.at(-1)!.viseme, 'sil', 'no pause is kept at the end');
  assert.equal(two.duration, two.cues.at(-1)!.end);
});

test('a faster voice makes a shorter timeline', () => {
  const normal = timelineOf('Bugün hava çok güzel').duration;
  const fast = timelineOf('Bugün hava çok güzel', 'tr', 2).duration;
  assert.ok(Math.abs(fast - normal / 2) < 1);
});

test('English letter pairs are one sound', () => {
  assert.deepEqual(timelineOf('the shoe', 'en').cues.map((cue) => cue.viseme), ['TH', 'E', 'sil', 'CH', 'O', 'E']);
});

test("a voice's word boundary finds where that word starts in the timeline", () => {
  const timeline = timelineOf('bir iki üç');
  const second = timeOfChar(timeline, 4);
  const cue = timeline.cues.find((one) => one.char === 4)!;
  assert.equal(second, cue.start);
  assert.equal(timeOfChar(timeline, 999), timeline.duration);
});

test('the mouth holds a shape in full and blends at its edges', () => {
  const timeline = timelineOf('aaa ooo');
  const first = timeline.cues[0];
  assert.deepEqual(visemesAt(timeline, (first.start + first.end) / 2), { aa: 1 });
  assert.deepEqual(visemesAt(timeline, -500), {});
  assert.deepEqual(visemesAt(timeline, timeline.duration + 500), {});
  const edge = visemesAt(timeline, first.end);
  assert.ok((edge.aa ?? 0) > 0 && (edge.aa ?? 0) < 1);
});

test('visemes become ARKit shapes, each the strongest asked', () => {
  const shapes = arkitOf({ aa: 1, O: 0.5 });
  assert.equal(shapes.jawOpen, 0.55);
  assert.equal(shapes.mouthFunnel, 0.3);
  assert.deepEqual(arkitOf({ sil: 1 }), {});
});

test('an answer is read without its Markdown, code or addresses, and long ones are cut at a sentence', () => {
  assert.equal(speakableText('## Başlık\n- **Bir** şey `kod` [bağlantı](https://x.y)\n```js\nalert(1)\n```\n[[Not|Notum]] https://a.b'), 'Başlık Bir şey kod bağlantı Notum');
  const long = `${'Bu bir cümle. '.repeat(200)}`;
  const cut = speakableText(long, 100);
  assert.ok(cut.length <= 100 && cut.endsWith('.'));
  assert.deepEqual(piecesOf('Bir. İki! Üç?', 6), ['Bir.', 'İki!', 'Üç?']);
});

test("face shapes are matched across makers' names", () => {
  assert.equal(shapeKey('eyeBlinkLeft'), shapeKey('Eye_Blink_L'));
  assert.equal(shapeKey('blendShape1.jawOpen'), 'jawopen');
  assert.equal(shapeKey('viseme_aa'), 'visemeaa');
  assert.equal(shapeKey('A01_Brow_Inner_Up'), 'browinnerup');
});

/** A .glb with one 4-byte "picture" in its binary part. */
function glb(json: object, bin: Uint8Array): ArrayBuffer {
  const text = new TextEncoder().encode(JSON.stringify(json));
  const jsonLength = Math.ceil(text.length / 4) * 4;
  const binLength = Math.ceil(bin.length / 4) * 4;
  const out = new ArrayBuffer(20 + jsonLength + 8 + binLength);
  const view = new DataView(out);
  const bytes = new Uint8Array(out);
  view.setUint32(0, 0x46546c67, true);
  view.setUint32(4, 2, true);
  view.setUint32(8, out.byteLength, true);
  view.setUint32(12, jsonLength, true);
  view.setUint32(16, 0x4e4f534a, true);
  bytes.set(text, 20);
  bytes.fill(0x20, 20 + text.length, 20 + jsonLength);
  view.setUint32(20 + jsonLength, binLength, true);
  view.setUint32(24 + jsonLength, 0x004e4942, true);
  bytes.set(bin, 28 + jsonLength);
  return out;
}

function jsonOf(file: ArrayBuffer) {
  const view = new DataView(file);
  return JSON.parse(new TextDecoder().decode(new Uint8Array(file, 20, view.getUint32(12, true))));
}

test("a .glb's pictures are moved into its JSON as data: addresses, the rest kept", () => {
  const bin = new Uint8Array([1, 2, 3, 4, 9, 9, 9, 9]);
  const file = glb(
    {
      asset: { version: '2.0' },
      buffers: [{ byteLength: 8 }],
      bufferViews: [
        { buffer: 0, byteOffset: 0, byteLength: 4 },
        { buffer: 0, byteOffset: 4, byteLength: 4 },
      ],
      images: [{ bufferView: 0, mimeType: 'image/png' }],
    },
    bin,
  );
  const out = inlineGlbImages(file);
  const json = jsonOf(out);
  assert.equal(json.images[0].uri, `data:image/png;base64,${Buffer.from([1, 2, 3, 4]).toString('base64')}`);
  assert.equal(json.images[0].bufferView, undefined);
  const view = new DataView(out);
  assert.equal(view.getUint32(8, true), out.byteLength);
  assert.equal(view.getUint32(12, true) % 4, 0);
  const binAt = 20 + view.getUint32(12, true);
  assert.equal(view.getUint32(binAt + 4, true), 0x004e4942);
  assert.deepEqual([...new Uint8Array(out, binAt + 8, 8)], [...bin]);
});

test('a .glb with no pictures comes back as it was; a wrong, compressed or split file is refused', () => {
  const plain = glb({ asset: { version: '2.0' }, buffers: [{ byteLength: 4 }] }, new Uint8Array(4));
  assert.equal(inlineGlbImages(plain), plain);
  assert.throws(() => inlineGlbImages(new ArrayBuffer(40)), (error: unknown) => error instanceof GlbError && error.code === 'not-glb');
  const draco = glb({ asset: { version: '2.0' }, extensionsRequired: ['KHR_draco_mesh_compression'] }, new Uint8Array(4));
  assert.throws(() => inlineGlbImages(draco), (error: unknown) => error instanceof GlbError && error.code === 'compressed');
  const split = glb({ asset: { version: '2.0' }, buffers: [{ uri: 'scene.bin', byteLength: 4 }] }, new Uint8Array(4));
  assert.throws(() => inlineGlbImages(split), (error: unknown) => error instanceof GlbError && error.code === 'external');
});

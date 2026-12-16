/**
 * A .glb file made ready for the window: its pictures moved out of the binary part into the JSON
 * as data: addresses.
 *
 * three.js' loader opens a picture kept in a .glb through a blob: address, and the window's
 * content policy (index.html) allows pictures from the app's own files and data: addresses only.
 * Rather than open the policy to blob:, the pictures are handed over as data: addresses, which
 * the loader reads through an <img> (stage.ts sets it to). Nothing is fetched either way: the
 * file is read from the person's disk.
 */

const MAGIC = 0x46546c67; // "glTF"
const JSON_CHUNK = 0x4e4f534a; // "JSON"
const BIN_CHUNK = 0x004e4942; // "BIN\0"

export class GlbError extends Error {
  constructor(readonly code: 'not-glb' | 'compressed' | 'external', message: string) {
    super(message);
  }
}

interface GltfJson {
  images?: Array<{ uri?: string; bufferView?: number; mimeType?: string }>;
  bufferViews?: Array<{ buffer: number; byteOffset?: number; byteLength: number }>;
  buffers?: Array<{ uri?: string; byteLength: number }>;
  extensionsRequired?: string[];
  extensionsUsed?: string[];
}

/** Compressions that need a decoder the window does not carry (a WebAssembly or worker one, which its policy refuses). */
const NEEDS_DECODER = ['KHR_draco_mesh_compression', 'EXT_meshopt_compression', 'KHR_meshopt_compression', 'KHR_texture_basisu'];

function base64(bytes: Uint8Array): string {
  let text = '';
  const step = 0x8000;
  for (let i = 0; i < bytes.length; i += step) text += String.fromCharCode(...bytes.subarray(i, i + step));
  return btoa(text);
}

/** The same .glb with every picture as a data: address in its JSON; one with none comes back as it was. */
export function inlineGlbImages(file: ArrayBuffer): ArrayBuffer {
  const view = new DataView(file);
  if (file.byteLength < 20 || view.getUint32(0, true) !== MAGIC) throw new GlbError('not-glb', 'Not a .glb file.');
  const jsonLength = view.getUint32(12, true);
  if (view.getUint32(16, true) !== JSON_CHUNK) throw new GlbError('not-glb', 'A .glb without its JSON part.');
  const json = JSON.parse(new TextDecoder().decode(new Uint8Array(file, 20, jsonLength))) as GltfJson;

  const needed = (json.extensionsRequired ?? []).filter((one) => NEEDS_DECODER.includes(one));
  if (needed.length) throw new GlbError('compressed', `Compressed with ${needed.join(', ')}.`);
  if ((json.buffers ?? []).some((one) => one.uri !== undefined) || (json.images ?? []).some((one) => one.uri && !one.uri.startsWith('data:'))) {
    throw new GlbError('external', 'Refers to files beside it.');
  }

  let bin: Uint8Array | null = null;
  const binAt = 20 + jsonLength;
  if (binAt + 8 <= file.byteLength && view.getUint32(binAt + 4, true) === BIN_CHUNK) {
    bin = new Uint8Array(file, binAt + 8, view.getUint32(binAt, true));
  }

  let changed = false;
  for (const image of json.images ?? []) {
    if (image.bufferView === undefined || !bin) continue;
    const part = json.bufferViews?.[image.bufferView];
    if (!part || part.buffer !== 0) continue;
    const bytes = bin.subarray(part.byteOffset ?? 0, (part.byteOffset ?? 0) + part.byteLength);
    image.uri = `data:${image.mimeType ?? 'image/png'};base64,${base64(bytes)}`;
    delete image.bufferView;
    changed = true;
  }
  if (!changed) return file;

  // The JSON part padded with spaces to four bytes, as the format asks; the binary part kept as it was.
  const encoded = new TextEncoder().encode(JSON.stringify(json));
  const padded = Math.ceil(encoded.length / 4) * 4;
  const binPart = bin ? 8 + Math.ceil(bin.length / 4) * 4 : 0;
  const out = new ArrayBuffer(12 + 8 + padded + binPart);
  const write = new DataView(out);
  const bytes = new Uint8Array(out);
  write.setUint32(0, MAGIC, true);
  write.setUint32(4, 2, true);
  write.setUint32(8, out.byteLength, true);
  write.setUint32(12, padded, true);
  write.setUint32(16, JSON_CHUNK, true);
  bytes.set(encoded, 20);
  bytes.fill(0x20, 20 + encoded.length, 20 + padded);
  if (bin) {
    const at = 20 + padded;
    write.setUint32(at, Math.ceil(bin.length / 4) * 4, true);
    write.setUint32(at + 4, BIN_CHUNK, true);
    bytes.set(bin, at + 8);
  }
  return out;
}

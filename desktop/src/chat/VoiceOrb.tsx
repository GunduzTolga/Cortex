import { useEffect, useRef } from 'react';
import { voiceLoudness } from './speaker';

/**
 * Pyn's orb in the voice call: a gold sphere with smoke in it (26 December: "o yuvarlak mavi şeyi sarı yapalım,
 * konuşurken duman gibi hareket etsin küre içinde, düşünürken hafif renk değiştirsin"). The smoke drifts while it
 * listens and rises with the person's voice; while Pyn speaks it is driven by the sound Pyn makes; while it thinks its
 * gold passes slowly to amber and honey and back. The colours are the brand's (index.css: gold #fec104).
 *
 * Drawn by the graphics card, a few thousand pixels: layered noise that bends itself, which is what smoke looks like.
 * Without WebGL, or for someone who asked their system for less movement, the same gold sphere stands still (index.css).
 */

export type OrbMood = 'listening' | 'thinking' | 'speaking' | 'asking' | 'muted';

const VERTEX = 'attribute vec2 at; varying vec2 uv; void main() { uv = at; gl_Position = vec4(at, 0.0, 1.0); }';
const FRAGMENT = `
precision highp float;
varying vec2 uv;
uniform float time, flow, loud, think, ask, mute;

vec2 slope(vec2 p) {
  p = fract(p * vec2(0.1031, 0.1030) + vec2(0.71, 0.113));
  p += dot(p, p.yx + 33.33);
  return -1.0 + 2.0 * fract(vec2((p.x + p.y) * p.x * 95.43, (p.x + p.y) * p.y * 97.31));
}
// Slopes at the corners rather than heights: smoke without the squares of the grid under it.
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p), u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  float low = mix(dot(slope(i), f), dot(slope(i + vec2(1.0, 0.0)), f - vec2(1.0, 0.0)), u.x);
  float high = mix(dot(slope(i + vec2(0.0, 1.0)), f - vec2(0.0, 1.0)), dot(slope(i + vec2(1.0, 1.0)), f - vec2(1.0, 1.0)), u.x);
  return 0.5 + 0.72 * mix(low, high, u.y);
}
float smoke(vec2 p) {
  float sum = 0.0, part = 0.54;
  for (int n = 0; n < 4; n++) { sum += part * noise(p); p = mat2(1.6, 1.2, -1.2, 1.6) * p; part *= 0.42; }
  return sum;
}

void main() {
  float r = length(uv) / 0.985;
  if (r > 1.0) { gl_FragColor = vec4(0.0); return; }
  float depth = sqrt(1.0 - r * r);
  // The plane of the smoke bulges as the sphere does, so it turns away at the edge.
  vec2 p = uv * (1.5 - 0.5 * depth) * 1.25;
  // It rises, and bends itself on the way: two slow layers, the nearer one lighter.
  vec2 bend = vec2(smoke(p + vec2(0.0, -flow * 0.55)), smoke(p + vec2(5.2, 1.3 - flow * 0.42))) - 0.5;
  float far = smoke(p * 1.05 + 2.1 * bend + vec2(3.1, -flow * 0.38));
  float close = smoke(p * 1.5 + (2.5 + 1.3 * loud) * bend + vec2(8.3, 2.8 - flow * 0.85));

  vec3 gold = vec3(0.996, 0.757, 0.016), amber = vec3(0.88, 0.52, 0.02), cream = vec3(1.0, 0.945, 0.78);
  // Thinking: the gold goes to a warmer amber and to a pale honey, slowly.
  float turn = 0.5 + 0.5 * sin(time * 1.25);
  gold = mix(gold, mix(vec3(0.98, 0.56, 0.13), vec3(1.0, 0.84, 0.36), turn), think * 0.8);
  amber = mix(amber, mix(vec3(0.80, 0.33, 0.07), vec3(0.88, 0.60, 0.12), turn), think * 0.8);
  gold = mix(gold, vec3(0.96, 0.55, 0.36), ask);
  amber = mix(amber, vec3(0.76, 0.31, 0.20), ask);

  // Glass first: gold, deeper toward its foot. Then the smoke, a shade behind and light in front.
  vec3 colour = mix(amber, gold, smoothstep(-0.95, 0.55, uv.y + 0.35 * depth));
  colour = mix(colour, amber * 0.78, smoothstep(0.47, 0.74, far) * (0.66 + 0.20 * loud));
  float veil = smoothstep(0.44 - 0.08 * loud, 0.74 - 0.05 * loud, close);
  colour = mix(colour, cream, veil * (0.62 + 0.32 * loud) * (0.55 + 0.45 * depth));
  colour *= 0.80 + 0.26 * depth;
  // Lit from the upper left, with a thin light around the edge.
  float shine = max(0.0, dot(normalize(vec3(uv, depth)), normalize(vec3(-0.46, 0.60, 0.66))));
  colour += vec3(1.0, 0.98, 0.90) * (pow(shine, 60.0) * 0.50 + pow(shine, 8.0) * 0.06);
  colour += gold * pow(1.0 - depth, 4.0) * 0.30;
  colour = mix(colour, vec3(dot(colour, vec3(0.30, 0.59, 0.11))) * 0.55, mute);
  float edge = smoothstep(1.0, 0.97, r);
  gl_FragColor = vec4(min(colour, 1.0) * edge, edge);
}`;

interface Smoke {
  draw(values: { time: number; flow: number; loud: number; think: number; ask: number; mute: number }): void;
  gone(): boolean;
  close(): void;
}

/** The sphere's picture on this canvas; null where the computer cannot draw it. */
function smokeOn(canvas: HTMLCanvasElement): Smoke | null {
  const gl = canvas.getContext('webgl', { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false, powerPreference: 'low-power' });
  if (!gl) return null;
  const shader = (kind: number, text: string) => {
    const made = gl.createShader(kind);
    if (!made) return null;
    gl.shaderSource(made, text);
    gl.compileShader(made);
    return gl.getShaderParameter(made, gl.COMPILE_STATUS) ? made : null;
  };
  const [vertex, fragment, program] = [shader(gl.VERTEX_SHADER, VERTEX), shader(gl.FRAGMENT_SHADER, FRAGMENT), gl.createProgram()];
  if (!vertex || !fragment || !program) return null;
  gl.attachShader(program, vertex);
  gl.attachShader(program, fragment);
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  const at = gl.getAttribLocation(program, 'at');
  gl.enableVertexAttribArray(at);
  gl.vertexAttribPointer(at, 2, gl.FLOAT, false, 0, 0);
  const place = (name: string) => gl.getUniformLocation(program, name);
  const places = { time: place('time'), flow: place('flow'), loud: place('loud'), think: place('think'), ask: place('ask'), mute: place('mute') };
  return {
    draw(values) {
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      for (const name of Object.keys(places) as Array<keyof typeof places>) gl.uniform1f(places[name], values[name]);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    },
    gone: () => gl.isContextLost(),
    close: () => gl.getExtension('WEBGL_lose_context')?.loseContext(),
  };
}

/** Toward `to`, by how much of the way is gone in this frame: the same on a 60 Hz screen and a 144 Hz one. */
const near = (from: number, to: number, seconds: number, took: number) => from + (to - from) * (1 - Math.exp(-seconds / took));

export function VoiceOrb({ mood, level, size }: { mood: OrbMood; level: number; size: number }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const holder = useRef<HTMLSpanElement>(null);
  // Read by the drawing as it goes: a level heard ten times a second does not start it again.
  const now = useRef({ mood, level });
  now.current = { mood, level };

  useEffect(() => {
    const element = canvas.current;
    const outside = holder.current;
    if (!element || !outside || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const drawing = smokeOn(element);
    if (!drawing) return;
    outside.dataset.smoke = 'on';
    let frame = 0;
    let before = performance.now();
    const seen = { time: 0, flow: 0, loud: 0, think: 0, ask: 0, mute: 0 };
    const step = (at: number) => {
      const seconds = Math.min(0.1, (at - before) / 1000);
      before = at;
      const { mood: feels, level: heard } = now.current;
      // Pyn's own sound where the window plays it; Windows' voice is not the window's to measure, and is given a pulse.
      const own = feels === 'speaking' ? voiceLoudness() : null;
      const loud = feels === 'listening' ? Math.min(1, heard * 1.5) : feels === 'speaking' ? (own ?? 0.42 + 0.3 * Math.sin(at / 170) * Math.sin(at / 410)) : 0;
      // Quick to rise and slow to fall, as a voice is heard.
      seen.loud = near(seen.loud, loud, seconds, loud > seen.loud ? 0.05 : 0.22);
      seen.think = near(seen.think, feels === 'thinking' ? 1 : 0, seconds, 0.45);
      seen.ask = near(seen.ask, feels === 'asking' ? 1 : 0, seconds, 0.3);
      seen.mute = near(seen.mute, feels === 'muted' ? 1 : 0, seconds, 0.25);
      seen.time += seconds;
      seen.flow += seconds * (0.22 + (feels === 'speaking' ? 0.35 : 0) + 0.3 * seen.think + 1.5 * seen.loud) * (1 - 0.8 * seen.mute);
      drawing.draw(seen);
      outside.style.transform = `scale(${(1 + 0.09 * seen.loud).toFixed(4)})`;
      if (drawing.gone()) delete outside.dataset.smoke; // the graphics card let go of it: the still sphere, in its place
      else frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => {
      cancelAnimationFrame(frame);
      drawing.close();
    };
  }, []);

  const dots = Math.round(size * Math.min(2, Math.max(1, window.devicePixelRatio || 1)));
  return (
    <span ref={holder} className="voice-orb relative block rounded-full" data-orb={mood} style={{ width: size, height: size }} aria-hidden>
      <canvas ref={canvas} width={dots} height={dots} className="absolute inset-0 h-full w-full" />
    </span>
  );
}

import { useId } from 'react';

/**
 * Pyn as a small living sphere, in Cortex's own colours: the Ananas palette's Pinea yellow and its light signal, with
 * slate, violet and moss, on a cream ground so no two of them mix to mud, a light at the top and a shade at the foot.
 * The seal stays the logo; the sphere is Pyn being here. While Pyn works it breathes and its colours turn slowly; a
 * phone that asks for less motion keeps it still (index.css, .pyn-orb).
 */

/** Each colour as a soft blob: where it sits on a 100×100 sphere, how wide, and its colour. */
const BLOBS: ReadonlyArray<{ x: number; y: number; r: number; colour: string }> = [
  { x: 58, y: 34, r: 42, colour: '#fec104' }, // Pinea yellow, high
  { x: 26, y: 30, r: 30, colour: '#ffd579' }, // its light signal, top left
  { x: 82, y: 64, r: 36, colour: '#7fb0bd' }, // slate, right
  { x: 24, y: 72, r: 36, colour: '#a796d8' }, // violet, bottom left
  { x: 58, y: 90, r: 30, colour: '#b2c88f' }, // moss, the foot
];

export function PynOrb({ size = 28, working = false, label }: { size?: number; working?: boolean; label?: string }) {
  const id = useId().replace(/[^a-zA-Z0-9]/g, '');
  return (
    <span
      className={`pyn-orb${working ? ' pyn-orb--working' : ''}`}
      style={{ width: size, height: size }}
      role={label ? 'img' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      <svg viewBox="0 0 100 100" width="100%" height="100%">
        <defs>
          <clipPath id={`${id}c`}>
            <circle cx="50" cy="50" r="50" />
          </clipPath>
          <radialGradient id={`${id}g`} cx="50%" cy="42%" r="62%">
            <stop offset="0%" stopColor="#fffaf0" />
            <stop offset="100%" stopColor="#ffe9b0" />
          </radialGradient>
          {BLOBS.map((blob, index) => (
            <radialGradient key={index} id={`${id}b${index}`}>
              <stop offset="0%" stopColor={blob.colour} stopOpacity="0.9" />
              <stop offset="100%" stopColor={blob.colour} stopOpacity="0" />
            </radialGradient>
          ))}
          <radialGradient id={`${id}s`} cx="68%" cy="24%" r="34%">
            <stop offset="0%" stopColor="#ffffff" stopOpacity="0.85" />
            <stop offset="100%" stopColor="#ffffff" stopOpacity="0" />
          </radialGradient>
          <linearGradient id={`${id}f`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="55%" stopColor="#1b1712" stopOpacity="0" />
            <stop offset="100%" stopColor="#1b1712" stopOpacity="0.14" />
          </linearGradient>
        </defs>
        <g clipPath={`url(#${id}c)`}>
          <circle cx="50" cy="50" r="50" fill={`url(#${id}g)`} />
          <g className="pyn-orb__swirl">
            {BLOBS.map((blob, index) => (
              <circle key={index} cx={blob.x} cy={blob.y} r={blob.r} fill={`url(#${id}b${index})`} />
            ))}
          </g>
          <circle cx="50" cy="50" r="50" fill={`url(#${id}f)`} />
          <circle cx="50" cy="50" r="50" fill={`url(#${id}s)`} />
        </g>
        <circle cx="50" cy="50" r="49.25" fill="none" stroke="#1b1712" strokeOpacity="0.16" strokeWidth="1.5" />
      </svg>
    </span>
  );
}

import { Folder } from 'lucide-react';
import araclar from '../../../tema/ananas/ikonlar/araclar.svg?raw';
import arsiv from '../../../tema/ananas/ikonlar/arsiv.svg?raw';
import bilgi from '../../../tema/ananas/ikonlar/bilgi.svg?raw';
import gelen from '../../../tema/ananas/ikonlar/gelen.svg?raw';
import gorevler from '../../../tema/ananas/ikonlar/gorevler.svg?raw';
import gunlukler from '../../../tema/ananas/ikonlar/gunlukler.svg?raw';
import makbuzlar from '../../../tema/ananas/ikonlar/makbuzlar.svg?raw';
import notlar from '../../../tema/ananas/ikonlar/notlar.svg?raw';
import pano from '../../../tema/ananas/ikonlar/pano.svg?raw';
import projeler from '../../../tema/ananas/ikonlar/projeler.svg?raw';
import sablonlar from '../../../tema/ananas/ikonlar/sablonlar.svg?raw';
import yakala from '../../../tema/ananas/ikonlar/yakala.svg?raw';
import face from '../../../tema/ananas/marka/pyn-logo-96.png';
import type { FolderIcon, FolderTone } from '../lib/folders';

/**
 * The Ananas theme's own folder icons (tema/ananas/ikonlar), drawn in the folder's tone as Obsidian draws them, and
 * Pyn's small face (the logo drawn for 24-36 px, as beside the desktop's answers).
 */

// The theme's files stroke in black; here they take the colour of the text around them.
const paint = (svg: string) => svg.replace(/stroke="#000"/g, 'stroke="currentColor"').replace('<svg ', '<svg width="100%" height="100%" aria-hidden="true" ');

const SVGS: Partial<Record<FolderIcon, string>> = Object.fromEntries(
  Object.entries({ araclar, arsiv, bilgi, gelen, gorevler, gunlukler, makbuzlar, notlar, pano, projeler, sablonlar, yakala }).map(([name, svg]) => [name, paint(svg)]),
);

export const TONE_CLASS: Record<FolderTone, string> = {
  arduvaz: 'text-arduvaz',
  'koyu-altin': 'text-warn',
  menekse: 'text-menekse',
  yosun: 'text-good',
  tugla: 'text-bad',
  soluk: 'text-dim',
  muted: 'text-muted',
};

export function ThemeIcon({ icon, tone, size = 20 }: { icon: FolderIcon; tone: FolderTone; size?: number }) {
  if (icon === 'pyn') return <img src={face} alt="" className="logo shrink-0" style={{ width: size + 2, height: size + 2 }} />;
  const svg = SVGS[icon];
  if (!svg) return <Folder size={size} className={`shrink-0 ${TONE_CLASS[tone]}`} aria-hidden />;
  return <span className={`inline-block shrink-0 ${TONE_CLASS[tone]}`} style={{ width: size, height: size }} dangerouslySetInnerHTML={{ __html: svg }} />;
}

/** Pyn beside its answers; it pulses while Pyn is still working. */
export function PynFace({ size = 28, busy = false }: { size?: number; busy?: boolean }) {
  return <img src={face} alt="" className={`logo shrink-0${busy ? ' animate-pulse' : ''}`} style={{ width: size, height: size }} />;
}

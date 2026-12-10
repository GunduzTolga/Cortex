import assert from 'node:assert/strict';
import { test } from 'node:test';
import { folderLook, listFolder, parentOf, plainName, trail } from '../src/lib/folders';

const notes = [
  { path: '📥 000-Inbox/Yakala/2026-12-09-1200-web.md', title: 'Bir web yazısı' },
  { path: '📥 000-Inbox/Fikir.md', title: 'Fikir' },
  { path: '🧠 500-Knowledge/Ürün/Rakip analizi.md', title: 'Rakip analizi' },
  { path: '🏰 300-Projects/Cortex lansmanı/Lansman planı.md', title: 'Lansman planı' },
  { path: '🏰 300-Projects/Cortex lansmanı/Demo videosu.md', title: 'Demo videosu' },
  { path: 'daily/2026-12-10.md', title: '2026-12-10' },
  { path: 'CLAUDE.md', title: 'CLAUDE' },
  { path: 'Okunacaklar.md', title: 'Okunacaklar' },
];

test('system folders take the theme’s names and icons; others their own name', () => {
  assert.deepEqual(folderLook('📥 000-Inbox'), { name: 'Gelen Kutusu', icon: 'gelen', tone: 'arduvaz' });
  assert.equal(folderLook('🏰 300-Projects').name, 'Projeler');
  assert.equal(folderLook('🔮 850-Companion').icon, 'pyn');
  assert.deepEqual(folderLook('🏰 300-Projects/Cortex lansmanı'), { name: 'Cortex lansmanı', icon: 'klasor', tone: 'muted' });
  assert.equal(plainName('🛠️ 600-Arsenal'), '600-Arsenal');
});

test('a folder lists its folders in the vault’s order and its notes by title', () => {
  const top = listFolder(notes, '');
  assert.deepEqual(
    top.folders.map((one) => [one.look.name, one.count]),
    [
      ['Gelen Kutusu', 2],
      ['Projeler', 2],
      ['Bilgi', 1],
      ['Günlükler', 1],
    ],
  );
  assert.deepEqual(top.files.map((one) => one.title), ['Okunacaklar']);
  const projects = listFolder(notes, '🏰 300-Projects/Cortex lansmanı');
  assert.deepEqual(projects.folders, []);
  assert.deepEqual(projects.files.map((one) => one.title), ['Demo videosu', 'Lansman planı']);
});

test('a note’s trail and a folder’s parent', () => {
  assert.deepEqual(trail('📥 000-Inbox/Yakala/x.md').map((one) => one.look.name), ['Gelen Kutusu', 'Yakalananlar']);
  assert.equal(parentOf('📥 000-Inbox/Yakala'), '📥 000-Inbox');
  assert.equal(parentOf('📥 000-Inbox'), '');
  assert.equal(parentOf(''), null);
});

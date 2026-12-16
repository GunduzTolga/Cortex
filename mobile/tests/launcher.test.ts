import assert from 'node:assert/strict';
import { test } from 'node:test';
import { type LaunchApp, appKey, decide, favourites, greeting, matchApps, parseCounts, recordOpen, sortApps } from '../src/lib/launcher';

const app = (label: string, packageName: string, activity = packageName + '.Main'): LaunchApp => ({ label, packageName, activity });

const apps = [
  app('WhatsApp', 'com.whatsapp'),
  app('Google Haritalar', 'com.google.android.apps.maps'),
  app('Çizim', 'org.example.cizim'),
  app('Chrome', 'com.android.chrome'),
  app('İş Bankası', 'com.isbank'),
  app('Saat', 'com.google.android.deskclock'),
];

test('sorts the Turkish way', () => {
  assert.deepEqual(
    sortApps(apps).map((one) => one.label),
    ['Chrome', 'Çizim', 'Google Haritalar', 'İş Bankası', 'Saat', 'WhatsApp'],
  );
});

test('matches the start first, then a word, then anywhere; Turkish letters and case do not matter', () => {
  assert.deepEqual(
    matchApps(apps, 'ha').map((one) => one.label),
    // A word of "Google Haritalar" starts with it; "WhatsApp" only has it inside.
    ['Google Haritalar', 'WhatsApp'],
  );
  assert.deepEqual(
    matchApps(apps, 'c').map((one) => one.label),
    ['Chrome', 'Çizim'],
  );
  assert.deepEqual(
    matchApps(apps, 'tal').map((one) => one.label),
    ['Google Haritalar'],
  );
  assert.equal(matchApps(apps, 'is bank')[0]?.label, 'İş Bankası');
  assert.equal(matchApps(apps, 'İŞ')[0]?.label, 'İş Bankası');
  assert.equal(matchApps(apps, 'deskclock')[0]?.label, 'Saat');
  assert.deepEqual(matchApps(apps, '   '), []);
});

test('Enter opens the app one word names', () => {
  assert.deepEqual(decide('whats', apps), { kind: 'app', app: apps[0] });
  assert.deepEqual(decide('google haritalar', apps), { kind: 'app', app: apps[1] });
});

test('Enter asks Pyn anything else', () => {
  assert.deepEqual(decide('yarın hava nasıl', apps), { kind: 'pyn', text: 'yarın hava nasıl' });
  assert.deepEqual(decide('toplantı', apps), { kind: 'pyn', text: 'toplantı' });
  assert.deepEqual(decide('  ', apps), { kind: 'none' });
});

test('counts openings and lists the apps opened most', () => {
  let counts = recordOpen({}, apps[0]);
  counts = recordOpen(counts, apps[3]);
  counts = recordOpen(counts, apps[3]);
  counts = recordOpen(counts, apps[2]);
  assert.equal(counts[appKey(apps[3])], 2);
  assert.deepEqual(
    favourites(apps, counts).map((one) => one.label),
    ['Chrome', 'Çizim', 'WhatsApp'],
  );
  assert.deepEqual(favourites(apps, counts, 1).map((one) => one.label), ['Chrome']);
  // An app no longer on the phone is not shown.
  assert.deepEqual(favourites([apps[0]], counts).map((one) => one.label), ['WhatsApp']);
});

test('reads stored counts, dropping anything else', () => {
  assert.deepEqual(parseCounts(null), {});
  assert.deepEqual(parseCounts('bozuk'), {});
  assert.deepEqual(parseCounts('[1,2]'), {});
  assert.deepEqual(parseCounts('{"a/b":3,"c/d":"x","e/f":-1}'), { 'a/b': 3 });
});

test('greets by the hour', () => {
  assert.equal(greeting(new Date(2026, 11, 16, 8)), 'Günaydın');
  assert.equal(greeting(new Date(2026, 11, 16, 14)), 'İyi günler');
  assert.equal(greeting(new Date(2026, 11, 16, 20)), 'İyi akşamlar');
  assert.equal(greeting(new Date(2026, 11, 16, 2)), 'İyi geceler');
});

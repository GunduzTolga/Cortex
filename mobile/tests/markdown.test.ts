import assert from 'node:assert/strict';
import { test } from 'node:test';
import { renderNote } from '../src/lib/markdown';

test('HTML in a note is shown as text, never run', () => {
  const html = renderNote('<script>alert(1)</script>\n\nmetin <img src=x onerror=alert(1)>');
  assert.ok(!html.includes('<script'));
  assert.ok(!html.includes('<img'));
  assert.ok(html.includes('&lt;script&gt;'));
});

test('only http(s) links go out; others stay text', () => {
  assert.match(renderNote('[site](https://example.com)'), /<a href="https:\/\/example.com" data-external="1">site<\/a>/);
  const bad = renderNote('[tıkla](javascript:alert(1))');
  assert.ok(!bad.includes('<a'));
  assert.ok(bad.includes('tıkla'));
});

test('an Obsidian link becomes a note link; an image its name', () => {
  assert.match(renderNote('Bak: [[Proje/Plan|plan]]'), /<a href="#" data-note="Proje\/Plan">plan<\/a>/);
  assert.match(renderNote('[[Toplantı#Karar]]'), /data-note="Toplantı">Toplantı</);
  assert.match(renderNote('![[resim.png]]'), /data-note="resim.png"/);
  assert.equal(renderNote('![şema](a.png)').trim(), '<p><em>[şema]</em></p>');
});

test('a link name cannot break out of its attribute', () => {
  const html = renderNote('[[a" onclick="x]]');
  assert.ok(!html.includes('" onclick'));
});

test('an Obsidian callout is a tinted box with its title; its HTML stays text', () => {
  const html = renderNote('> [!warning] Kurulum <b>imzasız</b>\n> Sertifika gelene kadar [[Uyarı]] çıkar.\n\n> [!tip]\n> Kısa yol\n\n> düz alıntı');
  assert.match(html, /<div data-callout="warning"><p class="callout-title">Kurulum &lt;b&gt;imzasız&lt;\/b&gt;<\/p>/);
  assert.match(html, /<a href="#" data-note="Uyarı">Uyarı<\/a>/);
  assert.match(html, /<div data-callout="tip"><p class="callout-title">İpucu<\/p><p>Kısa yol<\/p>/);
  assert.match(html, /<blockquote>\n<p>düz alıntı<\/p>\n<\/blockquote>/);
});

test('a task list keeps its boxes, ticked or not', () => {
  const html = renderNote('- [x] bitti\n- [ ] sırada');
  assert.match(html, /<input checked="" disabled="" type="checkbox">/);
  assert.match(html, /<input disabled="" type="checkbox">/);
});

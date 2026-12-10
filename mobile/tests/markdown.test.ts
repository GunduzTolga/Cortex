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

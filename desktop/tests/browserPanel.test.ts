import { strict as assert } from 'node:assert';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fakeDownload, madeViews, panelDownloads, panelPages, session, shellCalls } from 'electron';
import { EMPTY_PANEL, isWebAddress, PANEL_PARTITION, PANEL_SEARCH, panelAddress, panelUserAgent, type PanelState } from '../shared/browserPanel';
import { PAGE_TEXT_MAX } from '../electron/services/browserPage';
import {
  downloadInPanel,
  downloadsFolder,
  dropPanelPage,
  forgetPanel,
  goPanel,
  heldPanelPage,
  isPanelContents,
  onPanelState,
  openPanel,
  panelBack,
  panelDownloadOutside,
  panelHost,
  panelOutside,
  panelState,
  placePanel,
  showDownloads,
  takePanelPage,
} from '../electron/services/browserPanel';

/**
 * The browser beside Pyn's chat (electron/services/browserPanel.ts, shared/browserPanel.ts): what the address bar
 * opens, what the page is told of the browser, and the panel held apart from the app - a session of its own, web
 * addresses only, no permission, no download, its text read where the page cannot change it and handed to a chat by
 * id alone. Driven against the stand-in's WebContentsView (tests/electron-stub.mjs).
 */

type FakeView = (typeof madeViews)[number];
interface FakeContents {
  session: unknown;
  openHandler: ((details: { url: string }) => { action: string }) | null;
  emit(event: string, ...args: unknown[]): { defaultPrevented: boolean };
  getURL(): string;
  lastRead?: { world: number; scripts: Array<{ code: string }> };
}
const contentsOf = (view: FakeView) => (view as unknown as { webContents: FakeContents }).webContents;

/** A window as the panel needs one: where views are added, its zoom, and its closing. */
function fakeHost(zoom = 1) {
  const closed: Array<() => void> = [];
  const added: unknown[] = [];
  return {
    added,
    contentView: { addChildView: (view: unknown) => void added.push(view) },
    on: (event: string, listener: () => void) => {
      if (event === 'closed') closed.push(listener);
    },
    isDestroyed: () => false,
    webContents: { getZoomFactor: () => zoom },
    close: () => closed.forEach((listener) => listener()),
  };
}

test('the address bar opens a web address as it is, a host over https, a local one over http, words as a search, and nothing else', () => {
  assert.equal(panelAddress('https://example.com/a?b=1'), 'https://example.com/a?b=1');
  assert.equal(panelAddress('  ornek.com.tr/fiyat '), 'https://ornek.com.tr/fiyat');
  assert.equal(panelAddress('ÖRNEK.com'), 'https://xn--rnek-4qa.com/', 'a Turkish host is written as the web writes it');
  assert.equal(panelAddress('localhost:5173/app'), 'http://localhost:5173/app');
  assert.equal(panelAddress('192.168.1.5:8080'), 'http://192.168.1.5:8080/');
  assert.equal(panelAddress('vadesi geçmiş faturalar'), `${PANEL_SEARCH}vadesi%20ge%C3%A7mi%C5%9F%20faturalar`);
  assert.equal(panelAddress('cortex'), `${PANEL_SEARCH}cortex`, 'one word with no dot is a search');
  for (const refused of ['javascript:alert(1)', 'file:///C:/Users/x/kasa/Notes/a.md', 'chrome://settings', 'data:text/html,<b>x</b>', 'mailto:a@b.c', 'about:blank', '']) {
    assert.equal(panelAddress(refused), null, refused);
  }
  assert.equal(isWebAddress('https://example.com'), true);
  assert.equal(isWebAddress('http://localhost:3000'), true);
  assert.equal(isWebAddress('ftp://example.com'), false);
  assert.equal(isWebAddress('https://'), false);
});

test('the pages are told the browser is Chrome: the words naming Cortex and Electron are left out, and nothing else', () => {
  const electron = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) cortex-desktop/1.0.70 Chrome/140.0.7339.80 Electron/43.0.0 Safari/537.36';
  assert.equal(panelUserAgent(electron), 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.7339.80 Safari/537.36');
  const chrome = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36';
  assert.equal(panelUserAgent(chrome), chrome);
});

test('the panel is made once, in a session of its own, sandboxed and isolated, and asks for nothing', () => {
  const host = fakeHost();
  panelHost(host as never);
  const heard: PanelState[] = [];
  const stop = onPanelState((state) => heard.push(state));
  assert.deepEqual(openPanel(), { ...EMPTY_PANEL, made: true });
  assert.equal(openPanel().made, true);
  assert.equal(madeViews.length, 1, 'opened twice, made once');
  const view = madeViews[0];
  assert.equal(host.added[0], view);
  const prefs = (view as unknown as { webPreferences: Record<string, unknown> }).webPreferences;
  assert.equal(prefs.partition, PANEL_PARTITION);
  assert.equal(prefs.sandbox, true);
  assert.equal(prefs.contextIsolation, true);
  assert.equal(prefs.nodeIntegration, false);
  assert.equal(prefs.webviewTag, false);
  assert.equal(prefs.preload, undefined, 'no bridge into the panel’s pages');
  assert.equal(isPanelContents(contentsOf(view) as never), true);
  assert.equal(isPanelContents({ session: session.fromPartition('') } as never), false, 'the window’s own pages stay under the app’s rules');

  const own = session.fromPartition(PANEL_PARTITION) as unknown as {
    permissionRequest: (contents: unknown, permission: string, answer: (allowed: boolean) => void) => void;
    permissionCheck: () => boolean;
    devicePermission: () => boolean;
    dictionaryUrl: string;
    userAgent: string;
  };
  for (const permission of ['media', 'geolocation', 'notifications', 'clipboard-read', 'fullscreen']) {
    let answered: boolean | null = null;
    own.permissionRequest(null, permission, (allowed) => (answered = allowed));
    assert.equal(answered, false, permission);
  }
  assert.equal(own.permissionCheck(), false);
  assert.equal(own.devicePermission(), false);
  assert.equal(own.dictionaryUrl, 'http://127.0.0.1:9/');
  assert.doesNotMatch(own.userAgent, /Electron|cortex/i);
  assert.ok(heard.some((state) => state.made));
  stop();
});

test('only web addresses are followed: a link, a redirect or a new window to anything else is not, and a new window opens here', async () => {
  const view = madeViews[0];
  const contents = contentsOf(view);
  goPanel('example.com');
  assert.equal(contents.getURL(), 'https://example.com/');
  assert.equal(panelState().url, 'https://example.com/');
  assert.throws(() => goPanel('javascript:alert(1)'), /That is not a web address\./);
  assert.throws(() => goPanel(42), /That is not a web address\./);

  for (const event of ['will-navigate', 'will-redirect']) {
    assert.equal(contents.emit(event, 'file:///etc/passwd').defaultPrevented, true, event);
    assert.equal(contents.emit(event, 'chrome://settings').defaultPrevented, true, event);
    assert.equal(contents.emit(event, 'https://example.org/next').defaultPrevented, false, event);
  }
  assert.equal(contents.emit('will-attach-webview').defaultPrevented, true);

  assert.deepEqual(contents.openHandler?.({ url: 'https://example.org/yeni' }), { action: 'deny' });
  await new Promise((done) => setImmediate(done));
  assert.equal(contents.getURL(), 'https://example.org/yeni', 'a link that asked for a window opened in the panel');
  assert.deepEqual(contents.openHandler?.({ url: 'file:///C:/x' }), { action: 'deny' });
  assert.equal(contents.getURL(), 'https://example.org/yeni');

  panelBack();
  assert.equal(contents.getURL(), 'https://example.com/');
  assert.equal(panelState().canGoForward, true);
});

test('the page is drawn where the window says, in its own pixels, and hidden when there is nowhere to draw it', () => {
  const view = madeViews[0] as unknown as { bounds: unknown; visible: boolean };
  placePanel({ x: 10.4, y: 40, width: 600.6, height: 500 });
  assert.deepEqual(view.bounds, { x: 10, y: 40, width: 601, height: 500 });
  assert.equal(view.visible, true);
  for (const nowhere of [null, { x: 0, y: 0, width: 0, height: 300 }, { x: -1, y: 0, width: 10, height: 10 }, { x: 0, y: 0, width: Number.NaN, height: 10 }, 'kutu']) {
    placePanel({ x: 1, y: 1, width: 10, height: 10 });
    placePanel(nowhere);
    assert.equal(view.visible, false, JSON.stringify(nowhere));
  }
});

test('a page’s text is read in a world of its own, kept here, and named to the window by its title, address and size only', async () => {
  const view = madeViews[0];
  const contents = contentsOf(view);
  panelPages.set('https://example.com/rapor', { title: '  Vadesi\ngeçmiş   kalemler ', text: 'Şirket 1100: 3.887 kalem\r\n\n\n\n\nToplam: 4.219' });
  goPanel('https://example.com/rapor');
  const taken = await takePanelPage();
  assert.equal(contents.lastRead?.world, 1001, 'not the page’s own world');
  assert.match(contents.lastRead?.scripts[0].code ?? '', /innerText/);
  assert.equal(taken.title, 'Vadesi geçmiş kalemler');
  assert.equal(taken.url, 'https://example.com/rapor');
  assert.equal(taken.truncated, false);
  assert.ok(!('text' in taken), 'the window is not handed the text');
  assert.deepEqual(heldPanelPage(taken.id), { title: 'Vadesi geçmiş kalemler', url: 'https://example.com/rapor', text: 'Şirket 1100: 3.887 kalem\n\nToplam: 4.219', truncated: false });
  dropPanelPage(taken.id);
  assert.throws(() => heldPanelPage(taken.id), /That page was not kept; add it again\./);
  assert.throws(() => heldPanelPage({ text: 'the window’s own' }), /That page was not kept/);

  // Longer than a message takes: its beginning, said to be cut.
  panelPages.set('https://example.com/uzun', { title: 'Uzun', text: 'ş'.repeat(PAGE_TEXT_MAX + 50) });
  goPanel('https://example.com/uzun');
  const long = await takePanelPage();
  assert.equal(long.truncated, true);
  assert.equal(long.chars, PAGE_TEXT_MAX);
  assert.equal([...heldPanelPage(long.id).text].length, PAGE_TEXT_MAX);

  // Only a few are kept: the oldest let go.
  const ids = [];
  for (let i = 0; i < 6; i += 1) ids.push((await takePanelPage()).id);
  assert.throws(() => heldPanelPage(ids[0]), /not kept/);
  assert.equal(heldPanelPage(ids[5]).title, 'Uzun');

  panelPages.set('https://example.com/bozuk', { fail: true });
  goPanel('https://example.com/bozuk');
  await assert.rejects(takePanelPage(), /The page could not be read\./);
});

test('a download is saved in Downloads/Pyn and never opened; a program or a script is refused and offered to the system’s browser', async () => {
  const own = session.fromPartition(PANEL_PARTITION) as unknown as { emit: (event: string, ...args: unknown[]) => void };
  const folder = downloadsFolder();
  fs.rmSync(folder, { recursive: true, force: true });

  // A file: saved under its own name in the folder, and said saved once it is.
  const invoice = fakeDownload('https://example.com/fatura.pdf', 'fatura.pdf');
  let prevented = false;
  own.emit('will-download', { preventDefault: () => (prevented = true) }, invoice);
  assert.equal(prevented, false);
  assert.equal(invoice.savePath, path.join(folder, 'fatura.pdf'));
  assert.deepEqual(panelState().download, { name: 'fatura.pdf', state: 'saving', url: 'https://example.com/fatura.pdf' });
  invoice.finish('completed');
  assert.deepEqual(panelState().download, { name: 'fatura.pdf', state: 'saved', url: 'https://example.com/fatura.pdf' });

  // The same name again is not written over: the next free one.
  const again = fakeDownload('https://example.com/fatura.pdf?2', 'fatura.pdf');
  own.emit('will-download', { preventDefault: () => undefined }, again);
  assert.equal(again.savePath, path.join(folder, 'fatura (2).pdf'));
  again.finish('interrupted');
  assert.equal(panelState().download?.state, 'failed');

  // A name a server gave is made safe: no folder of its own, nothing Windows refuses.
  const sly = fakeDownload('https://example.com/x', '..\\..\\Startup\\a:b?.txt');
  own.emit('will-download', { preventDefault: () => undefined }, sly);
  assert.equal(path.dirname(sly.savePath as unknown as string), folder);

  // A program or a script: not saved at all, whatever its address says; the system's browser is offered.
  for (const [url, name] of [['https://example.com/kurulum.exe', 'kurulum.exe'], ['https://example.com/indir?id=4', 'betik.ps1'], ['https://example.com/a.pdf', 'a.pdf.bat']]) {
    let stopped = false;
    own.emit('will-download', { preventDefault: () => (stopped = true) }, fakeDownload(url, name));
    assert.equal(stopped, true, name);
    assert.equal(panelState().download?.state, 'refused', name);
  }
  shellCalls.length = 0;
  panelDownloadOutside();
  assert.deepEqual(shellCalls, [['openExternal', 'https://example.com/a.pdf']]);
  assert.equal(panelState().download, null);
  // Only a refused download is offered there.
  own.emit('will-download', { preventDefault: () => undefined }, fakeDownload('https://example.com/b.pdf', 'b.pdf'));
  shellCalls.length = 0;
  panelDownloadOutside();
  assert.deepEqual(shellCalls, []);

  // The folder is shown at the last file saved, never opened with a program.
  const last = fakeDownload('https://example.com/son.csv', 'son.csv');
  own.emit('will-download', { preventDefault: () => undefined }, last);
  last.finish('completed');
  shellCalls.length = 0;
  showDownloads();
  assert.deepEqual(shellCalls, [['showItemInFolder', path.join(folder, 'son.csv')]]);

  // Pyn's own download: with the panel's sign-ins, under the name it gave, its end its answer.
  goPanel('https://example.com/rapor');
  const asked = downloadInPanel('https://example.com/resim.jpg?w=800', 'kapak.jpg');
  panelDownloads[panelDownloads.length - 1].finish('completed');
  assert.deepEqual(await asked, { state: 'saved', name: 'kapak.jpg', path: path.join(folder, 'kapak.jpg') });
  assert.throws(() => downloadInPanel('file:///C:/Windows/win.ini', null), /That is not a web address\./);

  shellCalls.length = 0;
  panelOutside();
  assert.deepEqual(shellCalls, [['openExternal', 'https://example.com/rapor']]);
});

test('its data is deleted at a word, and the panel goes with its window', async () => {
  const own = session.fromPartition(PANEL_PARTITION) as unknown as { cleared: string[] };
  const taken = await takePanelPage();
  await forgetPanel();
  assert.deepEqual(own.cleared, ['storage', 'cache', 'auth']);
  assert.throws(() => heldPanelPage(taken.id), /not kept/);
  assert.equal(panelState().url, '');

  const second = fakeHost();
  panelHost(second as never);
  assert.equal(second.added[0], madeViews[0], 'a window made again draws the same panel');
  second.close();
  assert.deepEqual(panelState(), EMPTY_PANEL);
  assert.equal((contentsOf(madeViews[0]) as unknown as { destroyed: boolean }).destroyed, true);
  assert.throws(() => goPanel('example.com'), /The browser is not open\./);
});

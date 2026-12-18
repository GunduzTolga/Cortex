/**
 * What runs in the browser panel's page for Pyn (services/browserAgent.ts): read it, find what a ref names, say what is
 * at a point. It runs in a JavaScript world of its own (executeJavaScriptInIsolatedWorld): it shares the page's DOM and
 * not its globals, so the page's scripts cannot change what is read nor see what is kept (`__pyn`, the elements of the
 * last read by their numbers).
 *
 * It is one self-contained function, sent as text with the operation's arguments: nothing of it stays in the page but
 * the last read, and a page loaded anew has none (its refs are then stale, and said so).
 */

/** The operations, and what each is given. */
export type PageOp =
  | { op: 'read'; read: number; max: number; from: number }
  | { op: 'target'; read: number; index: number; scroll: boolean }
  | { op: 'focus'; read: number; index: number; clear: boolean }
  | { op: 'value'; read: number; index: number }
  | { op: 'select'; read: number; index: number; values: string[] }
  | { op: 'active' }
  | { op: 'point'; x: number; y: number }
  | { op: 'mark'; x: number; y: number; width: number; height: number; hold: boolean }
  | { op: 'unmark' }
  | { op: 'images' }
  | { op: 'has'; text: string }
  | { op: 'view' };

/** The script for one operation. */
export function pageScript(op: PageOp): string {
  return `(${PAGE_SOURCE})(${JSON.stringify(op)})`;
}

/* The function itself, kept as text: built into the main process as it is, never through a bundler's renaming. */
const PAGE_SOURCE = String.raw`function (op) {
  var SKIP = { SCRIPT: 1, STYLE: 1, NOSCRIPT: 1, TEMPLATE: 1, HEAD: 1, META: 1, LINK: 1, svg: 1, SVG: 1, PATH: 1 };
  var ROLES = { button: 1, link: 1, checkbox: 1, radio: 1, tab: 1, menuitem: 1, menuitemcheckbox: 1, menuitemradio: 1, option: 1,
    'switch': 1, combobox: 1, textbox: 1, searchbox: 1, slider: 1, spinbutton: 1, treeitem: 1 };
  var CONTROLS = 'a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=link],[role=checkbox],[role=tab],[role=menuitem],[role=option],[role=textbox],[role=combobox],[contenteditable=""],[contenteditable=true],[onclick]';
  function cut(text, max) { text = String(text == null ? '' : text).replace(/\s+/g, ' ').trim(); return text.length > max ? text.slice(0, max - 1) + '…' : text; }
  function styleOf(el) { try { return el.ownerDocument.defaultView.getComputedStyle(el); } catch (e) { return null; } }
  function shown(el, style) {
    if (!style) return false;
    if (style.display === 'none' || style.visibility === 'hidden' || style.visibility === 'collapse') return false;
    if (Number(style.opacity) === 0 && el.tagName !== 'INPUT') return false;
    if (el.getAttribute && el.getAttribute('aria-hidden') === 'true') return false;
    var rect = el.getBoundingClientRect();
    if (rect.width === 0 && rect.height === 0 && style.display !== 'contents') {
      // A box of nothing with children drawn outside it is still shown (a positioned child).
      return el.children && el.children.length > 0 && style.overflow === 'visible';
    }
    return true;
  }
  function roleOf(el) {
    var role = (el.getAttribute('role') || '').toLowerCase().split(' ')[0];
    if (role) return role;
    var tag = el.tagName;
    if (tag === 'A') return 'link';
    if (tag === 'BUTTON' || tag === 'SUMMARY') return 'button';
    if (tag === 'SELECT') return el.multiple ? 'listbox' : 'combobox';
    if (tag === 'TEXTAREA') return 'textbox';
    if (tag === 'INPUT') {
      var type = (el.type || 'text').toLowerCase();
      if (type === 'checkbox' || type === 'radio') return type;
      if (type === 'submit' || type === 'button' || type === 'reset' || type === 'image') return 'button';
      if (type === 'range') return 'slider';
      if (type === 'number') return 'spinbutton';
      if (type === 'search') return 'searchbox';
      if (type === 'file') return 'file';
      return 'textbox';
    }
    if (el.isContentEditable) return 'textbox';
    return 'clickable';
  }
  function textOfIds(el, ids) {
    var doc = el.ownerDocument;
    return ids.split(/\s+/).map(function (id) { var one = doc.getElementById(id); return one ? one.innerText || one.textContent || '' : ''; }).join(' ');
  }
  // A label's own words: a control inside it (the select it names, with all its options) is not part of its name.
  function labelText(label) {
    var said = '';
    (function collect(node) {
      if (node.nodeType === 3) { said += node.nodeValue; return; }
      if (node.nodeType !== 1 || /^(SELECT|TEXTAREA|INPUT|BUTTON|SCRIPT|STYLE|TEMPLATE)$/.test(node.tagName)) return;
      for (var child = node.firstChild; child; child = child.nextSibling) collect(child);
    })(label);
    return said.replace(/\s+/g, ' ').trim();
  }
  function nameOf(el) {
    var tag = el.tagName;
    var label = el.getAttribute('aria-label');
    if (label && label.trim()) return label;
    var by = el.getAttribute('aria-labelledby');
    if (by) { var said = textOfIds(el, by); if (said.trim()) return said; }
    var type = (el.type || '').toLowerCase();
    if (tag === 'INPUT' && (type === 'submit' || type === 'button' || type === 'reset')) return el.value || type;
    if (tag === 'INPUT' && type === 'image') return el.alt || el.title || 'image';
    if ((tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') && el.labels && el.labels.length) {
      return Array.prototype.map.call(el.labels, labelText).join(' ');
    }
    if (tag === 'INPUT' || tag === 'TEXTAREA') return el.placeholder || el.title || el.name || '';
    if (tag === 'SELECT') return el.title || el.name || '';
    var text = el.innerText || '';
    if (text.trim()) return text;
    var img = el.querySelector && el.querySelector('img[alt]');
    if (img && img.alt.trim()) return img.alt;
    return el.title || el.getAttribute('data-tooltip') || el.getAttribute('placeholder') || '';
  }
  function formOf(el) { return el.form || (el.closest && el.closest('form')) || null; }
  function hints(el) { return [el.name, el.id, el.getAttribute('autocomplete'), el.getAttribute('aria-label'), el.placeholder].join(' '); }
  function describe(el) {
    if (!el || el.nodeType !== 1) return null;
    var tag = el.tagName, type = (el.type || '').toLowerCase(), form = formOf(el), words = hints(el);
    var auto = (el.getAttribute('autocomplete') || '').toLowerCase();
    var field = tag === 'INPUT' || tag === 'TEXTAREA' || el.isContentEditable;
    var submits = !!form && ((tag === 'BUTTON' && (!el.getAttribute('type') || type === 'submit')) || (tag === 'INPUT' && (type === 'submit' || type === 'image')));
    return {
      tag: tag.toLowerCase(),
      role: roleOf(el),
      name: cut(nameOf(el), 200),
      type: tag === 'INPUT' ? type : '',
      href: tag === 'A' && el.href ? String(el.href) : '',
      submits: submits,
      formPost: !!form && String(form.method || '').toLowerCase() === 'post',
      formPassword: !!form && !!form.querySelector('input[type=password]'),
      password: tag === 'INPUT' && type === 'password',
      card: field && (auto.indexOf('cc-') === 0 || /\b(cc-?num|cc-?csc|cc-?exp|card.?number|kart.?no|kart.?num|cvv|cvc|cvv2|iban)\b|kredi.?kart|card/i.test(words)),
      code: field && (auto === 'one-time-code' || /\b(otp|totp|2fa|mfa)\b|one.?time|verification.?code|doğrulama.?kod|sms.?kod|güvenlik.?kod/i.test(words)),
      otherFrame: false,
      editable: field && !el.disabled && !el.readOnly,
      // A box of many lines outside any form: a chat's message box, where Enter sends.
      composer: field && !form && type !== 'search' && roleOf(el) !== 'searchbox' && (tag === 'TEXTAREA' || el.isContentEditable || el.getAttribute('aria-multiline') === 'true'),
    };
  }
  // Where an element is in the panel's view: its box, and the boxes of the frames it is in.
  function boxOf(el) {
    var rect = el.getBoundingClientRect(), x = rect.left, y = rect.top, win = el.ownerDocument.defaultView;
    while (win && win.frameElement) {
      var frame = win.frameElement, outer = frame.getBoundingClientRect();
      x += outer.left + frame.clientLeft; y += outer.top + frame.clientTop; win = frame.ownerDocument.defaultView;
    }
    return { x: x, y: y, width: rect.width, height: rect.height };
  }
  function interactive(el, style) {
    var tag = el.tagName, role = (el.getAttribute('role') || '').toLowerCase().split(' ')[0];
    if (tag === 'A') return el.hasAttribute('href') || !!ROLES[role] || el.hasAttribute('onclick');
    if (tag === 'BUTTON' || tag === 'SELECT' || tag === 'TEXTAREA' || tag === 'SUMMARY') return true;
    if (tag === 'INPUT') return (el.type || '').toLowerCase() !== 'hidden';
    if (ROLES[role]) return true;
    if (el.isContentEditable && !(el.parentElement && el.parentElement.isContentEditable)) return true;
    if (el.hasAttribute('onclick')) return true;
    var tabindex = el.getAttribute('tabindex');
    if (tabindex !== null && Number(tabindex) >= 0 && tag !== 'BODY' && tag !== 'HTML') return true;
    if (style && style.cursor === 'pointer' && tag !== 'LABEL' && tag !== 'BODY') {
      var parent = el.parentElement, outer = parent ? styleOf(parent) : null;
      return !outer || outer.cursor !== 'pointer';
    }
    return false;
  }
  function entryOf(ref, el) {
    var d = describe(el), parts = ['[' + ref + ']', d.role];
    if (d.name) parts.push(JSON.stringify(d.name.slice(0, 120)));
    var tag = el.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA') {
      var type = (el.type || '').toLowerCase();
      if (type === 'checkbox' || type === 'radio') parts.push(el.checked ? 'checked' : 'not checked');
      else if (type === 'password') parts.push(el.value ? 'value=•••• (' + el.value.length + ')' : 'empty');
      else if (type !== 'submit' && type !== 'button' && type !== 'image' && type !== 'reset' && type !== 'file') parts.push(el.value ? 'value=' + JSON.stringify(cut(el.value, 100)) : 'empty');
      if (d.type && d.type !== 'text' && d.role === 'textbox') parts.push('(' + d.type + ')');
    } else if (tag === 'SELECT') {
      var options = Array.prototype.slice.call(el.options, 0, 40).map(function (one) { return (one.selected ? '*' : '') + cut(one.text, 40); });
      parts.push('options: ' + options.join(' | ') + (el.options.length > 40 ? ' | …' : ''));
    } else if (el.isContentEditable) {
      parts.push('value=' + JSON.stringify(cut(el.innerText, 100)));
    }
    if (d.href) { try { var url = new URL(d.href); parts.push('→ ' + (url.origin === location.origin ? url.pathname + url.search : url.host + url.pathname)); } catch (e) {} }
    if (el.disabled || el.getAttribute('aria-disabled') === 'true') parts.push('disabled');
    var expanded = el.getAttribute('aria-expanded'); if (expanded) parts.push(expanded === 'true' ? 'expanded' : 'collapsed');
    if (el.required) parts.push('required');
    if (d.submits) parts.push(d.formPost ? 'sends the form' : 'submits');
    return parts.join(' ');
  }
  function read() {
    var lines = [], line = "", els = [], walked = 0;
    function flush() { var text = line.replace(/\s+/g, ' ').trim(); if (text) lines.push(text); line = ''; }
    function children(node) {
      var list = [];
      if (node.shadowRoot) list = list.concat(Array.prototype.slice.call(node.shadowRoot.childNodes));
      else if (node.tagName === 'SLOT' && node.assignedNodes) list = list.concat(node.assignedNodes({ flatten: true }));
      if (!node.shadowRoot) list = list.concat(Array.prototype.slice.call(node.childNodes));
      return list;
    }
    function walk(node) {
      if (walked++ > 25000) return;
      if (node.nodeType === 3) { line += ' ' + node.nodeValue; return; }
      if (node.nodeType !== 1 || SKIP[node.tagName]) return;
      var el = node, style = styleOf(el);
      if (!shown(el, style)) return;
      var tag = el.tagName, block = style && /^(block|flex|grid|table|table-row|list-item|table-caption|flow-root)$/.test(style.display);
      if (block || tag === 'BR') flush();
      if (tag === 'IFRAME' || tag === 'FRAME') {
        var doc = null; try { doc = el.contentDocument; } catch (e) { doc = null; }
        flush();
        if (doc && doc.body) walk(doc.body);
        else { var host = ''; try { host = new URL(el.src, location.href).host; } catch (e) {} lines.push('[frame from another site' + (host ? ' (' + host + ')' : '') + ': not readable; use browser_screenshot and browser_click_point]'); }
        flush();
        return;
      }
      if (interactive(el, style)) {
        flush();
        els.push(el);
        lines.push(entryOf(op.read + '.' + (els.length - 1), el));
        if (!el.querySelector || !el.querySelector(CONTROLS)) return;
      } else if (/^H[1-6]$/.test(tag)) { flush(); line = '#'.repeat(Number(tag[1])) + ' '; }
      else if (tag === 'LI') { flush(); line = '- '; }
      else if (tag === 'IMG' && el.alt && el.alt.trim()) line += ' [image: ' + cut(el.alt, 80) + '] ';
      var list = children(el);
      for (var i = 0; i < list.length; i += 1) walk(list[i]);
      if (tag === 'TD' || tag === 'TH') line += ' |';
      if (block) flush();
    }
    if (document.body) walk(document.body);
    flush();
    return { lines: lines, els: els };
  }
  var state = globalThis.__pyn;
  function element(read, index) {
    if (!state || state.read !== read) return null;
    var el = state.els[index];
    return el && el.isConnected ? el : null;
  }
  function deepActive(doc) {
    var el = doc.activeElement;
    while (el) {
      if (el.shadowRoot && el.shadowRoot.activeElement) { el = el.shadowRoot.activeElement; continue; }
      if ((el.tagName === 'IFRAME' || el.tagName === 'FRAME')) { var inner = null; try { inner = el.contentDocument; } catch (e) { inner = null; } if (inner && inner.activeElement) { el = inner.activeElement; continue; } }
      break;
    }
    return el;
  }
  switch (op.op) {
    case 'read': {
      // Read on from where the last part ended: only in the read it is of. A page loaded since has none, and is read anew.
      if (op.from > 0) {
        if (state && state.read === op.read && typeof state.text === 'string') return { text: state.text.slice(op.from, op.from + op.max), total: state.text.length, controls: state.els.length };
        return { stale: true };
      }
      var made = read();
      var text = made.lines.join('\n');
      globalThis.__pyn = { read: op.read, els: made.els, text: text };
      return { text: text.slice(0, op.max), total: text.length, controls: made.els.length };
    }
    case 'target': {
      var el = element(op.read, op.index);
      if (!el) return { stale: true };
      if (op.scroll) el.scrollIntoView({ block: 'center', inline: 'center', behavior: 'instant' });
      var box = boxOf(el), d = describe(el);
      var local = el.getBoundingClientRect(), cx = local.left + local.width / 2, cy = local.top + local.height / 2;
      var hit = el.ownerDocument.elementFromPoint(cx, cy);
      while (hit && hit.shadowRoot) { var deeper = hit.shadowRoot.elementFromPoint(cx, cy); if (!deeper || deeper === hit) break; hit = deeper; }
      var label = hit && hit.closest && hit.closest('label');
      var covered = !hit || !(hit === el || el.contains(hit) || (hit.contains && hit.contains(el)) || (label && label.control === el) || (el.getRootNode && el.getRootNode().host && el.getRootNode().host.contains(hit)));
      return { box: box, element: d, covered: covered, cover: covered && hit ? cut(nameOf(hit) || hit.tagName.toLowerCase(), 80) : '', view: { width: window.innerWidth, height: window.innerHeight } };
    }
    case 'focus': {
      var field = element(op.read, op.index);
      if (!field) return { stale: true };
      field.focus();
      if (op.clear) {
        if (typeof field.select === 'function' && (field.tagName === 'INPUT' || field.tagName === 'TEXTAREA')) field.select();
        else if (field.isContentEditable) { var range = field.ownerDocument.createRange(); range.selectNodeContents(field); var sel = field.ownerDocument.defaultView.getSelection(); sel.removeAllRanges(); sel.addRange(range); }
      }
      return { element: describe(field), focused: deepActive(document) === field };
    }
    case 'value': {
      var one = element(op.read, op.index);
      if (!one) return { stale: true };
      var d2 = describe(one);
      var value = one.isContentEditable ? one.innerText : one.value;
      return { value: d2.password ? (value ? '•'.repeat(Math.min(String(value).length, 32)) : '') : cut(value, 300) };
    }
    case 'select': {
      var list = element(op.read, op.index);
      if (!list) return { stale: true };
      if (list.tagName !== 'SELECT') return { notSelect: true, element: describe(list) };
      var wanted = op.values.map(function (one) { return String(one).toLocaleLowerCase('tr').trim(); });
      var chosen = [];
      Array.prototype.forEach.call(list.options, function (option) {
        var hit = wanted.indexOf(option.text.toLocaleLowerCase('tr').trim()) >= 0 || wanted.indexOf(String(option.value).toLocaleLowerCase('tr').trim()) >= 0;
        if (list.multiple) option.selected = hit;
        else if (hit && !chosen.length) { list.value = option.value; }
        if (hit) chosen.push(option.text);
      });
      if (chosen.length) { list.dispatchEvent(new Event('input', { bubbles: true })); list.dispatchEvent(new Event('change', { bubbles: true })); }
      return { chosen: chosen, element: describe(list) };
    }
    case 'active': {
      // With what is written in it, unless it is a secret: the card of a message about to go says what goes.
      var focus = deepActive(document), said = describe(focus);
      var written = said && said.editable && !said.password && !said.card && !said.code ? (focus.isContentEditable ? focus.innerText : focus.value) : '';
      return { element: said, text: cut(written || '', 500) };
    }
    case 'point': {
      var doc = document, x = op.x, y = op.y, at = null;
      for (var depth = 0; depth < 8; depth += 1) {
        at = doc.elementFromPoint(x, y);
        while (at && at.shadowRoot) { var inner = at.shadowRoot.elementFromPoint(x, y); if (!inner || inner === at) break; at = inner; }
        if (at && (at.tagName === 'IFRAME' || at.tagName === 'FRAME')) {
          var frameDoc = null; try { frameDoc = at.contentDocument; } catch (e) { frameDoc = null; }
          var outer = at.getBoundingClientRect();
          if (!frameDoc) { var host = ''; try { host = new URL(at.src, location.href).host; } catch (e) {} return { element: { tag: 'iframe', role: 'frame', name: 'a frame of ' + (host || 'another site'), type: '', href: '', submits: false, formPost: false, formPassword: false, password: false, card: false, code: false, otherFrame: true, editable: false } }; }
          x -= outer.left + at.clientLeft; y -= outer.top + at.clientTop; doc = frameDoc; continue;
        }
        break;
      }
      if (!at) return { element: null };
      var target = at.closest ? at.closest('a[href],button,input,select,textarea,summary,label,[role],[onclick]') || at : at;
      return { element: describe(target) };
    }
    case 'unmark': {
      if (globalThis.__pynMark) { globalThis.__pynMark.remove(); globalThis.__pynMark = null; }
      return {};
    }
    case 'mark': {
      var root = document.documentElement;
      if (!root) return {};
      if (globalThis.__pynMark) { globalThis.__pynMark.remove(); globalThis.__pynMark = null; }
      var box = document.createElement('div');
      var shadow = box.attachShadow({ mode: 'closed' });
      var ring = document.createElement('div');
      ring.style.cssText = 'position:fixed;pointer-events:none;z-index:2147483647;border:3px solid #FEC104;border-radius:6px;box-shadow:0 0 0 4px rgba(254,193,4,0.35);left:' + (op.x - 4) + 'px;top:' + (op.y - 4) + 'px;width:' + (op.width + 2) + 'px;height:' + (op.height + 2) + 'px;transition:opacity 300ms;';
      shadow.appendChild(ring);
      box.style.cssText = 'all:initial;position:fixed;left:0;top:0;width:0;height:0;pointer-events:none;z-index:2147483647;';
      root.appendChild(box);
      // Held while the person is asked about the step; otherwise shown a moment before the click, as a hand moving there.
      if (op.hold) { globalThis.__pynMark = box; return {}; }
      setTimeout(function () { ring.style.opacity = '0'; }, 700);
      setTimeout(function () { box.remove(); }, 1100);
      return {};
    }
    case 'images': {
      var found = new Map();
      Array.prototype.forEach.call(document.images, function (img) {
        var src = img.currentSrc || img.src;
        if (!src || src.indexOf('data:') === 0) return;
        var w = img.naturalWidth, h = img.naturalHeight;
        if (w < 64 || h < 64) return;
        var link = img.closest('a[href]');
        var full = link && /\.(jpe?g|png|webp|gif|avif|bmp|tiff?)(\?|#|$)/i.test(link.href) ? link.href : '';
        var url = full || src;
        if (found.has(url)) return;
        var rect = img.getBoundingClientRect();
        found.set(url, { url: url, width: w, height: h, alt: cut(img.alt || img.title || '', 100), shown: rect.width > 0 && rect.height > 0 });
      });
      // In the page's order: "the pictures of the first two pages" are the ones seen first.
      return { images: Array.from(found.values()).slice(0, 150) };
    }
    case 'has': {
      var body = document.body ? document.body.innerText || '' : '';
      return { has: body.toLocaleLowerCase('tr').indexOf(String(op.text).toLocaleLowerCase('tr')) >= 0 };
    }
    case 'view': {
      var scroller = document.scrollingElement || document.documentElement;
      return { top: scroller ? scroller.scrollTop : 0, height: window.innerHeight, total: scroller ? scroller.scrollHeight : 0, width: window.innerWidth };
    }
  }
  return null;
}`;

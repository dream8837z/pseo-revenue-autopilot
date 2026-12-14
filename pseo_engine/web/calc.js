/* pseo shell + .calc field behaviour (plan 3.3, P-07/P-08). Runs before the widget scripts. */
(function () {
  'use strict';
  var doc = document;
  // theme toggle (state: saved > prefers-color-scheme > light)
  var tb = doc.querySelector('.theme-toggle');
  if (tb) {
    var saved = null;
    try { saved = localStorage.getItem('ygg-theme'); } catch (e) {}
    var cur = saved || (window.matchMedia && matchMedia('(prefers-color-scheme:dark)').matches ? 'dark' : 'light');
    tb.setAttribute('aria-pressed', String(cur === 'dark'));
    tb.addEventListener('click', function () {
      cur = cur === 'dark' ? 'light' : 'dark';
      doc.documentElement.setAttribute('data-theme', cur);
      tb.setAttribute('aria-pressed', String(cur === 'dark'));
      try { localStorage.setItem('ygg-theme', cur); } catch (e) {}
    });
  }
  var nav = doc.querySelector('.ygg-nav');
  if (nav) {
    var c = nav.querySelector('[aria-current]');
    if (c && c.scrollIntoView) c.scrollIntoView({ inline: 'center', block: 'nearest' });
    var ends = function () { nav.classList.toggle('is-end', nav.scrollLeft + nav.clientWidth >= nav.scrollWidth - 2); };
    nav.addEventListener('scroll', ends, { passive: true });
    ends();
  }
  function track(name, params) {
    if (typeof window.gtag === 'function') window.gtag('event', name, params || {});
  }
  doc.addEventListener('click', function (e) {
    var a = e.target.closest && e.target.closest('a');
    if (!a) return;
    if (a.closest('.aff-box')) {
      var box = a.closest('.aff-box');
      track('aff_click', { placement: box.getAttribute('data-aff-placement') || '', category: box.getAttribute('data-aff-category') || '', page_type: doc.body.getAttribute('data-page-type') || '' });
    } else if (a.closest('.ygg-nav,.ygg-footer')) {
      track('nav_click', { label: a.textContent.trim(), area: a.closest('.ygg-nav') ? 'header' : 'footer' });
    } else if (a.hasAttribute('data-card')) {
      track('card_click', { slug: a.getAttribute('data-card') });
    }
  });
  // R-13 search events (search.js is a byte-identical DS copy, so results are read from its list)
  var searchTimer = null;
  doc.addEventListener('input', function (e) {
    var box = e.target && e.target.closest && e.target.closest('[data-ygg-search]');
    if (!box) return;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(function () {
      var q = (e.target.value || '').trim();
      if (!q) return;
      var n = box.querySelectorAll('.ygg-search__opt:not(.ygg-search__all)').length;
      track('search', { q_len: q.length, results: n });
      if (!n) track('search_no_result', { q: q.slice(0, 30).replace(/[0-9]/g, '#') });
    }, 800);
  });

  // ---- .calc fields
  var desc = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');
  function rawGet(el) { return desc.get.call(el); }
  function rawSet(el, v) { desc.set.call(el, v); }
  function halfWidth(s) { return s.replace(/[０-９．]/g, function (ch) { return String.fromCharCode(ch.charCodeAt(0) - 0xFEE0); }); }
  function small(s) {
    var t = 0, m, re = /(\d+(?:\.\d+)?)?([천백십])/g, units = { '천': 1000, '백': 100, '십': 10 }, last = 0;
    while ((m = re.exec(s))) { t += parseFloat(m[1] || '1') * units[m[2]]; last = re.lastIndex; }
    var rest = s.slice(last).replace(/[^0-9.]/g, '');
    return t + (rest ? parseFloat(rest) : 0);
  }
  function koNum(s) {
    var total = 0, i = s.indexOf('억'), rest = s;
    if (i >= 0) { total += parseFloat(s.slice(0, i) || '1') * 1e8; rest = s.slice(i + 1); }
    if (!rest) return total;
    var hasMan = rest.indexOf('만') >= 0;
    var v = small(rest.replace('만', ''));
    if (hasMan || (i >= 0 && /[천백십]/.test(rest))) v *= 1e4;
    return total + v;
  }
  function clean(s) { return halfWidth(String(s == null ? '' : s)).replace(/[,\s원%$]/g, '').replace(/USD/gi, ''); }
  // F-01: a period field reads '30년' as 360 (data-unit="month") and '18개월' as 1.5 (data-unit="year").
  // Anything else returns null: the text stays as typed and validate() reports it (never silently stripped).
  var PERIOD_Y = /^(\d+(?:\.\d+)?)(?:년|y|yrs?|years?)(?:(\d+)(?:개월|달|m|mos?|months?))?$/i;
  var PERIOD_M = /^(\d+(?:\.\d+)?)(?:개월|달|m|mos?|months?)$/i;
  function parsePeriod(s, unit) {
    if (s === '' || /^(\d+\.?\d*|\.\d+)$/.test(s)) return s;
    var m = PERIOD_Y.exec(s), months;
    if (m) months = parseFloat(m[1]) * 12 + (m[2] ? parseFloat(m[2]) : 0);
    else if ((m = PERIOD_M.exec(s))) months = parseFloat(m[1]);
    else return null;
    var v = unit === 'year' ? months / 12 : months;
    return String(Math.round(v * 100) / 100);
  }
  function normalize(s, kind, unit) {
    s = clean(s);
    if (kind === 'period') { var p = parsePeriod(s, unit); return p === null ? '' : p; }
    if (/[억만천백십]/.test(s)) { var n = koNum(s); return isFinite(n) ? String(Math.round(n * 100) / 100) : ''; }
    if (kind === 'rate') {
      s = s.replace(/[^0-9.]/g, '');
      var dot = s.indexOf('.');
      if (dot >= 0) s = s.slice(0, dot + 1) + s.slice(dot + 1).replace(/\./g, '');
      return s;
    }
    return s.replace(/[^0-9.]/g, '').replace(/\.(?=.*\.)/g, '');
  }
  function format(v, kind) {
    if (kind !== 'money' || v === '') return v;
    var parts = v.split('.');
    return parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (parts.length > 1 ? '.' + parts[1] : '');
  }
  // what the field shows: formatted value, or the raw text when a period cannot be read (validate() explains)
  function display(v, kind, unit) {
    if (kind === 'period' && parsePeriod(clean(v), unit) === null) return String(v);
    return format(normalize(v, kind, unit), kind);
  }
  function digitsRight(s, pos) { return s.slice(pos).replace(/[^0-9.]/g, '').length; }
  function caretFor(s, n) {
    var count = 0;
    for (var i = s.length; i > 0; i--) { if (count === n) return i; if (/[0-9.]/.test(s[i - 1])) count++; }
    return count === n ? 0 : 0;
  }
  var ERR_ICON = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path d="M12 9v4M12 17h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/></svg>';
  function setError(el, msg) {
    var id = el.id + '-err', p = doc.getElementById(id);
    var hint = el.id + '-hint';
    if (!msg) {
      if (p) p.remove();
      el.removeAttribute('aria-invalid');
      if (doc.getElementById(hint)) el.setAttribute('aria-describedby', hint); else el.removeAttribute('aria-describedby');
      return;
    }
    // F-11: the message sits right under its own input (before the unit hint and chips), tied by aria-describedby
    if (!p) { p = doc.createElement('p'); p.className = 'err'; p.id = id; }
    if (p.previousElementSibling !== el) el.insertAdjacentElement('afterend', p);
    p.innerHTML = ERR_ICON + '<span></span>';
    p.lastChild.textContent = msg;
    el.setAttribute('aria-invalid', 'true');
    el.setAttribute('aria-describedby', (doc.getElementById(hint) ? hint + ' ' : '') + id);
  }
  function validate(el) {
    var kind = el.getAttribute('data-kind'), v = el.value, ko = doc.documentElement.lang !== 'en';
    if (el.hasAttribute('data-optional') && clean(rawGet(el)) === '') return '';
    if (kind === 'period') return validatePeriod(el, ko);
    if (v === '' || !isFinite(Number(v))) return ko ? '숫자를 입력해 주세요.' : 'Enter a number.';
    if (kind === 'money' && el.hasAttribute('data-zero-ok') && Number(v) < 0) return ko ? '0 이상의 금액을 입력해 주세요.' : 'Enter an amount of 0 or more.';
    if (kind === 'money' && !el.hasAttribute('data-zero-ok') && Number(v) <= 0) return ko ? '0보다 큰 금액을 입력해 주세요.' : 'Enter an amount greater than 0.';
    var min = el.getAttribute('data-min');
    if (kind === 'count' && min !== null && Number(v) < Number(min)) return ko ? min + ' 이상의 숫자를 입력해 주세요.' : 'Enter a number of ' + min + ' or more.';
    return '';
  }
  function validatePeriod(el, ko) {
    var unit = el.getAttribute('data-unit') === 'year' ? 'year' : 'month', raw = clean(rawGet(el));
    if (raw === '') return ko ? '숫자를 입력해 주세요.' : 'Enter a number.';
    var p = parsePeriod(raw, unit);
    if (p === null || !isFinite(Number(p))) {
      if (!ko) return unit === 'month' ? 'Enter the term in months, like 360, or in years, like 30y.' : 'Enter the term in years, like 10, or in months, like 18m.';
      return unit === 'month' ? "기간은 360처럼 개월 수로, 또는 '30년'처럼 입력해 주세요." : "기간은 10처럼 년 수로, 또는 '18개월'처럼 입력해 주세요.";
    }
    var n = Number(p), lo = el.getAttribute('data-min'), hi = el.getAttribute('data-max');
    if ((lo !== null && n < Number(lo)) || (hi !== null && n > Number(hi))) {
      var a = lo === null ? 0 : Number(lo), b = hi === null ? '' : Number(hi);
      if (!ko) return 'Enter a term between ' + a + ' and ' + b + (unit === 'month' ? ' months.' : ' years.');
      return a + '~' + b + (unit === 'month' ? '개월' : '년') + ' 사이로 입력해 주세요.';
    }
    return '';
  }
  var fields = doc.querySelectorAll('input[data-kind]');
  Array.prototype.forEach.call(fields, function (el) {
    var kind = el.getAttribute('data-kind'), unit = el.getAttribute('data-unit');
    Object.defineProperty(el, 'value', {
      configurable: true,
      get: function () { return normalize(rawGet(this), kind, unit); },
      set: function (v) { rawSet(this, display(v, kind, unit)); }
    });
    rawSet(el, display(rawGet(el), kind, unit));
    // a period typed with words ('30년 6개월') is shown in the field's unit once the user is done with it
    function settle() { if (kind === 'period' && rawGet(el) !== display(rawGet(el), kind, unit)) rawSet(el, display(rawGet(el), kind, unit)); }
    el.addEventListener('blur', function () { settle(); setError(el, validate(el)); });
    el.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); settle(); setError(el, validate(el)); el.dispatchEvent(new Event('input', { bubbles: true })); }
    });
    el.addEventListener('paste', function (e) {
      var t = (e.clipboardData || window.clipboardData);
      if (!t) return;
      e.preventDefault();
      el.value = t.getData('text');
      el.dispatchEvent(new Event('input', { bubbles: true }));
    });
  });
  // capture phase: reformat before the widget listeners read the value
  doc.addEventListener('input', function (e) {
    var el = e.target;
    if (!el || !el.hasAttribute || !el.hasAttribute('data-kind')) return;
    var kind = el.getAttribute('data-kind'), shown = rawGet(el), pos = el.selectionStart == null ? shown.length : el.selectionStart;
    var right = digitsRight(shown, pos), next = display(shown, kind, el.getAttribute('data-unit'));
    // F-01: while a period is being typed with words (IME '년', '30년 6개월') the text is left alone;
    // the widget already reads the parsed value, and blur/Enter rewrite it in the field's unit
    if (kind === 'period' && /[^0-9.]/.test(clean(shown))) next = shown;
    if (next !== shown) {
      rawSet(el, next);
      var c = caretFor(next, right);
      try { el.setSelectionRange(c, c); } catch (err) {}
    }
    if (el.getAttribute('aria-invalid') === 'true' && !validate(el)) setError(el, '');
  }, true);
  // P-08: widget result tables render at most once per animation frame. Field events inside a
  // [data-widget] are held here (after the reformat listener above) and replayed once per frame.
  var raf = window.requestAnimationFrame ? window.requestAnimationFrame.bind(window) : function (f) { return setTimeout(f, 16); };
  var held = [], replaying = false;
  window.__yggCalcFrames = 0;
  doc.addEventListener('input', function (e) {
    if (replaying) return;
    var el = e.target, root = el && el.closest && el.closest('[data-widget]');
    if (!root) return;
    e.stopImmediatePropagation();
    for (var i = 0; i < held.length; i++) { if (held[i].root === root) { held[i].el = el; return; } }
    held.push({ root: root, el: el });
    if (held.length > 1) return;
    raf(function () {
      var batch = held; held = [];
      window.__yggCalcFrames += 1;
      replaying = true;
      try {
        batch.forEach(function (h) { h.el.dispatchEvent(new Event('input', { bubbles: true })); });
      } finally { replaying = false; }
    });
  }, true);
  // chips: set a value, keep focus on the input
  doc.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('.chip[data-chip-for]');
    if (!b) return;
    var el = doc.getElementById(b.getAttribute('data-chip-for'));
    if (!el) return;
    el.value = b.getAttribute('data-value');
    el.dispatchEvent(new Event('input', { bubbles: true }));
    setError(el, '');
    el.focus();
  });
  // F-11: a widget whose fields fail validate() shows '—' in every result slot, never a number computed from a
  // substituted value ('0원'). Runs on the document after the widget's own listeners (replayed input, change).
  function invalidField(root) {
    var f = root.querySelectorAll('input[data-kind]');
    for (var i = 0; i < f.length; i++) { if (validate(f[i])) return f[i]; }
    return null;
  }
  function dashIfInvalid(root) {
    if (!invalidField(root)) { root.removeAttribute('data-invalid'); return false; }
    root.setAttribute('data-invalid', '');
    Array.prototype.forEach.call(root.querySelectorAll('[data-out]'), function (o) { o.textContent = '\u2014'; });
    return true;
  }
  // F-04: below 768px the result can sit under the fold, so a change looks like nothing happened. While the user
  // works in a widget and its main result is off screen (or behind the 100px anchor-ad stub), a one-line summary is
  // pinned to the top edge (the header is not sticky there, the anchor ad is at the bottom). Tapping it brings the
  // result into view (no smooth scroll under prefers-reduced-motion). Fixed and out of flow: no layout shift.
  var mm = function (q) { return window.matchMedia ? window.matchMedia(q) : { matches: false }; };
  var narrow = mm('(max-width:767px)'), still = mm('(prefers-reduced-motion:reduce)');
  var AD_STUB = 100, peek = null, peekRoot = null;
  function peekParts(root) {
    var box = root.querySelector('.metric-box.highlight') || root.querySelector('.metric-box');
    var val = box && box.querySelector('.metric-value');
    if (!val) return null;
    return { box: box, val: val, lab: box.querySelector('.metric-label'), target: root.querySelector('.result-strip') || box };
  }
  function peekBar() {
    if (peek) return peek;
    var ko = doc.documentElement.lang !== 'en';
    peek = doc.createElement('button');
    peek.type = 'button';
    peek.className = 'result-peek';
    peek.hidden = true;
    // a visual copy for sighted touch users; screen readers already hear the polite result sentence
    peek.setAttribute('aria-hidden', 'true');
    peek.tabIndex = -1;
    peek.innerHTML = '<span class="result-peek__text"><span class="result-peek__label"></span> <span class="result-peek__value"></span></span><span class="result-peek__go"></span>';
    peek.lastChild.textContent = ko ? '결과 보기' : 'See result';
    // keep focus in the field until the tap lands (a focusout would hide the bar first)
    peek.addEventListener('mousedown', function (e) { e.preventDefault(); });
    peek.addEventListener('click', function () {
      var parts = peekRoot && peekParts(peekRoot), act = doc.activeElement;
      hidePeek();
      // close the on-screen keyboard so the result is not left under it
      if (act && act !== doc.body && act.blur) act.blur();
      if (parts) parts.target.scrollIntoView({ block: 'center', behavior: still.matches ? 'auto' : 'smooth' });
    });
    doc.body.appendChild(peek);
    return peek;
  }
  function hidePeek() { if (peek) peek.hidden = true; peekRoot = null; }
  function inView(el) {
    var r = el.getBoundingClientRect();
    return r.top >= 0 && r.bottom <= window.innerHeight - AD_STUB;
  }
  function updatePeek(root) {
    var parts = peekParts(root), act = doc.activeElement;
    if (!narrow.matches || !parts || !act || !root.contains(act) || inView(parts.val)) { hidePeek(); return; }
    var bar = peekBar();
    bar.querySelector('.result-peek__label').textContent = parts.lab ? parts.lab.textContent.trim() : '';
    bar.querySelector('.result-peek__value').textContent = parts.val.textContent.trim();
    bar.hidden = false;
    // never cover the field being typed in
    if (act.getBoundingClientRect().top < bar.getBoundingClientRect().bottom) { hidePeek(); return; }
    peekRoot = root;
  }
  function afterWidget(e) {
    var root = e.target && e.target.closest && e.target.closest('[data-widget]');
    if (!root) return;
    dashIfInvalid(root);
    updatePeek(root);
  }
  doc.addEventListener('input', afterWidget);
  doc.addEventListener('change', afterWidget);
  window.addEventListener('scroll', function () { if (peekRoot) updatePeek(peekRoot); }, { passive: true });
  doc.addEventListener('focusout', function (e) {
    var to = e.relatedTarget;
    if (!peekRoot || (to && (to === peek || peekRoot.contains(to)))) return;
    hidePeek();
  });
  // one polite sentence 600ms after the last input
  Array.prototype.forEach.call(doc.querySelectorAll('[data-widget]'), function (root) {
    var live = doc.createElement('p');
    live.className = 'sr-only';
    live.setAttribute('aria-live', 'polite');
    root.appendChild(live);
    var timer = null;
    root.addEventListener('input', function () {
      clearTimeout(timer);
      timer = setTimeout(function () {
        var box = root.querySelector('.metric-box.highlight') || root.querySelector('.metric-box');
        if (!box) return;
        var lab = box.querySelector('.metric-label'), val = box.querySelector('.metric-value');
        if (!lab || !val) return;
        live.textContent = lab.textContent.trim() + ' ' + val.textContent.trim();
        track('calc_complete', { calc_id: root.getAttribute('data-widget'), category: doc.body.getAttribute('data-category') || '' });
      }, 600);
    });
  });
  // query-string restore for deep-linked / shared widget conditions (runs synchronously before widget init/bundles)
  if (location.search) {
    var qs = new URLSearchParams(location.search), qw = doc.querySelector('[data-widget]');
    if (qw) Array.prototype.forEach.call(qw.querySelectorAll('input[name],select[name]'), function (f) {
      var qv = qs.get(f.name);
      if (qv !== null) f.value = qv;
    });
  }
  // .share-bar link and summary copy
  doc.addEventListener('click', function (e) {
    var btn = e.target.closest && e.target.closest('[data-share-copy]');
    if (!btn) return;
    var bar = btn.closest('.share-bar'), st = bar && bar.querySelector('.share-bar__status');
    var ko = doc.documentElement.lang !== 'en', mode = btn.getAttribute('data-share-copy'), txt = '';
    if (mode === 'url') {
      var sp = new URLSearchParams(), w = doc.querySelector('[data-widget]');
      if (w) Array.prototype.forEach.call(w.querySelectorAll('input[name],select[name]'), function (f) {
        var v = f.value;
        if (v !== '' && f.name) sp.set(f.name, v);
      });
      var q = sp.toString();
      txt = location.origin + location.pathname + (q ? '?' + q : '');
    } else {
      var h1 = doc.querySelector('h1'), lines = [h1 ? h1.textContent.trim() : doc.title];
      Array.prototype.forEach.call(doc.querySelectorAll('[data-widget] .metric-box'), function (b) {
        var l = b.querySelector('.metric-label'), v = b.querySelector('.metric-value');
        if (l && v) lines.push(l.textContent.trim() + ': ' + v.textContent.trim());
      });
      txt = lines.join('\n') + '\n' + location.href;
    }
    var msg = mode === 'url' ? (ko ? '조건 링크를 복사했어요.' : 'Link copied.') : (ko ? '결과 요약을 복사했어요.' : 'Summary copied.');
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(txt).catch(function () {});
    } else {
      var ta = doc.createElement('textarea');
      ta.value = txt; doc.body.appendChild(ta); ta.select();
      try { doc.execCommand('copy'); } catch (err) {}
      ta.remove();
    }
    if (st) st.textContent = msg;
  });
})();

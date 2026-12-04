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
    if (!p) { p = doc.createElement('p'); p.className = 'err'; p.id = id; el.parentNode.appendChild(p); }
    p.innerHTML = ERR_ICON + '<span></span>';
    p.lastChild.textContent = msg;
    el.setAttribute('aria-invalid', 'true');
    el.setAttribute('aria-describedby', (doc.getElementById(hint) ? hint + ' ' : '') + id);
  }
  function validate(el) {
    var kind = el.getAttribute('data-kind'), v = el.value, ko = doc.documentElement.lang !== 'en';
    if (kind === 'period') return validatePeriod(el, ko);
    if (v === '' || !isFinite(Number(v))) return ko ? '숫자를 입력해 주세요.' : 'Enter a number.';
    if (kind === 'money' && Number(v) <= 0) return ko ? '0보다 큰 금액을 입력해 주세요.' : 'Enter an amount greater than 0.';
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
})();

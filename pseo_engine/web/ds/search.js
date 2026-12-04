/* YGG search combobox - original (WS-1), plan 3.5. Copies must be byte-identical.
 * Markup: <div class="ygg-search" data-ygg-search [data-index="url1,url2"] [data-home="/pseo-revenue-autopilot/"]>
 *           <label for="q">...</label><input id="q" class="ygg-search__input" type="text"></div>
 * Hub pages only: [data-hub-index="/assets/ds/hub-search-index.json"] adds the hub service entries (optional
 * keyword field k, svc = shown under '다른 서비스' when nothing matches). Without it behaviour is unchanged.
 */
(function () {
  'use strict';
  var DEFAULT_INDEX = ['/pseo-revenue-autopilot/search-index.json', '/devtool-ai-utility-autopilot/search-index.json',
    '/passive-income-microsaas-autopilot/search-index.json'];
  var SYN_URL = '/assets/ds/search_synonyms.json';
  var HOME = '/pseo-revenue-autopilot/';
  var SITE_LABEL = { devtool: 'ToolForge', microsaas: 'WealthStack' };
  var CHO = ['ㄱ','ㄲ','ㄴ','ㄷ','ㄸ','ㄹ','ㅁ','ㅂ','ㅃ','ㅅ','ㅆ','ㅇ','ㅈ','ㅉ','ㅊ','ㅋ','ㅌ','ㅍ','ㅎ'];
  var MAX = 8;
  var uid = 0;

  function norm(s) {
    return String(s || '').normalize('NFC').toLowerCase().replace(/[\s·‧・\-_.]/g, '');
  }
  function chosung(s) {
    var out = '';
    for (var i = 0; i < s.length; i++) {
      var c = s.charCodeAt(i);
      out += (c >= 0xac00 && c <= 0xd7a3) ? CHO[Math.floor((c - 0xac00) / 588)] : s[i];
    }
    return out;
  }
  function allCho(s) { return s.length > 0 && /^[ㄱ-ㅎ]+$/.test(s); }
  function stripNum(s) {
    return s.replace(/[0-9][0-9,.]*\s*(억|천만|백만|만|천)?\s*(원|%|개월|년|세)?/g, ' ')
      .replace(/(^|\s)(원|만원|%|개월|년)(?=\s|$)/g, ' ').trim();
  }

  function Search(root) {
    this.root = root;
    this.input = root.querySelector('input');
    this.home = root.getAttribute('data-home') || HOME;
    this.indexUrls = (root.getAttribute('data-index') || '').split(',').filter(Boolean);
    if (!this.indexUrls.length) this.indexUrls = DEFAULT_INDEX;
    var hubIndex = root.getAttribute('data-hub-index');
    if (hubIndex) this.indexUrls = this.indexUrls.concat([hubIndex]);
    this.items = null; this.syn = {}; this.loading = null; this.active = -1; this.escCount = 0; this.options = [];
    var id = 'ygg-sb-' + (++uid);
    var inp = this.input;
    inp.setAttribute('role', 'combobox');
    inp.setAttribute('aria-expanded', 'false');
    inp.setAttribute('aria-controls', id);
    inp.setAttribute('aria-autocomplete', 'list');
    inp.setAttribute('autocomplete', 'off');
    inp.setAttribute('enterkeyhint', 'search');
    if (!inp.getAttribute('placeholder')) inp.setAttribute('placeholder', '예: 연봉 실수령액, 전세대출');
    this.list = document.createElement('ul');
    this.list.id = id; this.list.className = 'ygg-search__list'; this.list.setAttribute('role', 'listbox');
    this.list.hidden = true;
    this.live = document.createElement('div');
    this.live.className = 'sr-only'; this.live.setAttribute('aria-live', 'polite');
    root.appendChild(this.list); root.appendChild(this.live);
    var self = this;
    inp.addEventListener('focus', function () { self.load(); });
    inp.addEventListener('input', function () { self.escCount = 0; self.load().then(function () { self.render(); }); });
    inp.addEventListener('keydown', function (e) { self.key(e); });
    document.addEventListener('pointerdown', function (e) { if (!root.contains(e.target)) self.close(); });
    if (window.visualViewport) window.visualViewport.addEventListener('resize', function () { self.fit(); });
  }

  Search.prototype.load = function () {
    var self = this;
    if (this.loading) return this.loading;
    var get = function (u) { return fetch(u, { credentials: 'same-origin' }).then(function (r) { if (!r.ok) throw r.status; return r.json(); }); };
    this.loading = Promise.all([
      Promise.all(this.indexUrls.map(function (u) { return get(u).catch(function () { return null; }); })),
      get(this.root.getAttribute('data-synonyms') || SYN_URL).catch(function () { return {}; })
    ]).then(function (res) {
      var ok = res[0].filter(Boolean);
      self.syn = res[1] || {};
      if (!ok.length) { self.failed = true; self.items = []; return; }
      self.items = [];
      ok.forEach(function (arr) { (arr || []).forEach(function (it) {
        if (!it || !it.t || !it.u) return;
        var n = norm(it.t + ' ' + (it.c || '') + ' ' + (it.k || ''));
        self.items.push({ t: it.t, u: it.u, c: it.c || '', site: it.site || '', lang: it.lang || '', n: n, cho: chosung(n),
          svc: !!it.svc });
      }); });
    });
    return this.loading;
  };

  Search.prototype.expand = function (q) {
    var out = [q];
    var self = this;
    Object.keys(this.syn).forEach(function (k) {
      var group = [k].concat(self.syn[k]).map(norm);
      if (group.indexOf(q) >= 0 || group.some(function (g) { return g && q.indexOf(g) >= 0; })) {
        group.forEach(function (g) { if (out.indexOf(g) < 0) out.push(g); });
      }
    });
    return out;
  };

  Search.prototype.match = function (raw) {
    var q = norm(raw);
    if (!q) return [];
    var items = this.items || [];
    if (allCho(q)) return items.filter(function (it) { return it.cho.indexOf(q) >= 0; });
    var terms = this.expand(q);
    var scored = [];
    items.forEach(function (it) {
      var best = -1;
      terms.forEach(function (t, i) {
        var p = it.n.indexOf(t);
        if (p >= 0) { var s = (i === 0 ? 1000 : 500) - p * 2 - it.n.length * 0.1; if (s > best) best = s; }
      });
      if (best >= 0) scored.push([best, it]);
    });
    scored.sort(function (a, b) { return b[0] - a[0]; });
    var res = scored.map(function (x) { return x[1]; });
    if (!res.length) {
      var s = norm(stripNum(String(raw)));
      if (s && s !== q) return this.match(s);
    }
    return res;
  };

  Search.prototype.group = function (it) { return SITE_LABEL[it.site] || it.c || '기타'; };

  Search.prototype.render = function () {
    var q = this.input.value;
    var list = this.list;
    list.innerHTML = '';
    this.options = []; this.active = -1;
    this.input.removeAttribute('aria-activedescendant');
    if (!q.trim()) { this.close(); return; }
    if (this.failed) {
      list.appendChild(this.option('전체 목록 → 계산기 홈', this.home, 'ygg-search__all'));
      return this.open(0);
    }
    var hits = this.match(q).slice(0, MAX - 1);
    var res = hits;
    if (!hits.length) {
      var li = document.createElement('li');
      li.className = 'ygg-search__empty'; li.setAttribute('role', 'presentation');
      li.textContent = "검색 결과가 없어요. '연봉'이나 '전세대출'로 찾아보세요.";
      list.appendChild(li);
      res = (this.items || []).filter(function (it) { return it.svc; }).slice(0, MAX - 1);
    }
    var groups = {}, order = [];
    var self = this;
    res.forEach(function (it) { var g = self.group(it); if (!groups[g]) { groups[g] = []; order.push(g); } groups[g].push(it); });
    order.forEach(function (g) {
      var wrap = document.createElement('li'); wrap.setAttribute('role', 'presentation');
      var ul = document.createElement('ul'); ul.setAttribute('role', 'group'); ul.setAttribute('aria-label', g);
      var lab = document.createElement('span'); lab.className = 'ygg-search__group'; lab.setAttribute('aria-hidden', 'true'); lab.textContent = g;
      wrap.appendChild(lab);
      groups[g].forEach(function (it) {
        var o = self.option(it.t, it.u); if (it.lang && it.lang !== 'ko') o.setAttribute('lang', it.lang); ul.appendChild(o);
      });
      wrap.appendChild(ul); list.appendChild(wrap);
    });
    list.appendChild(this.option('모든 결과 보기 → 계산기 홈', this.home, 'ygg-search__all'));
    this.open(hits.length);
  };

  Search.prototype.option = function (text, url, cls) {
    var li = document.createElement('li');
    li.setAttribute('role', 'option'); li.id = this.list.id + '-o' + this.options.length;
    li.className = 'ygg-search__opt' + (cls ? ' ' + cls : ''); li.setAttribute('data-url', url);
    li.setAttribute('aria-selected', 'false'); li.textContent = text;
    li.addEventListener('click', function () { window.location.href = url; });
    this.options.push(li);
    return li;
  };

  Search.prototype.open = function (n) {
    this.list.hidden = false;
    this.input.setAttribute('aria-expanded', 'true');
    this.live.textContent = '결과 ' + n + '개';
    this.fit();
  };
  Search.prototype.close = function () {
    this.list.hidden = true;
    this.input.setAttribute('aria-expanded', 'false');
    this.input.removeAttribute('aria-activedescendant');
    this.active = -1;
  };
  Search.prototype.fit = function () {
    var vv = window.visualViewport;
    if (!vv || this.list.hidden) { this.list.style.maxHeight = ''; return; }
    var bottom = this.input.getBoundingClientRect().bottom;
    var avail = vv.height - bottom - 8;
    this.list.style.maxHeight = Math.max(88, Math.min(avail, 352, window.innerHeight * 0.5)) + 'px';
  };
  Search.prototype.move = function (d) {
    if (!this.options.length) return;
    if (this.active >= 0) this.options[this.active].setAttribute('aria-selected', 'false');
    this.active = (this.active + d + this.options.length) % this.options.length;
    var o = this.options[this.active];
    o.setAttribute('aria-selected', 'true');
    this.input.setAttribute('aria-activedescendant', o.id);
    if (o.scrollIntoView) o.scrollIntoView({ block: 'nearest' });
  };
  Search.prototype.key = function (e) {
    var k = e.key;
    if (k === 'ArrowDown' || k === 'ArrowUp') {
      e.preventDefault();
      if (this.list.hidden && this.input.value.trim()) this.render();
      this.move(k === 'ArrowDown' ? 1 : -1);
    } else if (k === 'Enter') {
      var o = this.options[this.active >= 0 ? this.active : 0];
      if (!this.list.hidden && o) { e.preventDefault(); window.location.href = o.getAttribute('data-url'); }
    } else if (k === 'Escape') {
      e.preventDefault();
      if (!this.list.hidden) { this.close(); this.escCount = 1; }
      else { this.input.value = ''; this.escCount = 0; }
    } else { this.load(); }
  };

  function init() {
    var nodes = document.querySelectorAll('[data-ygg-search]');
    for (var i = 0; i < nodes.length; i++) if (!nodes[i].yggSearch) nodes[i].yggSearch = new Search(nodes[i]);
  }
  window.YggSearch = { init: init, norm: norm, chosung: chosung };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();

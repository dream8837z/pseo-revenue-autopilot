// YGG throttled Web Vitals runner (plan 2.1 full-mode subset; L-13, L-15). WS-2 local tool.
// Usage: node scripts/measure_vitals.js --base http://127.0.0.1:8766 --runs 3 --out after.json PATH...
// Mobile: 390x844, DSF 1, cache disabled, Lighthouse mobile throttle
//   (latency 150 ms, down 209715 B/s, up 96000 B/s, CPU x4). Desktop: 1280x800, no throttle, 1 run.
// Output rows follow the 2.1 schema: {path, transfer, first_party, third_party, third_party_hosts[], requests,
//   render_blocking, lcp_ms, lcp_element, lcp_image_bytes, image_bytes_total, font_bytes, dom_nodes, cls, tbt_ms,
//   inp_ms, height_390} with medians over runs plus per-run arrays.
const { chromium } = require('playwright');
const fs = require('fs');

const args = process.argv.slice(2);
const opt = { base: 'http://127.0.0.1:8766', runs: 3, out: null, paths: [] };
for (let i = 0; i < args.length; i++) {
  if (args[i] === '--base') opt.base = args[++i].replace(/\/$/, '');
  else if (args[i] === '--runs') opt.runs = parseInt(args[++i], 10);
  else if (args[i] === '--out') opt.out = args[++i];
  else opt.paths.push(args[i]);
}
const AD_HOSTS = ['googletagmanager.com', 'google-analytics.com', 'googlesyndication.com', 'daumcdn.net'];

const INIT = () => {
  window.__v = { lcp: 0, lcpEl: '', lcpUrl: '', cls: 0, long: [], fcp: 0, ev: [] };
  new PerformanceObserver(l => { for (const e of l.getEntries()) { window.__v.lcp = e.startTime;
    const el = e.element; window.__v.lcpUrl = e.url || '';
    window.__v.lcpEl = el ? (el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/\s+/)[0] : '')) : ''; } })
    .observe({ type: 'largest-contentful-paint', buffered: true });
  new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__v.cls += e.value; })
    .observe({ type: 'layout-shift', buffered: true });
  new PerformanceObserver(l => { for (const e of l.getEntries()) window.__v.long.push([e.startTime, e.duration]); })
    .observe({ type: 'longtask', buffered: true });
  new PerformanceObserver(l => { for (const e of l.getEntries()) if (e.name === 'first-contentful-paint') window.__v.fcp = e.startTime; })
    .observe({ type: 'paint', buffered: true });
  new PerformanceObserver(l => { for (const e of l.getEntries()) if (e.interactionId) window.__v.ev.push([e.name, e.duration]); })
    .observe({ type: 'event', buffered: true, durationThreshold: 16 });
};

async function one(browser, path, mobile, interact) {
  const ctx = await browser.newContext(mobile
    ? { viewport: { width: 390, height: 844 }, deviceScaleFactor: 1, isMobile: true, hasTouch: true, colorScheme: 'light' }
    : { viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1, colorScheme: 'light' });
  await ctx.addInitScript(INIT);
  const page = await ctx.newPage();
  const cdp = await ctx.newCDPSession(page);
  await cdp.send('Network.enable');
  await cdp.send('Network.setCacheDisabled', { cacheDisabled: true });
  if (mobile) {
    await cdp.send('Network.emulateNetworkConditions', { offline: false, latency: 150, downloadThroughput: 209715, uploadThroughput: 96000 });
    await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });
  }
  const reqs = {}; const t0 = Date.now();
  cdp.on('Network.requestWillBeSent', e => { reqs[e.requestId] = Object.assign(reqs[e.requestId] || {}, { url: e.request.url, t: Date.now() - t0 }); });
  cdp.on('Network.responseReceived', e => { (reqs[e.requestId] = reqs[e.requestId] || {}).type = e.type; });
  cdp.on('Network.loadingFinished', e => { (reqs[e.requestId] = reqs[e.requestId] || {}).bytes = e.encodedDataLength; });
  await page.goto(opt.base + path, { waitUntil: 'load', timeout: 60000 });
  await page.waitForTimeout(mobile ? 3000 : 1000);
  let inp = null;
  if (interact) {
    const amt = await page.$('input[data-kind="money"]');
    if (amt) {
      await amt.click(); await amt.press('End');
      await page.keyboard.type('123', { delay: 60 });
      const chips = await page.$$('.chip');
      for (const c of chips.slice(0, 2)) { await c.click(); await page.waitForTimeout(150); }
      await page.waitForTimeout(500);
      inp = await page.evaluate(() => window.__v.ev.reduce((m, e) => Math.max(m, e[1]), 0));
    }
  }
  const m = await page.evaluate(() => {
    const v = window.__v; const fcp = v.fcp || 0;
    const tbt = v.long.filter(([s]) => s >= fcp).reduce((a, [, d]) => a + Math.max(0, d - 50), 0);
    return { lcp_ms: Math.round(v.lcp), lcp_element: v.lcpEl, lcp_url: v.lcpUrl, cls: +v.cls.toFixed(4), tbt_ms: Math.round(tbt), fcp_ms: Math.round(fcp),
      dom_nodes: document.getElementsByTagName('*').length, height: document.documentElement.scrollHeight,
      render_blocking: document.head.querySelectorAll('link[rel=stylesheet]:not([media=print]):not([onload]),script[src]:not([async]):not([defer]):not([type=module])').length };
  });
  const origin = new URL(opt.base).host;
  let fp = 0, tp = 0, n = 0, img = 0, font = 0, lcpImg = 0; const hosts = new Set(); const early3p = new Set();
  for (const r of Object.values(reqs)) {
    if (!r.url || r.url.startsWith('data:') || r.bytes == null) continue;
    n++; const h = new URL(r.url).host;
    if (h === origin) fp += r.bytes; else { tp += r.bytes; hosts.add(h); if (r.t <= m.fcp_ms && !AD_HOSTS.some(a => h.endsWith(a))) early3p.add(h); }
    if (r.type === 'Image') img += r.bytes;
    if (r.type === 'Font') font += r.bytes;
    if (m.lcp_url && r.url === m.lcp_url) lcpImg = r.bytes;
  }
  await ctx.close();
  return Object.assign(m, { transfer: fp + tp, first_party: fp, third_party: tp, third_party_hosts: [...hosts],
    third_party_before_fcp: [...early3p], requests: n, image_bytes_total: img, font_bytes: font, lcp_image_bytes: lcpImg, inp_ms: inp });
}

const med = a => { const s = a.filter(x => x != null).sort((x, y) => x - y); if (!s.length) return null; const k = s.length >> 1; return s.length % 2 ? s[k] : (s[k - 1] + s[k]) / 2; };
const iqrRatio = a => { const s = a.filter(x => x != null).sort((x, y) => x - y); if (s.length < 3) return 0;
  const q = p => s[Math.min(s.length - 1, Math.floor(p * (s.length - 1)))]; const md = med(s); return md ? (q(0.75) - q(0.25)) / md : 0; };

(async () => {
  const browser = await chromium.launch();
  const rows = [];
  for (const path of opt.paths) {
    const runs = [];
    for (let i = 0; i < opt.runs; i++) runs.push(await one(browser, path, true, true));
    // plan 2.1: IQR/median > 20% on a time metric -> 5 more runs
    if (['lcp_ms', 'tbt_ms'].some(k => iqrRatio(runs.map(r => r[k])) > 0.2))
      for (let i = 0; i < 5; i++) runs.push(await one(browser, path, true, true));
    const desk = await one(browser, path, false, false);
    const last = runs[runs.length - 1];
    const row = { path, transfer: med(runs.map(r => r.transfer)), first_party: med(runs.map(r => r.first_party)),
      third_party: med(runs.map(r => r.third_party)), third_party_hosts: last.third_party_hosts, third_party_before_fcp: last.third_party_before_fcp,
      requests: med(runs.map(r => r.requests)), render_blocking: last.render_blocking,
      lcp_ms: med(runs.map(r => r.lcp_ms)), lcp_element: last.lcp_element, lcp_image_bytes: last.lcp_image_bytes,
      image_bytes_total: med(runs.map(r => r.image_bytes_total)), font_bytes: med(runs.map(r => r.font_bytes)),
      dom_nodes: last.dom_nodes, cls: med(runs.map(r => r.cls)), tbt_ms: med(runs.map(r => r.tbt_ms)),
      inp_ms: med(runs.map(r => r.inp_ms)), height_390: last.height, fcp_ms: med(runs.map(r => r.fcp_ms)),
      desktop_1280_lcp_ms: desk.lcp_ms, desktop_1280_cls: desk.cls,
      runs: runs.length, per_run: { lcp_ms: runs.map(r => r.lcp_ms), tbt_ms: runs.map(r => r.tbt_ms), cls: runs.map(r => r.cls), inp_ms: runs.map(r => r.inp_ms) } };
    rows.push(row);
    console.log(`${path}: LCP ${row.lcp_ms}ms (${row.lcp_element}) CLS ${row.cls} TBT ${row.tbt_ms}ms INP ${row.inp_ms}ms fp ${row.first_party}B req ${row.requests} rb ${row.render_blocking} dom ${row.dom_nodes} desk LCP ${row.desktop_1280_lcp_ms}ms runs ${row.runs}`);
  }
  await browser.close();
  if (opt.out) fs.writeFileSync(opt.out, JSON.stringify(rows, null, 1));
})().catch(e => { console.error(e); process.exit(2); });

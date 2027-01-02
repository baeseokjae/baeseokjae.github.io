import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { once } from 'node:events';

// No HTTP listener or external page: a disposable Chromium process speaks CDP over pipes.
const scratch = process.env.TMPDIR;
assert(scratch, 'Set TMPDIR to the assigned writable scratch directory');
const profile = mkdtempSync(join(scratch, 'coordinate-chromium-'));
const html = readFileSync(new URL('./grid.html', import.meta.url));
const child = spawn(process.env.CHROMIUM || 'chromium', [
  '--headless', '--remote-debugging-pipe', `--user-data-dir=${profile}`,
  '--disable-background-networking', '--disable-component-update', '--disable-sync',
  '--disable-dev-shm-usage', '--no-first-run', '--no-default-browser-check', 'about:blank',
], { stdio: ['ignore', 'ignore', 'inherit', 'pipe', 'pipe'] });
const exited = once(child, 'exit');
const pending = new Map();
let buffer = '', next = 0, sessionId;
child.stdio[4].setEncoding('utf8').on('data', data => {
  buffer += data;
  let end;
  while ((end = buffer.indexOf('\0')) >= 0) {
    const m = JSON.parse(buffer.slice(0, end));
    buffer = buffer.slice(end + 1);
    const p = pending.get(m.id);
    if (p) {
      pending.delete(m.id);
      clearTimeout(p.timer);
      if (m.error) p.reject(new Error(`${p.method}: ${JSON.stringify(m.error)}`));
      else p.resolve(m.result);
    }
  }
});
function cdp(method, params = {}, session = sessionId) {
  const id = ++next;
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      pending.delete(id);
      reject(new Error(`Timed out: ${method}`));
    }, 10000);
    pending.set(id, {method, resolve, reject, timer});
    child.stdio[3].write(JSON.stringify({id, method, params, sessionId: session}) + '\0');
  });
}
async function evaluate(fn, ...args) {
  const r = await cdp('Runtime.evaluate', {expression: `(${fn})(...${JSON.stringify(args)})`,
    returnByValue: true, awaitPromise: true});
  if (r.exceptionDetails) throw new Error(JSON.stringify(r.exceptionDetails));
  return r.result.value;
}
const geometry = () => evaluate(() => ({
  viewportCss: [innerWidth, innerHeight], scrollCss: [scrollX, scrollY], dpr: devicePixelRatio,
  visualViewport: [visualViewport.offsetLeft, visualViewport.offsetTop, visualViewport.scale],
  rects: Object.fromEntries(Array.from(document.querySelectorAll('button'), b => {
    const {x, y, width, height} = b.getBoundingClientRect();
    return [b.id, [x, y, width, height]];
  })),
}));
const w = 640, h = 420;
const dims = b => [b.readUInt32BE(16), b.readUInt32BE(20)];
const expectedCenter = (g, id) => {
  const [x, y, width, height] = g.rects[id];
  return [x + width / 2, y + height / 2];
};
const captureCases = [
  {name: 'identity-1x', dpr: 1, scroll: 0, id: 'A1', authoredCenter: [120, 80]},
  {name: 'viewport-2x', dpr: 2, scroll: 0, id: 'A1', authoredCenter: [120, 80]},
  {name: 'resized-crop-2x', dpr: 2, scroll: 0, id: 'B2', authoredCenter: [240, 160],
    crop: [60, 60, 400, 260], final: [300, 260]},
  {name: 'scrolled-viewport-2x', dpr: 2, scroll: 80, id: 'A2', authoredCenter: [120, 80]},
  {name: 'stale-after-grid-shift', dpr: 2, scroll: 0, id: 'B2', authoredCenter: [240, 160], shift: true},
  {name: 'fresh-after-grid-shift', dpr: 2, scroll: 0, id: 'B2', authoredCenter: [360, 160], preShift: true},
];

try {
  const startedAt = new Date().toISOString();
  const browser = await cdp('Browser.getVersion');
  const {targetId} = await cdp('Target.createTarget', {url: 'about:blank'});
  ({sessionId} = await cdp('Target.attachToTarget', {targetId, flatten: true}));
  await cdp('Page.enable');
  const frame = (await cdp('Page.getFrameTree')).frameTree.frame.id;
  const cases = [];
  for (const c of captureCases) {
    await cdp('Emulation.setDeviceMetricsOverride', {width: w, height: h, deviceScaleFactor: c.dpr, mobile: false});
    await cdp('Page.setDocumentContent', {frameId: frame, html: html.toString('utf8')});
    await evaluate(async (scroll, preShift) => {
      scrollTo(0, scroll);
      if (preShift) document.getElementById('grid').style.left = '190px';
      await document.fonts.ready;
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
    }, c.scroll, c.preShift || false);
    const atCapture = await geometry();
    assert.deepEqual(atCapture.viewportCss, [w, h]);
    assert.deepEqual(atCapture.scrollCss, [0, c.scroll]);
    assert.deepEqual(atCapture.visualViewport, [0, 0, 1]);
    assert.equal(atCapture.dpr, c.dpr);
    assert.deepEqual(expectedCenter(atCapture, c.id), c.authoredCenter);
    const {data} = await cdp('Page.captureScreenshot', {format: 'png', fromSurface: true, captureBeyondViewport: false});
    const sourceDimensions = dims(Buffer.from(data, 'base64'));
    assert.deepEqual(await geometry(), atCapture, 'Layout must remain stable during capture');
    const crop = c.crop || [0, 0, w, h];
    const final = c.final || sourceDimensions;
    const bitmap = await evaluate(async (png, crop, final, red, viewport) => {
      const img = new Image();
      img.src = 'data:image/png;base64,' + png;
      await img.decode();
      const [bw, bh] = final, [ox, oy, cw, ch] = crop;
      const canvas = document.createElement('canvas');
      canvas.width = bw; canvas.height = bh;
      const ctx = canvas.getContext('2d', {willReadFrequently: true});
      ctx.imageSmoothingEnabled = false;
      const sx = img.naturalWidth / viewport[0], sy = img.naturalHeight / viewport[1];
      ctx.drawImage(img, ox * sx, oy * sy, cw * sx, ch * sy, 0, 0, bw, bh);
      const rgba = ctx.getImageData(0, 0, bw, bh).data;
      let n = 0, xsum = 0, ysum = 0;
      for (let i = 0; i < bw * bh; i++) {
        const j = 4 * i;
        if (rgba[j] === red && rgba[j + 1] === 180 && rgba[j + 2] === 103 && rgba[j + 3] === 255) {
          n++; xsum += i % bw + 0.5; ysum += Math.floor(i / bw) + 0.5;
        }
      }
      return {pixels: n, point: n ? [xsum / n, ysum / n] : null, png: canvas.toDataURL('image/png').split(',')[1]};
    }, data, crop, final, 20 + 10 * ((Number(c.id[1]) - 1) * 4 + 'ABCD'.indexOf(c.id[0])), [w, h]);
    assert(bitmap.point, `Marker absent from ${c.name}`);
    const image = Buffer.from(c.crop ? bitmap.png : data, 'base64');
    const [bw, bh] = dims(image);
    assert.deepEqual([bw, bh], final);
    if (process.env.CALIBRATION_PNG_DIR) writeFileSync(join(process.env.CALIBRATION_PNG_DIR, `${c.name}.png`), image);
    if (c.shift) await evaluate(() => { document.getElementById('grid').style.left = '190px'; });
    const atReplay = await geometry();
    const liveCenter = expectedCenter(atReplay, c.id);
    const [u, v] = bitmap.point, [ox, oy, cw, ch] = crop;
    const points = {
      raw: [u, v], deviceScaleDivision: [u / c.dpr, v / c.dpr],
      measuredCropMap: [ox + u * cw / bw, oy + v * ch / bh],
    };
    const frameValid = JSON.stringify(atReplay) === JSON.stringify(atCapture);
    const methods = {};
    for (const [method, p] of Object.entries(points)) {
      const elementFromPointId = await evaluate((x, y) =>
        document.elementFromPoint(x, y)?.closest('button')?.id ?? null, ...p);
      let dispatched = null;
      if (frameValid) {
        await evaluate(() => { window.clicks.length = 0; });
        for (const type of ['mousePressed', 'mouseReleased']) {
          await cdp('Input.dispatchMouseEvent', {type, x: p[0], y: p[1], button: 'left', clickCount: 1});
        }
        dispatched = await evaluate(() => window.clicks.at(-1) ?? null);
        assert.equal(dispatched?.id ?? null, elementFromPointId, `${c.name} ${method}: mouse and hit test disagree`);
        if (dispatched) assert(dispatched.trusted);
      }
      methods[method] = {pointCss: p, offsetFromLiveCenterCss: p.map((n, i) => n - liveCenter[i]),
        elementFromPointId, dispatched};
    }
    cases.push({name: c.name, expectedId: c.id, capturedAt: atCapture, replayedAt: atReplay,
      centerAtCaptureCss: c.authoredCenter, liveCenterCss: liveCenter, sourceBitmapPx: sourceDimensions,
      contentRectViewportCss: crop, finalBitmapPx: [bw, bh], bitmapPointPx: bitmap.point,
      markerPixelCount: bitmap.pixels, frameValid, action: frameValid ? 'map' : 'recapture', methods});
  }
  const [identity, dpr, crop, scroll, stale, fresh] = cases;
  const hits = (c, method) => c.methods[method].elementFromPointId === c.expectedId;
  assert(Object.keys(identity.methods).every(m => hits(identity, m)));
  assert(cases.filter(c => c.frameValid).every(c => hits(c, 'measuredCropMap')));
  assert(!hits(dpr, 'raw') && hits(dpr, 'deviceScaleDivision'));
  assert(!hits(crop, 'raw') && !hits(crop, 'deviceScaleDivision') && hits(crop, 'measuredCropMap'));
  assert(hits(scroll, 'deviceScaleDivision'));
  assert(!stale.frameValid && !hits(stale, 'measuredCropMap') && stale.methods.measuredCropMap.dispatched === null);
  assert(fresh.frameValid && hits(fresh, 'measuredCropMap'));
  const output = {startedAt, completedAt: new Date().toISOString(), browser, node: process.version,
    platform: `${process.platform}/${process.arch}`, fixture: 'grid.html',
    pointerUnits: 'main-frame viewport CSS pixels', pointConvention: 'pixel-edge coordinates; centroid adds 0.5 to pixel indices',
    offsetConvention: 'candidate minus current target center, componentwise in viewport CSS pixels',
    hitNullConvention: 'no ancestor button; may be body, background, or outside viewport', cases};
  const json = JSON.stringify(output, null, 2) + '\n';
  if (process.argv[2]) writeFileSync(process.argv[2], json);
  else process.stdout.write(json);
} finally {
  child.kill('SIGTERM');
  try { await exited; }
  finally { rmSync(profile, {recursive: true, force: true}); }
}

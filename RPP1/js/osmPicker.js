// Interactive Map Picker (OSM Street / Satellite / Hybrid) & WYSIWYG Cropper for Page 9 of RPP.1
// Pure HTML5 Canvas (Zero external JS/CSS libraries)
// - Pan, zoom (buttons, scroll wheel, 2-finger pinch), tap to place target pin
// - Crops exactly what is visible inside the 486:326 Page 9 frame
// - Draws target house marker, top-right North arrow, and dynamic scale bar

(function (global) {
  const TILE_SIZE = 256;
  const EARTH_CIRC = 40075016.68557849;
  const OUTPUT_W = 972; // 2x of MAP_BOX (486 x 326)
  const OUTPUT_H = 652;
  const FRAME_ASPECT = OUTPUT_W / OUTPUT_H;

  // Default center: Lopburi / Central Thailand
  let lastLat = 14.7995;
  let lastLon = 100.6534;
  let lastZoom = 14;
  let lastLayer = 'osm'; // 'osm' | 'sat' | 'hybrid'

  const LAYERS = {
    osm: {
      name: 'ถนน (OSM)',
      urls: [(z, x, y) => `https://tile.openstreetmap.org/${z}/${x}/${y}.png`],
      credit: '© OpenStreetMap contributors',
    },
    sat: {
      name: 'ดาวเทียม',
      urls: [(z, x, y) => `https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/${z}/${y}/${x}`],
      credit: 'Imagery © Esri, Maxar, Earthstar Geographics',
    },
    hybrid: {
      name: 'ดาวเทียม+ชื่อถนน',
      urls: [
        (z, x, y) => `https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/${z}/${y}/${x}`,
        (z, x, y) => `https://services.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/${z}/${y}/${x}`,
        (z, x, y) => `https://services.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/${z}/${y}/${x}`,
      ],
      credit: 'Imagery & Labels © Esri',
    },
  };

  function clampLat(lat) {
    return Math.max(-85.0511, Math.min(85.0511, lat));
  }

  function clampZoom(z) {
    return Math.max(5, Math.min(18, z));
  }

  function latLonToWorldPx(lat, lon, zoom) {
    const scale = TILE_SIZE * Math.pow(2, zoom);
    const x = ((lon + 180) / 360) * scale;
    const sinLat = Math.sin((clampLat(lat) * Math.PI) / 180);
    const y = (0.5 - Math.log((1 + sinLat) / (1 - sinLat)) / (4 * Math.PI)) * scale;
    return { x, y };
  }

  function worldPxToLatLon(x, y, zoom) {
    const scale = TILE_SIZE * Math.pow(2, zoom);
    const lon = (x / scale) * 360 - 180;
    const n = Math.PI - (2 * Math.PI * y) / scale;
    const lat = (180 / Math.PI) * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n)));
    return { lat, lon };
  }

  function metersPerPx(lat, zoom) {
    return (EARTH_CIRC * Math.cos((lat * Math.PI) / 180)) / (TILE_SIZE * Math.pow(2, zoom));
  }

  // Shared tile cache keyed by URL
  const tileCache = new Map();

  function loadTileByUrl(url, onReady) {
    const existing = tileCache.get(url);
    if (existing) return existing;

    const img = new Image();
    img.crossOrigin = 'anonymous';
    const entry = { img, loaded: false, failed: false };
    tileCache.set(url, entry);

    img.onload = () => {
      entry.loaded = true;
      if (onReady) onReady();
    };
    img.onerror = () => {
      entry.failed = true;
      if (onReady) onReady();
    };
    img.src = url;
    return entry;
  }

  function loadTilePromiseByUrl(url) {
    const existing = tileCache.get(url);
    if (existing && existing.loaded) return Promise.resolve(existing.img);

    return new Promise((resolve) => {
      const img = new Image();
      img.crossOrigin = 'anonymous';
      const entry = { img, loaded: false, failed: false };
      tileCache.set(url, entry);
      const timer = setTimeout(() => resolve(null), 12000);
      img.onload = () => {
        clearTimeout(timer);
        entry.loaded = true;
        resolve(img);
      };
      img.onerror = () => {
        clearTimeout(timer);
        entry.failed = true;
        resolve(null);
      };
      img.src = url;
    });
  }

  // Compute centered 486:326 crop frame rectangle inside interactive canvas
  function getCropRect(W, H) {
    const padX = Math.max(16, Math.round(W * 0.05));
    const padY = Math.max(16, Math.round(H * 0.06));
    const availW = Math.max(120, W - padX * 2);
    const availH = Math.max(80, H - padY * 2);
    let fw = availW;
    let fh = fw / FRAME_ASPECT;
    if (fh > availH) {
      fh = availH;
      fw = fh * FRAME_ASPECT;
    }
    return {
      x: Math.round((W - fw) / 2),
      y: Math.round((H - fh) / 2),
      w: Math.round(fw),
      h: Math.round(fh),
    };
  }

  // ==================== OVERLAY DRAWING HELPERS ====================
  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.lineTo(x + w - r, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + r);
    ctx.lineTo(x + w, y + h - r);
    ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    ctx.lineTo(x + r, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - r);
    ctx.lineTo(x, y + r);
    ctx.quadraticCurveTo(x, y, x + r, y);
    ctx.closePath();
  }

  function drawTargetMarker(ctx, cx, cy, labelText) {
    ctx.save();
    // Outer pulse ring
    ctx.beginPath();
    ctx.arc(cx, cy, 18, 0, Math.PI * 2);
    ctx.fillStyle = 'rgba(220, 38, 38, 0.24)';
    ctx.fill();
    ctx.lineWidth = 2;
    ctx.strokeStyle = '#dc2626';
    ctx.stroke();

    // Crosshair lines
    ctx.strokeStyle = '#dc2626';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(cx - 24, cy);
    ctx.lineTo(cx - 7, cy);
    ctx.moveTo(cx + 7, cy);
    ctx.lineTo(cx + 24, cy);
    ctx.moveTo(cx, cy - 24);
    ctx.lineTo(cx, cy - 7);
    ctx.moveTo(cx, cy + 7);
    ctx.lineTo(cx, cy + 24);
    ctx.stroke();

    // Red pin + house icon above center
    const py = cy - 6;
    ctx.fillStyle = '#dc2626';
    ctx.strokeStyle = '#ffffff';
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.bezierCurveTo(cx - 16, py - 12, cx - 18, py - 34, cx, py - 34);
    ctx.bezierCurveTo(cx + 18, py - 34, cx + 16, py - 12, cx, cy);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Little white house inside pin
    ctx.fillStyle = '#ffffff';
    ctx.beginPath();
    ctx.moveTo(cx, py - 28);
    ctx.lineTo(cx - 7, py - 21);
    ctx.lineTo(cx + 7, py - 21);
    ctx.closePath();
    ctx.fill();
    ctx.fillRect(cx - 5, py - 21, 10, 7);

    // Label badge below center
    const text = (labelText || 'ที่หมาย (บ้านพัก)').trim();
    ctx.font = 'bold 16px Sarabun, sans-serif';
    const tw = ctx.measureText(text).width;
    const padX = 10;
    const boxW = tw + padX * 2;
    const boxH = 26;
    const bx = cx - boxW / 2;
    const by = cy + 16;

    ctx.fillStyle = 'rgba(255, 255, 255, 0.95)';
    ctx.strokeStyle = '#b91c1c';
    ctx.lineWidth = 1.8;
    roundRect(ctx, bx, by, boxW, boxH, 6);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = '#991b1b';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(text, cx, by + boxH / 2 + 1);
    ctx.restore();
  }

  function drawNorthArrowTopRight(ctx, rightEdgeX, topEdgeY) {
    const cx = rightEdgeX - 48;
    const cy = topEdgeY + 48;
    const r = 30;

    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.fillStyle = 'rgba(255, 255, 255, 0.93)';
    ctx.fill();
    ctx.lineWidth = 2.4;
    ctx.strokeStyle = '#142a42';
    ctx.stroke();

    ctx.beginPath();
    ctx.arc(cx, cy, r - 5, 0, Math.PI * 2);
    ctx.lineWidth = 1;
    ctx.strokeStyle = 'rgba(20, 42, 66, 0.25)';
    ctx.stroke();

    // North red pointer
    ctx.beginPath();
    ctx.moveTo(cx, cy - 20);
    ctx.lineTo(cx - 7.5, cy + 2);
    ctx.lineTo(cx, cy - 3);
    ctx.closePath();
    ctx.fillStyle = '#dc2626';
    ctx.fill();

    ctx.beginPath();
    ctx.moveTo(cx, cy - 20);
    ctx.lineTo(cx + 7.5, cy + 2);
    ctx.lineTo(cx, cy - 3);
    ctx.closePath();
    ctx.fillStyle = '#991b1b';
    ctx.fill();

    // South navy pointer
    ctx.beginPath();
    ctx.moveTo(cx, cy + 18);
    ctx.lineTo(cx - 6.5, cy + 2);
    ctx.lineTo(cx, cy - 3);
    ctx.lineTo(cx + 6.5, cy + 2);
    ctx.closePath();
    ctx.fillStyle = '#142a42';
    ctx.fill();

    ctx.beginPath();
    ctx.arc(cx, cy - 1, 2.3, 0, Math.PI * 2);
    ctx.fillStyle = '#ffffff';
    ctx.fill();

    ctx.font = 'bold 14px Sarabun, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    const badgeW = 64;
    const badgeH = 21;
    ctx.fillStyle = 'rgba(20, 42, 66, 0.92)';
    roundRect(ctx, cx - badgeW / 2, cy + r + 4, badgeW, badgeH, 5);
    ctx.fill();
    ctx.fillStyle = '#ffffff';
    ctx.fillText('N • เหนือ', cx, cy + r + 6);
    ctx.restore();
  }

  function pickNiceMeters(maxMeters) {
    const steps = [50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000];
    let best = steps[0];
    for (const s of steps) {
      if (s <= maxMeters) best = s;
    }
    return best;
  }

  function formatDist(m) {
    return m >= 1000 ? `${(m / 1000).toFixed(m % 1000 === 0 ? 0 : 1)} กม.` : `${m} ม.`;
  }

  function drawDynamicScaleAndCredit(ctx, canvasW, canvasH, mppOut, pinLat, pinLon, creditText) {
    ctx.save();
    const maxBarPx = 220;
    const niceM = pickNiceMeters(maxBarPx * mppOut);
    const barW = Math.max(70, Math.round(niceM / mppOut));
    const x0 = 18;
    const y0 = canvasH - 36;

    ctx.fillStyle = 'rgba(255, 255, 255, 0.92)';
    ctx.strokeStyle = '#cbd5e1';
    ctx.lineWidth = 1;
    roundRect(ctx, x0 - 8, y0 - 20, Math.max(barW + 20, 185), 44, 6);
    ctx.fill();
    ctx.stroke();

    const segs = 4;
    const sw = barW / segs;
    for (let i = 0; i < segs; i++) {
      ctx.fillStyle = i % 2 === 0 ? '#142a42' : '#ffffff';
      ctx.fillRect(x0 + i * sw, y0, sw, 7);
      ctx.strokeStyle = '#142a42';
      ctx.lineWidth = 1.2;
      ctx.strokeRect(x0 + i * sw, y0, sw, 7);
    }

    ctx.fillStyle = '#0f172a';
    ctx.font = 'bold 12px Sarabun, sans-serif';
    ctx.textAlign = 'left';
    ctx.fillText('0', x0, y0 - 5);
    ctx.textAlign = 'right';
    ctx.fillText(formatDist(niceM), x0 + barW, y0 - 5);

    ctx.font = '11px Sarabun, sans-serif';
    ctx.textAlign = 'left';
    ctx.fillStyle = '#475569';
    ctx.fillText(`พิกัด ${pinLat.toFixed(5)}, ${pinLon.toFixed(5)}`, x0, y0 + 20);

    // Bottom-right credit
    const credit = creditText || '© OpenStreetMap contributors';
    ctx.font = '11px sans-serif';
    const cw = ctx.measureText(credit).width + 12;
    ctx.fillStyle = 'rgba(255,255,255,0.88)';
    ctx.fillRect(canvasW - cw - 8, canvasH - 22, cw, 16);
    ctx.fillStyle = '#334155';
    ctx.textAlign = 'right';
    ctx.fillText(credit, canvasW - 14, canvasH - 10);
    ctx.restore();
  }

  // ==================== WYSIWYG CROP RENDERER ====================
  async function renderCroppedViewportMap(opts) {
    const {
      viewLat,
      viewLon,
      viewZoom,
      frameW,
      frameH,
      pinLat,
      pinLon,
      layerKey,
      labelText,
    } = opts;

    const layer = LAYERS[layerKey] || LAYERS.osm;
    // Choose a high-res integer tile zoom >= viewZoom (cap at 18) for crisp A4 output
    const scaleToOut = OUTPUT_W / frameW;
    const idealTileZoom = Math.min(18, Math.max(5, Math.round(viewZoom + Math.log2(Math.max(1, scaleToOut)))));
    const viewMpp = metersPerPx(viewLat, viewZoom);
    const outMpp = viewMpp / scaleToOut;
    const tileMpp = metersPerPx(viewLat, idealTileZoom);
    const tileDrawScale = tileMpp / outMpp;

    const centerWorld = latLonToWorldPx(viewLat, viewLon, idealTileZoom);
    const halfSpanWorldX = (OUTPUT_W / 2) / tileDrawScale;
    const halfSpanWorldY = (OUTPUT_H / 2) / tileDrawScale;

    const minTileX = Math.floor((centerWorld.x - halfSpanWorldX) / TILE_SIZE);
    const maxTileX = Math.floor((centerWorld.x + halfSpanWorldX) / TILE_SIZE);
    const minTileY = Math.floor((centerWorld.y - halfSpanWorldY) / TILE_SIZE);
    const maxTileY = Math.floor((centerWorld.y + halfSpanWorldY) / TILE_SIZE);
    const maxT = Math.pow(2, idealTileZoom);

    const outCanvas = document.createElement('canvas');
    outCanvas.width = OUTPUT_W;
    outCanvas.height = OUTPUT_H;
    const ctx = outCanvas.getContext('2d');
    ctx.fillStyle = '#e5e7eb';
    ctx.fillRect(0, 0, OUTPUT_W, OUTPUT_H);

    const drawTileSize = TILE_SIZE * tileDrawScale;
    let totalLoaded = 0;

    // Render each URL sub-layer in order (base imagery -> overlays)
    for (const urlFn of layer.urls) {
      const jobs = [];
      for (let tx = minTileX; tx <= maxTileX; tx++) {
        for (let ty = minTileY; ty <= maxTileY; ty++) {
          if (ty < 0 || ty >= maxT) continue;
          const wrappedX = ((tx % maxT) + maxT) % maxT;
          const url = urlFn(idealTileZoom, wrappedX, ty);
          jobs.push({ tx, ty, promise: loadTilePromiseByUrl(url) });
        }
      }
      const imgs = await Promise.all(jobs.map((j) => j.promise));
      jobs.forEach((j, idx) => {
        const img = imgs[idx];
        if (!img) return;
        totalLoaded += 1;
        const worldX = j.tx * TILE_SIZE;
        const worldY = j.ty * TILE_SIZE;
        const dx = (worldX - centerWorld.x) * tileDrawScale + OUTPUT_W / 2;
        const dy = (worldY - centerWorld.y) * tileDrawScale + OUTPUT_H / 2;
        ctx.drawImage(img, dx, dy, drawTileSize + 0.6, drawTileSize + 0.6);
      });
    }

    if (totalLoaded === 0) {
      throw new Error('ไม่สามารถโหลดภาพแผนที่ได้ (กรุณาตรวจสอบอินเทอร์เน็ต)');
    }

    // Target marker positioned accurately relative to cropped viewport
    const pinWorld = latLonToWorldPx(pinLat, pinLon, idealTileZoom);
    const pinX = (pinWorld.x - centerWorld.x) * tileDrawScale + OUTPUT_W / 2;
    const pinY = (pinWorld.y - centerWorld.y) * tileDrawScale + OUTPUT_H / 2;
    drawTargetMarker(ctx, pinX, pinY, labelText);

    // North arrow at top-right corner
    drawNorthArrowTopRight(ctx, OUTPUT_W, 0);

    // Dynamic scale bar & credit
    drawDynamicScaleAndCredit(ctx, OUTPUT_W, OUTPUT_H, outMpp, pinLat, pinLon, layer.credit);

    // Crisp outer border
    ctx.strokeStyle = '#142a42';
    ctx.lineWidth = 3;
    ctx.strokeRect(1.5, 1.5, OUTPUT_W - 3, OUTPUT_H - 3);

    return outCanvas.toDataURL('image/png');
  }

  // ==================== INTERACTIVE MODAL UI ====================
  function openOsmPicker(options = {}) {
    const { onSelect, initialLabel = 'ที่หมาย (บ้านพัก)' } = options;

    let viewLat = lastLat;
    let viewLon = lastLon;
    let pinLat = lastLat;
    let pinLon = lastLon;
    let zoom = lastZoom;
    let layerKey = lastLayer;

    // Lock background page scroll so zooming map never moves underlying inputs
    const prevBodyOverflow = document.body.style.overflow;
    const prevHtmlOverflow = document.documentElement.style.overflow;
    document.body.style.overflow = 'hidden';
    document.documentElement.style.overflow = 'hidden';

    const backdrop = document.createElement('div');
    backdrop.className = 'osm-modal-backdrop';
    backdrop.innerHTML = `
      <div class="osm-modal" role="dialog" aria-modal="true" aria-label="เลือกจุดและครอปแผนที่">
        <div class="osm-modal-head">
          <div>
            <div style="font-weight:700; font-size:1rem;">🗺️ เลือกจุดและปรับซูมแผนที่ (ครอปตามกรอบที่เห็น)</div>
            <div style="font-size:0.78rem; color:#cbd5e1;">ลากเลื่อน • ซูมเข้า-ออก • แตะเพื่อย้ายหมุดที่หมาย • เลือกแผนที่ถนนหรือดาวเทียมได้</div>
          </div>
          <button type="button" class="btn btn-ghost-light btn-sm" id="osmBtnClose">✕ ปิด</button>
        </div>

        <div class="osm-toolbar">
          <div class="osm-toolbar-group" role="group" aria-label="เลือกชั้นแผนที่">
            <button type="button" class="btn btn-sm ${layerKey === 'osm' ? 'btn-primary' : ''}" data-layer="osm">🗺️ ถนน</button>
            <button type="button" class="btn btn-sm ${layerKey === 'sat' ? 'btn-primary' : ''}" data-layer="sat">🛰️ ดาวเทียม</button>
            <button type="button" class="btn btn-sm ${layerKey === 'hybrid' ? 'btn-primary' : ''}" data-layer="hybrid">🛰️+🏷️ ผสม</button>
          </div>

          <div class="osm-toolbar-group">
            <button type="button" class="btn btn-sm btn-primary" id="osmBtnGps">📍 GPS</button>
            <button type="button" class="btn btn-sm" id="osmBtnZoomOut" title="ซูมออก">➖</button>
            <span id="osmZoomLabel" class="osm-zoom-badge">Z${zoom}</span>
            <button type="button" class="btn btn-sm" id="osmBtnZoomIn" title="ซูมเข้า">➕</button>
          </div>

          <div class="osm-coord-group">
            <input type="text" id="osmCoordInput" placeholder="14.7995, 100.6534" class="osm-coord-input" />
            <button type="button" class="btn btn-sm" id="osmBtnGoCoord">ไปพิกัด</button>
          </div>
        </div>

        <div class="osm-canvas-wrap">
          <canvas id="osmInteractiveCanvas" class="osm-canvas"></canvas>
          <div class="osm-coord-pill" id="osmCoordPill"></div>
        </div>

        <div class="osm-modal-foot">
          <div class="osm-label-group">
            <label for="osmLabelInput" style="font-size:0.84rem; font-weight:700; white-space:nowrap;">ป้ายที่หมาย:</label>
            <input type="text" id="osmLabelInput" value="${initialLabel.replace(/"/g, '&quot;')}" class="osm-label-input" />
          </div>
          <div style="display:flex; gap:8px; flex-wrap:wrap; flex-shrink:0;">
            <button type="button" class="btn" id="osmBtnCancel">ยกเลิก</button>
            <button type="button" class="btn btn-gold" id="osmBtnConfirm">✓ ครอปตามกรอบใส่หน้า ๙</button>
          </div>
        </div>
      </div>
    `;

    document.body.appendChild(backdrop);

    const canvas = backdrop.querySelector('#osmInteractiveCanvas');
    const ctx = canvas.getContext('2d');
    const coordPill = backdrop.querySelector('#osmCoordPill');
    const coordInput = backdrop.querySelector('#osmCoordInput');
    const zoomLabel = backdrop.querySelector('#osmZoomLabel');
    const labelInput = backdrop.querySelector('#osmLabelInput');
    const confirmBtn = backdrop.querySelector('#osmBtnConfirm');

    function updateZoomBadge() {
      zoomLabel.textContent = `Z${Math.round(zoom)}`;
    }

    function updateCoordUI(syncInput = false) {
      coordPill.textContent = `หมุดที่หมาย: ${pinLat.toFixed(5)}, ${pinLon.toFixed(5)} • ปรับซูมแล้วกดครอปตามกรอบ`;
      if (syncInput && document.activeElement !== coordInput) {
        coordInput.value = `${pinLat.toFixed(5)}, ${pinLon.toFixed(5)}`;
      }
      updateZoomBadge();
    }

    function resizeCanvas() {
      const rect = canvas.parentElement.getBoundingClientRect();
      canvas.width = Math.max(320, Math.floor(rect.width));
      canvas.height = Math.max(260, Math.floor(rect.height));
      drawMap();
    }

    function drawMap() {
      const W = canvas.width;
      const H = canvas.height;
      ctx.fillStyle = '#e2e8f0';
      ctx.fillRect(0, 0, W, H);

      const tileZ = Math.min(18, Math.max(5, Math.round(zoom)));
      const zoomScale = Math.pow(2, zoom - tileZ);
      const center = latLonToWorldPx(viewLat, viewLon, tileZ);
      const halfSpanX = (W / 2) / zoomScale;
      const halfSpanY = (H / 2) / zoomScale;

      const minX = Math.floor((center.x - halfSpanX) / TILE_SIZE);
      const maxX = Math.floor((center.x + halfSpanX) / TILE_SIZE);
      const minY = Math.floor((center.y - halfSpanY) / TILE_SIZE);
      const maxY = Math.floor((center.y + halfSpanY) / TILE_SIZE);
      const maxT = Math.pow(2, tileZ);

      const layer = LAYERS[layerKey] || LAYERS.osm;
      const drawTileSize = TILE_SIZE * zoomScale;

      for (const urlFn of layer.urls) {
        for (let tx = minX; tx <= maxX; tx++) {
          for (let ty = minY; ty <= maxY; ty++) {
            if (ty < 0 || ty >= maxT) continue;
            const wrappedX = ((tx % maxT) + maxT) % maxT;
            const url = urlFn(tileZ, wrappedX, ty);
            const entry = loadTileByUrl(url, drawMap);
            const dx = (tx * TILE_SIZE - center.x) * zoomScale + W / 2;
            const dy = (ty * TILE_SIZE - center.y) * zoomScale + H / 2;
            if (entry && entry.loaded) {
              ctx.drawImage(entry.img, dx, dy, drawTileSize + 0.6, drawTileSize + 0.6);
            } else if (urlFn === layer.urls[0]) {
              ctx.strokeStyle = '#cbd5e1';
              ctx.strokeRect(dx, dy, drawTileSize, drawTileSize);
            }
          }
        }
      }

      // Draw target marker at pinLat, pinLon
      const pinWorld = latLonToWorldPx(pinLat, pinLon, tileZ);
      const px = (pinWorld.x - center.x) * zoomScale + W / 2;
      const py = (pinWorld.y - center.y) * zoomScale + H / 2;
      drawTargetMarker(ctx, px, py, labelInput.value || 'ที่หมาย (บ้านพัก)');

      // Draw WYSIWYG crop frame (exact 486:326 Page 9 aspect ratio) with dark outer mask
      const frame = getCropRect(W, H);
      ctx.save();
      ctx.fillStyle = 'rgba(12, 28, 46, 0.42)';
      ctx.beginPath();
      ctx.rect(0, 0, W, H);
      ctx.rect(frame.x, frame.y, frame.w, frame.h);
      ctx.fill('evenodd');

      ctx.strokeStyle = '#d4a848';
      ctx.lineWidth = 2.5;
      ctx.strokeRect(frame.x, frame.y, frame.w, frame.h);

      // Corner ticks
      const cLen = 18;
      ctx.strokeStyle = '#ffffff';
      ctx.lineWidth = 3;
      const corners = [
        [frame.x, frame.y, 1, 1],
        [frame.x + frame.w, frame.y, -1, 1],
        [frame.x, frame.y + frame.h, 1, -1],
        [frame.x + frame.w, frame.y + frame.h, -1, -1],
      ];
      for (const [cx, cy, sx, sy] of corners) {
        ctx.beginPath();
        ctx.moveTo(cx, cy + sy * cLen);
        ctx.lineTo(cx, cy);
        ctx.lineTo(cx + sx * cLen, cy);
        ctx.stroke();
      }

      // Top-left label on crop frame
      ctx.font = 'bold 12px Sarabun, sans-serif';
      const tag = 'กรอบครอปแผนที่หน้า ๙';
      const tw = ctx.measureText(tag).width + 14;
      ctx.fillStyle = 'rgba(20, 42, 66, 0.88)';
      roundRect(ctx, frame.x + 8, frame.y + 8, tw, 22, 5);
      ctx.fill();
      ctx.fillStyle = '#ffffff';
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(tag, frame.x + 15, frame.y + 19);
      ctx.restore();

      // North arrow preview at top-right inside crop frame
      drawNorthArrowTopRight(ctx, frame.x + frame.w, frame.y);
    }

    // Pan, tap-to-pin, and 2-finger pinch-zoom pointer logic
    const activePointers = new Map();
    let panStartCenter = null;
    let panDownX = 0;
    let panDownY = 0;
    let moved = false;
    let pinchStartDist = 0;
    let pinchStartZoom = zoom;

    function getPointerDist() {
      const pts = Array.from(activePointers.values());
      if (pts.length < 2) return 0;
      return Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
    }

    canvas.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      canvas.setPointerCapture(e.pointerId);
      activePointers.set(e.pointerId, { x: e.clientX, y: e.clientY });

      if (activePointers.size === 1) {
        moved = false;
        panDownX = e.clientX;
        panDownY = e.clientY;
        panStartCenter = latLonToWorldPx(viewLat, viewLon, zoom);
      } else if (activePointers.size === 2) {
        moved = true;
        pinchStartDist = getPointerDist();
        pinchStartZoom = zoom;
      }
    });

    canvas.addEventListener('pointermove', (e) => {
      if (!activePointers.has(e.pointerId)) return;
      e.preventDefault();
      activePointers.set(e.pointerId, { x: e.clientX, y: e.clientY });

      if (activePointers.size === 2 && pinchStartDist > 0) {
        const curDist = getPointerDist();
        const deltaZ = Math.log2(curDist / pinchStartDist);
        zoom = clampZoom(pinchStartZoom + deltaZ);
        updateZoomBadge();
        drawMap();
      } else if (activePointers.size === 1 && panStartCenter) {
        const dx = e.clientX - panDownX;
        const dy = e.clientY - panDownY;
        if (Math.abs(dx) > 5 || Math.abs(dy) > 5) moved = true;
        if (moved) {
          const next = worldPxToLatLon(panStartCenter.x - dx, panStartCenter.y - dy, zoom);
          viewLat = clampLat(next.lat);
          viewLon = next.lon;
          drawMap();
        }
      }
    });

    const handlePointerEnd = (e) => {
      if (!activePointers.has(e.pointerId)) return;
      const wasSingle = activePointers.size === 1;
      activePointers.delete(e.pointerId);

      if (wasSingle && !moved && e.type === 'pointerup') {
        const rect = canvas.getBoundingClientRect();
        const cx = e.clientX - rect.left;
        const cy = e.clientY - rect.top;
        const center = latLonToWorldPx(viewLat, viewLon, zoom);
        const target = worldPxToLatLon(center.x + (cx - canvas.width / 2), center.y + (cy - canvas.height / 2), zoom);
        pinLat = clampLat(target.lat);
        pinLon = target.lon;
        updateCoordUI(true);
        drawMap();
      } else if (activePointers.size === 1) {
        // Reset pan anchor smoothly after lifting 1 finger from pinch
        const rem = Array.from(activePointers.values())[0];
        panDownX = rem.x;
        panDownY = rem.y;
        panStartCenter = latLonToWorldPx(viewLat, viewLon, zoom);
      }
    };

    canvas.addEventListener('pointerup', handlePointerEnd);
    canvas.addEventListener('pointercancel', handlePointerEnd);

    // Wheel zoom (prevent page scroll/zoom)
    canvas.addEventListener('wheel', (e) => {
      e.preventDefault();
      e.stopPropagation();
      const step = e.deltaY < 0 ? 1 : -1;
      const nextZ = clampZoom(Math.round(zoom) + step);
      if (nextZ !== zoom) {
        zoom = nextZ;
        updateZoomBadge();
        drawMap();
      }
    }, { passive: false });

    // Prevent wheel/pinch bubbling on backdrop
    backdrop.addEventListener('wheel', (e) => {
      if (e.target === backdrop) e.preventDefault();
    }, { passive: false });

    // Layer switcher buttons
    backdrop.querySelectorAll('button[data-layer]').forEach((btn) => {
      btn.addEventListener('click', () => {
        layerKey = btn.dataset.layer;
        backdrop.querySelectorAll('button[data-layer]').forEach((b) => {
          b.classList.toggle('btn-primary', b === btn);
        });
        drawMap();
      });
    });

    // Zoom buttons (do not touch coordInput so input stays completely steady)
    backdrop.querySelector('#osmBtnZoomIn').addEventListener('click', () => {
      zoom = clampZoom(Math.round(zoom) + 1);
      updateZoomBadge();
      drawMap();
    });
    backdrop.querySelector('#osmBtnZoomOut').addEventListener('click', () => {
      zoom = clampZoom(Math.round(zoom) - 1);
      updateZoomBadge();
      drawMap();
    });
    labelInput.addEventListener('input', drawMap);

    backdrop.querySelector('#osmBtnGoCoord').addEventListener('click', () => {
      const parts = coordInput.value.split(/[,\s]+/).map(Number).filter((n) => !Number.isNaN(n));
      if (parts.length >= 2 && Math.abs(parts[0]) <= 85 && Math.abs(parts[1]) <= 180) {
        pinLat = viewLat = parts[0];
        pinLon = viewLon = parts[1];
        zoom = Math.max(zoom, 14);
        updateCoordUI(false);
        drawMap();
      } else {
        alert('กรุณากรอกพิกัดรูปแบบ ละติจูด, ลองจิจูด เช่น 14.7995, 100.6534');
      }
    });

    backdrop.querySelector('#osmBtnGps').addEventListener('click', () => {
      if (!navigator.geolocation) {
        alert('เบราว์เซอร์นี้ไม่รองรับการดึงพิกัด GPS');
        return;
      }
      const btn = backdrop.querySelector('#osmBtnGps');
      btn.disabled = true;
      btn.textContent = '⏳...';
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          pinLat = viewLat = pos.coords.latitude;
          pinLon = viewLon = pos.coords.longitude;
          zoom = 15;
          updateCoordUI(true);
          drawMap();
          btn.disabled = false;
          btn.textContent = '📍 GPS';
        },
        (err) => {
          alert(`ไม่สามารถดึงพิกัด GPS ได้: ${err.message}`);
          btn.disabled = false;
          btn.textContent = '📍 GPS';
        },
        { enableHighAccuracy: true, timeout: 10000 }
      );
    });

    const closeModal = () => {
      window.removeEventListener('resize', resizeCanvas);
      document.body.style.overflow = prevBodyOverflow;
      document.documentElement.style.overflow = prevHtmlOverflow;
      backdrop.remove();
    };
    backdrop.querySelector('#osmBtnClose').addEventListener('click', closeModal);
    backdrop.querySelector('#osmBtnCancel').addEventListener('click', closeModal);

    confirmBtn.addEventListener('click', async () => {
      confirmBtn.disabled = true;
      confirmBtn.textContent = '⏳ กำลังครอปแผนที่...';
      try {
        lastLat = viewLat;
        lastLon = viewLon;
        lastZoom = Math.round(zoom);
        lastLayer = layerKey;
        const frame = getCropRect(canvas.width, canvas.height);
        const pngDataUrl = await renderCroppedViewportMap({
          viewLat,
          viewLon,
          viewZoom: zoom,
          frameW: frame.w,
          frameH: frame.h,
          pinLat,
          pinLon,
          layerKey,
          labelText: labelInput.value,
        });
        closeModal();
        if (typeof onSelect === 'function') {
          onSelect(pngDataUrl, { lat: pinLat, lon: pinLon, zoom: lastZoom, layer: layerKey });
        }
      } catch (err) {
        alert(err.message);
        confirmBtn.disabled = false;
        confirmBtn.textContent = '✓ ครอปตามกรอบใส่หน้า ๙';
      }
    });

    window.addEventListener('resize', resizeCanvas);
    updateCoordUI(true);
    setTimeout(resizeCanvas, 20);
  }

  global.Rpp1OsmPicker = {
    openOsmPicker,
    renderCroppedViewportMap,
  };
})(window);

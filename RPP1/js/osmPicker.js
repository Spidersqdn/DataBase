// Interactive OpenStreetMap Picker & 5 km Radius Cropper for Page 9 of RPP.1
// Pure HTML5 Canvas + OSM Tiles (Zero external JS/CSS libraries)
// Draws: 5 km radius circle, target house marker, top-right North arrow, and scale bar

(function (global) {
  const TILE_SIZE = 256;
  const EARTH_CIRC = 40075016.68557849;
  const OUTPUT_W = 972; // 2x of MAP_BOX (486 x 326)
  const OUTPUT_H = 652;
  const RADIUS_M = 5000;

  // Default center: Lopburi / Central Thailand (14.7995, 100.6534)
  let lastLat = 14.7995;
  let lastLon = 100.6534;

  function clampLat(lat) {
    return Math.max(-85.0511, Math.min(85.0511, lat));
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

  // Shared tile cache for smooth panning
  const tileCache = new Map();

  function loadTile(z, x, y, onReady) {
    const maxT = Math.pow(2, z);
    const wrappedX = ((x % maxT) + maxT) % maxT;
    if (y < 0 || y >= maxT) return null;
    const key = `${z}/${wrappedX}/${y}`;
    const existing = tileCache.get(key);
    if (existing) return existing;

    const img = new Image();
    img.crossOrigin = 'anonymous';
    const entry = { img, loaded: false, failed: false };
    tileCache.set(key, entry);

    img.onload = () => {
      entry.loaded = true;
      if (onReady) onReady();
    };
    img.onerror = () => {
      entry.failed = true;
      if (onReady) onReady();
    };
    img.src = `https://tile.openstreetmap.org/${z}/${wrappedX}/${y}.png`;
    return entry;
  }

  function loadTilePromise(z, x, y) {
    const maxT = Math.pow(2, z);
    const wrappedX = ((x % maxT) + maxT) % maxT;
    if (y < 0 || y >= maxT) return Promise.resolve(null);
    const key = `${z}/${wrappedX}/${y}`;
    const existing = tileCache.get(key);
    if (existing && existing.loaded) return Promise.resolve(existing.img);

    return new Promise((resolve) => {
      const img = new Image();
      img.crossOrigin = 'anonymous';
      const entry = { img, loaded: false, failed: false };
      tileCache.set(key, entry);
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
      img.src = `https://tile.openstreetmap.org/${z}/${wrappedX}/${y}.png`;
    });
  }

  // ==================== OVERLAY DRAWING HELPERS ====================
  function drawTargetMarker(ctx, cx, cy, labelText) {
    ctx.save();
    // Outer pulse ring
    ctx.beginPath();
    ctx.arc(cx, cy, 18, 0, Math.PI * 2);
    ctx.fillStyle = 'rgba(220, 38, 38, 0.22)';
    ctx.fill();
    ctx.lineWidth = 2;
    ctx.strokeStyle = '#dc2626';
    ctx.stroke();

    // Crosshair lines
    ctx.strokeStyle = '#dc2626';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(cx - 26, cy);
    ctx.lineTo(cx - 8, cy);
    ctx.moveTo(cx + 8, cy);
    ctx.lineTo(cx + 26, cy);
    ctx.moveTo(cx, cy - 26);
    ctx.lineTo(cx, cy - 8);
    ctx.moveTo(cx, cy + 8);
    ctx.lineTo(cx, cy + 26);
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

    ctx.fillStyle = 'rgba(255, 255, 255, 0.94)';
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

  function drawNorthArrowTopRight(ctx, canvasW) {
    const cx = canvasW - 54;
    const cy = 56;
    const r = 34;

    ctx.save();
    // White circular compass badge
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.fillStyle = 'rgba(255, 255, 255, 0.92)';
    ctx.fill();
    ctx.lineWidth = 2.5;
    ctx.strokeStyle = '#142a42';
    ctx.stroke();

    // Inner subtle ring
    ctx.beginPath();
    ctx.arc(cx, cy, r - 5, 0, Math.PI * 2);
    ctx.lineWidth = 1;
    ctx.strokeStyle = 'rgba(20, 42, 66, 0.25)';
    ctx.stroke();

    // North red pointer (top half)
    ctx.beginPath();
    ctx.moveTo(cx, cy - 22);
    ctx.lineTo(cx - 8, cy + 2);
    ctx.lineTo(cx, cy - 3);
    ctx.closePath();
    ctx.fillStyle = '#dc2626';
    ctx.fill();

    ctx.beginPath();
    ctx.moveTo(cx, cy - 22);
    ctx.lineTo(cx + 8, cy + 2);
    ctx.lineTo(cx, cy - 3);
    ctx.closePath();
    ctx.fillStyle = '#991b1b';
    ctx.fill();

    // South navy pointer (bottom half)
    ctx.beginPath();
    ctx.moveTo(cx, cy + 20);
    ctx.lineTo(cx - 7, cy + 2);
    ctx.lineTo(cx, cy - 3);
    ctx.lineTo(cx + 7, cy + 2);
    ctx.closePath();
    ctx.fillStyle = '#142a42';
    ctx.fill();

    // Center dot
    ctx.beginPath();
    ctx.arc(cx, cy - 1, 2.5, 0, Math.PI * 2);
    ctx.fillStyle = '#ffffff';
    ctx.fill();

    // Label "N / เหนือ" below circle
    ctx.font = 'bold 15px Sarabun, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    const badgeW = 68;
    const badgeH = 22;
    ctx.fillStyle = 'rgba(20, 42, 66, 0.9)';
    roundRect(ctx, cx - badgeW / 2, cy + r + 4, badgeW, badgeH, 5);
    ctx.fill();
    ctx.fillStyle = '#ffffff';
    ctx.fillText('N • เหนือ', cx, cy + r + 7);
    ctx.restore();
  }

  function drawScaleAndCredit(ctx, canvasW, canvasH, radiusPx, lat, lon) {
    ctx.save();
    // Bottom-left scale bar (representing 5 km = radiusPx)
    const barW = Math.min(radiusPx, 280);
    const barKm = (barW / radiusPx) * 5;
    const x0 = 18;
    const y0 = canvasH - 36;

    ctx.fillStyle = 'rgba(255, 255, 255, 0.9)';
    ctx.strokeStyle = '#cbd5e1';
    ctx.lineWidth = 1;
    roundRect(ctx, x0 - 8, y0 - 20, barW + 20, 44, 6);
    ctx.fill();
    ctx.stroke();

    // Alternating scale segments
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
    ctx.textAlign = 'center';
    ctx.fillText(`${(barKm / 2).toFixed(1)} กม.`, x0 + barW / 2, y0 - 5);
    ctx.textAlign = 'right';
    ctx.fillText(`${barKm.toFixed(1)} กม.`, x0 + barW, y0 - 5);

    ctx.font = '11px Sarabun, sans-serif';
    ctx.textAlign = 'left';
    ctx.fillStyle = '#475569';
    ctx.fillText(`พิกัด ${lat.toFixed(5)}, ${lon.toFixed(5)} • รัศมี 5 กม.`, x0, y0 + 20);

    // Bottom-right OSM attribution
    const credit = '© OpenStreetMap contributors';
    ctx.font = '11px sans-serif';
    const cw = ctx.measureText(credit).width + 12;
    ctx.fillStyle = 'rgba(255,255,255,0.85)';
    ctx.fillRect(canvasW - cw - 8, canvasH - 22, cw, 16);
    ctx.fillStyle = '#334155';
    ctx.textAlign = 'right';
    ctx.fillText(credit, canvasW - 14, canvasH - 10);
    ctx.restore();
  }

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

  // ==================== HIGH-RES 5 KM CROP RENDERER ====================
  async function renderCropped5KmMap(lat, lon, labelText) {
    // Desired scale: 5 km radius fits nicely in 44% of output height (~286 px)
    const desiredRadiusPx = Math.round(OUTPUT_H * 0.44);
    const targetMpp = RADIUS_M / desiredRadiusPx;

    // Fetch zoom 14 tiles for crisp high-res detail, fallback to 13 if far from equator
    const tileZoom = 14;
    const tileMpp = metersPerPx(lat, tileZoom);
    const scaleFactor = tileMpp / targetMpp; // draw each 256px tile scaled by this

    const centerWorld = latLonToWorldPx(lat, lon, tileZoom);
    const halfSpanWorldX = (OUTPUT_W / 2) / scaleFactor;
    const halfSpanWorldY = (OUTPUT_H / 2) / scaleFactor;

    const minTileX = Math.floor((centerWorld.x - halfSpanWorldX) / TILE_SIZE);
    const maxTileX = Math.floor((centerWorld.x + halfSpanWorldX) / TILE_SIZE);
    const minTileY = Math.floor((centerWorld.y - halfSpanWorldY) / TILE_SIZE);
    const maxTileY = Math.floor((centerWorld.y + halfSpanWorldY) / TILE_SIZE);

    const jobs = [];
    for (let tx = minTileX; tx <= maxTileX; tx++) {
      for (let ty = minTileY; ty <= maxTileY; ty++) {
        jobs.push({ tx, ty, promise: loadTilePromise(tileZoom, tx, ty) });
      }
    }

    const loaded = await Promise.all(jobs.map((j) => j.promise));
    const okCount = loaded.filter(Boolean).length;
    if (okCount === 0) {
      throw new Error('ไม่สามารถโหลดแผนที่ OpenStreetMap ได้ (กรุณาตรวจสอบอินเทอร์เน็ต)');
    }

    const outCanvas = document.createElement('canvas');
    outCanvas.width = OUTPUT_W;
    outCanvas.height = OUTPUT_H;
    const ctx = outCanvas.getContext('2d');

    ctx.fillStyle = '#e5e7eb';
    ctx.fillRect(0, 0, OUTPUT_W, OUTPUT_H);

    // Draw scaled tiles
    const drawTileSize = TILE_SIZE * scaleFactor;
    jobs.forEach((j, idx) => {
      const img = loaded[idx];
      if (!img) return;
      const worldX = j.tx * TILE_SIZE;
      const worldY = j.ty * TILE_SIZE;
      const dx = (worldX - centerWorld.x) * scaleFactor + OUTPUT_W / 2;
      const dy = (worldY - centerWorld.y) * scaleFactor + OUTPUT_H / 2;
      ctx.drawImage(img, dx, dy, drawTileSize + 0.6, drawTileSize + 0.6);
    });

    // Draw 5 km dashed radius circle
    const cx = OUTPUT_W / 2;
    const cy = OUTPUT_H / 2;
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, cy, desiredRadiusPx, 0, Math.PI * 2);
    ctx.fillStyle = 'rgba(20, 42, 66, 0.05)';
    ctx.fill();
    ctx.lineWidth = 2.5;
    ctx.setLineDash([10, 7]);
    ctx.strokeStyle = 'rgba(185, 28, 28, 0.85)';
    ctx.stroke();
    ctx.setLineDash([]);

    // Radius tag at top of circle
    const rTag = 'รัศมี 5 กม.';
    ctx.font = 'bold 13px Sarabun, sans-serif';
    const rw = ctx.measureText(rTag).width + 14;
    ctx.fillStyle = 'rgba(185, 28, 28, 0.9)';
    roundRect(ctx, cx - rw / 2, cy - desiredRadiusPx - 11, rw, 22, 11);
    ctx.fill();
    ctx.fillStyle = '#ffffff';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(rTag, cx, cy - desiredRadiusPx);
    ctx.restore();

    // Target marker at center
    drawTargetMarker(ctx, cx, cy, labelText);

    // North arrow at top-right corner
    drawNorthArrowTopRight(ctx, OUTPUT_W);

    // Scale bar & OSM credit at bottom
    drawScaleAndCredit(ctx, OUTPUT_W, OUTPUT_H, desiredRadiusPx, lat, lon);

    // Subtle crisp border around entire map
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
    let zoom = 12;

    // Create modal overlay
    const backdrop = document.createElement('div');
    backdrop.className = 'osm-modal-backdrop';
    backdrop.innerHTML = `
      <div class="osm-modal" role="dialog" aria-modal="true" aria-label="เลือกจุดบนแผนที่ OpenStreetMap">
        <div class="osm-modal-head">
          <div>
            <div style="font-weight:700; font-size:1.02rem;">🗺️ เลือกจุดที่ตั้งบ้านพักบนแผนที่ OSM</div>
            <div style="font-size:0.8rem; color:#cbd5e1;">ลากเลื่อนแผนที่ • แตะ/คลิกเพื่อปักหมุดที่หมาย • ระบบจะครอปรัศมี 5 กม. พร้อมสัญลักษณ์ที่หมายและทิศเหนือให้อัตโนมัติ</div>
          </div>
          <button type="button" class="btn btn-ghost-light btn-sm" id="osmBtnClose">✕ ปิด</button>
        </div>

        <div class="osm-toolbar">
          <button type="button" class="btn btn-sm btn-primary" id="osmBtnGps">📍 ตำแหน่งปัจจุบัน (GPS)</button>
          <div style="display:flex; gap:4px; align-items:center;">
            <button type="button" class="btn btn-sm" id="osmBtnZoomOut" title="ซูมออก">➖</button>
            <span id="osmZoomLabel" style="font-size:0.84rem; font-weight:700; min-width:54px; text-align:center;">Z12</span>
            <button type="button" class="btn btn-sm" id="osmBtnZoomIn" title="ซูมเข้า">➕</button>
          </div>
          <input type="text" id="osmCoordInput" placeholder="พิมพ์พิกัด เช่น 14.7995, 100.6534" style="flex:1; min-width:165px; padding:5px 8px; border:1px solid #cbd5e1; border-radius:7px; font-family:inherit; font-size:0.88rem;" />
          <button type="button" class="btn btn-sm" id="osmBtnGoCoord">ไปพิกัด</button>
        </div>

        <div class="osm-canvas-wrap">
          <canvas id="osmInteractiveCanvas" class="osm-canvas"></canvas>
          <div class="osm-coord-pill" id="osmCoordPill"></div>
        </div>

        <div class="osm-modal-foot">
          <div style="display:flex; align-items:center; gap:8px; flex:1; min-width:200px;">
            <label for="osmLabelInput" style="font-size:0.84rem; font-weight:700; white-space:nowrap;">ป้ายที่หมาย:</label>
            <input type="text" id="osmLabelInput" value="${initialLabel.replace(/"/g, '&quot;')}" style="flex:1; padding:6px 9px; border:1px solid #cbd5e1; border-radius:7px; font-family:inherit; font-size:0.9rem;" />
          </div>
          <div style="display:flex; gap:8px; flex-wrap:wrap;">
            <button type="button" class="btn" id="osmBtnCancel">ยกเลิก</button>
            <button type="button" class="btn btn-gold" id="osmBtnConfirm">✓ ครอปแผนที่รัศมี 5 กม. ใส่หน้า ๙</button>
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

    function resizeCanvas() {
      const rect = canvas.parentElement.getBoundingClientRect();
      canvas.width = Math.max(320, Math.floor(rect.width));
      canvas.height = Math.max(300, Math.floor(rect.height));
      drawMap();
    }

    function updateCoordDisplay() {
      coordPill.textContent = `หมุดที่หมาย: ${pinLat.toFixed(5)}, ${pinLon.toFixed(5)} (วงกลมแดง = รัศมี 5 กม.)`;
      coordInput.value = `${pinLat.toFixed(5)}, ${pinLon.toFixed(5)}`;
      zoomLabel.textContent = `Z${zoom}`;
    }

    function drawMap() {
      const W = canvas.width;
      const H = canvas.height;
      ctx.fillStyle = '#e2e8f0';
      ctx.fillRect(0, 0, W, H);

      const center = latLonToWorldPx(viewLat, viewLon, zoom);
      const minX = Math.floor((center.x - W / 2) / TILE_SIZE);
      const maxX = Math.floor((center.x + W / 2) / TILE_SIZE);
      const minY = Math.floor((center.y - H / 2) / TILE_SIZE);
      const maxY = Math.floor((center.y + H / 2) / TILE_SIZE);

      for (let tx = minX; tx <= maxX; tx++) {
        for (let ty = minY; ty <= maxY; ty++) {
          const entry = loadTile(zoom, tx, ty, drawMap);
          const dx = Math.floor(tx * TILE_SIZE - center.x + W / 2);
          const dy = Math.floor(ty * TILE_SIZE - center.y + H / 2);
          if (entry && entry.loaded) {
            ctx.drawImage(entry.img, dx, dy, TILE_SIZE, TILE_SIZE);
          } else {
            ctx.strokeStyle = '#cbd5e1';
            ctx.strokeRect(dx, dy, TILE_SIZE, TILE_SIZE);
          }
        }
      }

      // Draw 5 km circle & target marker at pinLat, pinLon
      const pinWorld = latLonToWorldPx(pinLat, pinLon, zoom);
      const px = pinWorld.x - center.x + W / 2;
      const py = pinWorld.y - center.y + H / 2;
      const rPx = RADIUS_M / metersPerPx(pinLat, zoom);

      ctx.save();
      ctx.beginPath();
      ctx.arc(px, py, rPx, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(220, 38, 38, 0.08)';
      ctx.fill();
      ctx.lineWidth = 2;
      ctx.setLineDash([8, 6]);
      ctx.strokeStyle = 'rgba(185, 28, 28, 0.9)';
      ctx.stroke();
      ctx.restore();

      drawTargetMarker(ctx, px, py, labelInput.value || 'ที่หมาย (บ้านพัก)');
      drawNorthArrowTopRight(ctx, W);
    }

    // Pan & tap-to-pin pointer logic
    let isDown = false;
    let moved = false;
    let downX = 0;
    let downY = 0;
    let startCenter = null;

    canvas.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      canvas.setPointerCapture(e.pointerId);
      isDown = true;
      moved = false;
      downX = e.clientX;
      downY = e.clientY;
      startCenter = latLonToWorldPx(viewLat, viewLon, zoom);
    });

    canvas.addEventListener('pointermove', (e) => {
      if (!isDown) return;
      const dx = e.clientX - downX;
      const dy = e.clientY - downY;
      if (Math.abs(dx) > 5 || Math.abs(dy) > 5) moved = true;
      if (moved) {
        const next = worldPxToLatLon(startCenter.x - dx, startCenter.y - dy, zoom);
        viewLat = clampLat(next.lat);
        viewLon = next.lon;
        drawMap();
      }
    });

    canvas.addEventListener('pointerup', (e) => {
      if (!isDown) return;
      isDown = false;
      if (!moved) {
        // Click / Tap -> move pin here
        const rect = canvas.getBoundingClientRect();
        const cx = e.clientX - rect.left;
        const cy = e.clientY - rect.top;
        const center = latLonToWorldPx(viewLat, viewLon, zoom);
        const target = worldPxToLatLon(center.x + (cx - canvas.width / 2), center.y + (cy - canvas.height / 2), zoom);
        pinLat = clampLat(target.lat);
        pinLon = target.lon;
        updateCoordDisplay();
        drawMap();
      }
    });

    canvas.addEventListener('wheel', (e) => {
      e.preventDefault();
      const nextZ = e.deltaY < 0 ? Math.min(17, zoom + 1) : Math.max(6, zoom - 1);
      if (nextZ !== zoom) {
        zoom = nextZ;
        updateCoordDisplay();
        drawMap();
      }
    }, { passive: false });

    // Toolbar actions
    backdrop.querySelector('#osmBtnZoomIn').addEventListener('click', () => {
      zoom = Math.min(17, zoom + 1);
      updateCoordDisplay();
      drawMap();
    });
    backdrop.querySelector('#osmBtnZoomOut').addEventListener('click', () => {
      zoom = Math.max(6, zoom - 1);
      updateCoordDisplay();
      drawMap();
    });
    labelInput.addEventListener('input', drawMap);

    backdrop.querySelector('#osmBtnGoCoord').addEventListener('click', () => {
      const parts = coordInput.value.split(/[,\s]+/).map(Number).filter((n) => !Number.isNaN(n));
      if (parts.length >= 2 && Math.abs(parts[0]) <= 85 && Math.abs(parts[1]) <= 180) {
        pinLat = viewLat = parts[0];
        pinLon = viewLon = parts[1];
        zoom = Math.max(zoom, 12);
        updateCoordDisplay();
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
      btn.textContent = '⏳ กำลังหาพิกัด...';
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          pinLat = viewLat = pos.coords.latitude;
          pinLon = viewLon = pos.coords.longitude;
          zoom = 13;
          updateCoordDisplay();
          drawMap();
          btn.disabled = false;
          btn.textContent = '📍 ตำแหน่งปัจจุบัน (GPS)';
        },
        (err) => {
          alert(`ไม่สามารถดึงพิกัด GPS ได้: ${err.message}`);
          btn.disabled = false;
          btn.textContent = '📍 ตำแหน่งปัจจุบัน (GPS)';
        },
        { enableHighAccuracy: true, timeout: 10000 }
      );
    });

    const closeModal = () => {
      window.removeEventListener('resize', resizeCanvas);
      backdrop.remove();
    };
    backdrop.querySelector('#osmBtnClose').addEventListener('click', closeModal);
    backdrop.querySelector('#osmBtnCancel').addEventListener('click', closeModal);

    confirmBtn.addEventListener('click', async () => {
      confirmBtn.disabled = true;
      confirmBtn.textContent = '⏳ กำลังครอปแผนที่รัศมี 5 กม....';
      try {
        lastLat = pinLat;
        lastLon = pinLon;
        const pngDataUrl = await renderCropped5KmMap(pinLat, pinLon, labelInput.value);
        closeModal();
        if (typeof onSelect === 'function') {
          onSelect(pngDataUrl, { lat: pinLat, lon: pinLon });
        }
      } catch (err) {
        alert(err.message);
        confirmBtn.disabled = false;
        confirmBtn.textContent = '✓ ครอปแผนที่รัศมี 5 กม. ใส่หน้า ๙';
      }
    });

    window.addEventListener('resize', resizeCanvas);
    updateCoordDisplay();
    setTimeout(resizeCanvas, 20);
  }

  global.Rpp1OsmPicker = {
    openOsmPicker,
    renderCropped5KmMap,
  };
})(window);

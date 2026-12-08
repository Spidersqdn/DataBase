// Offline Sketch Map Canvas for Page 9 of RPP.1
// Supports mouse & touch drawing: pen, line, rect, house pin, north arrow, text label, eraser, undo, clear

(function (global) {
  function initSketchCanvas(canvasEl, toolbarEl, initialDataUrl, onChange) {
    if (!canvasEl) return null;
    const ctx = canvasEl.getContext('2d');
    const W = canvasEl.width;
    const H = canvasEl.height;

    let tool = 'pen';
    let color = '#111827';
    let lineWidth = 3;
    let drawing = false;
    let startX = 0;
    let startY = 0;
    let snapshot = null;
    const history = [];

    function drawBackground() {
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(0, 0, W, H);
      // Light grid for neat map drawing
      ctx.save();
      ctx.strokeStyle = '#eef2f6';
      ctx.lineWidth = 1;
      for (let x = 24; x < W; x += 24) {
        ctx.beginPath();
        ctx.moveTo(x, 0);
        ctx.lineTo(x, H);
        ctx.stroke();
      }
      for (let y = 24; y < H; y += 24) {
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(W, y);
        ctx.stroke();
      }
      ctx.restore();
    }

    function pushHistory() {
      history.push(ctx.getImageData(0, 0, W, H));
      if (history.length > 25) history.shift();
    }

    function emitChange() {
      if (typeof onChange === 'function') {
        onChange(canvasEl.toDataURL('image/png'));
      }
    }

    drawBackground();
    if (initialDataUrl) {
      const img = new Image();
      img.onload = () => {
        ctx.drawImage(img, 0, 0, W, H);
        pushHistory();
      };
      img.src = initialDataUrl;
    } else {
      pushHistory();
    }

    function getPos(e) {
      const rect = canvasEl.getBoundingClientRect();
      const scaleX = W / rect.width;
      const scaleY = H / rect.height;
      return {
        x: (e.clientX - rect.left) * scaleX,
        y: (e.clientY - rect.top) * scaleY,
      };
    }

    function drawNorthArrow(x, y) {
      ctx.save();
      ctx.strokeStyle = '#0f172a';
      ctx.fillStyle = '#0f172a';
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.moveTo(x, y + 26);
      ctx.lineTo(x, y - 20);
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(x, y - 26);
      ctx.lineTo(x - 9, y - 10);
      ctx.lineTo(x + 9, y - 10);
      ctx.closePath();
      ctx.fill();
      ctx.font = 'bold 16px Sarabun, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('เหนือ (N)', x, y - 32);
      ctx.restore();
    }

    function drawHouseMarker(x, y) {
      ctx.save();
      ctx.fillStyle = '#dc2626';
      ctx.strokeStyle = '#7f1d1d';
      ctx.lineWidth = 2;
      // Roof
      ctx.beginPath();
      ctx.moveTo(x, y - 16);
      ctx.lineTo(x - 16, y);
      ctx.lineTo(x + 16, y);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      // Body
      ctx.fillStyle = '#fef2f2';
      ctx.fillRect(x - 11, y, 22, 16);
      ctx.strokeRect(x - 11, y, 22, 16);
      ctx.fillStyle = '#991b1b';
      ctx.font = 'bold 14px Sarabun, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('บ้านพัก', x, y + 32);
      ctx.restore();
    }

    canvasEl.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      canvasEl.setPointerCapture(e.pointerId);
      const pos = getPos(e);
      startX = pos.x;
      startY = pos.y;

      if (tool === 'text') {
        const txt = prompt('พิมพ์ข้อความบนแผนที่ (เช่น ชื่อถนน ซอย จุดสังเกต):');
        if (txt && txt.trim()) {
          ctx.save();
          ctx.fillStyle = color;
          ctx.font = 'bold 16px Sarabun, sans-serif';
          ctx.fillText(txt.trim(), pos.x, pos.y);
          ctx.restore();
          pushHistory();
          emitChange();
        }
        return;
      }

      if (tool === 'north') {
        drawNorthArrow(pos.x, pos.y);
        pushHistory();
        emitChange();
        return;
      }

      if (tool === 'house') {
        drawHouseMarker(pos.x, pos.y);
        pushHistory();
        emitChange();
        return;
      }

      drawing = true;
      snapshot = ctx.getImageData(0, 0, W, H);
      if (tool === 'pen' || tool === 'eraser') {
        ctx.beginPath();
        ctx.moveTo(startX, startY);
      }
    });

    canvasEl.addEventListener('pointermove', (e) => {
      if (!drawing) return;
      e.preventDefault();
      const pos = getPos(e);

      if (tool === 'pen' || tool === 'eraser') {
        ctx.save();
        ctx.strokeStyle = tool === 'eraser' ? '#ffffff' : color;
        ctx.lineWidth = tool === 'eraser' ? 18 : lineWidth;
        ctx.lineCap = 'round';
        ctx.lineJoin = 'round';
        ctx.lineTo(pos.x, pos.y);
        ctx.stroke();
        ctx.restore();
      } else if (tool === 'line' || tool === 'rect') {
        ctx.putImageData(snapshot, 0, 0);
        ctx.save();
        ctx.strokeStyle = color;
        ctx.lineWidth = lineWidth;
        ctx.lineCap = 'round';
        if (tool === 'line') {
          ctx.beginPath();
          ctx.moveTo(startX, startY);
          ctx.lineTo(pos.x, pos.y);
          ctx.stroke();
        } else {
          ctx.strokeRect(startX, startY, pos.x - startX, pos.y - startY);
        }
        ctx.restore();
      }
    });

    const endDraw = () => {
      if (!drawing) return;
      drawing = false;
      pushHistory();
      emitChange();
    };
    canvasEl.addEventListener('pointerup', endDraw);
    canvasEl.addEventListener('pointercancel', endDraw);

    if (toolbarEl) {
      toolbarEl.addEventListener('click', (e) => {
        const btn = e.target.closest('button[data-tool]');
        if (!btn) return;
        const t = btn.dataset.tool;
        if (t === 'undo') {
          if (history.length > 1) {
            history.pop();
            ctx.putImageData(history[history.length - 1], 0, 0);
            emitChange();
          }
          return;
        }
        if (t === 'clear') {
          if (confirm('ล้างภาพวาดแผนที่ทั้งหมดใช่หรือไม่?')) {
            drawBackground();
            pushHistory();
            emitChange();
          }
          return;
        }
        tool = t;
        toolbarEl.querySelectorAll('button[data-tool]').forEach((b) => {
          if (b.dataset.tool !== 'undo' && b.dataset.tool !== 'clear') {
            b.classList.toggle('active', b === btn);
          }
        });
      });

      const colorSel = toolbarEl.querySelector('input[data-color]');
      if (colorSel) {
        colorSel.addEventListener('input', (e) => { color = e.target.value; });
      }
    }

    return {
      exportDataUrl: () => canvasEl.toDataURL('image/png'),
      clear: () => {
        drawBackground();
        pushHistory();
        emitChange();
      },
    };
  }

  global.Rpp1SketchCanvas = { initSketchCanvas };
})(window);

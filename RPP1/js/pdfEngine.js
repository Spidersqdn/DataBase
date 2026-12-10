// Client-Side RPP.1 Official PDF Generator & Reverse Importer
// Uses local pdf-lib + fontkit + Sarabun-Regular.ttf + rpp1-template.pdf (100% Offline)
// Field mapping matches SpiderINT/src/rpp1Pdf.js 100% for direct database import

(function (global) {
  const TEMPLATE_URL = './assets/rpp1-template.pdf';
  const FONT_URL = './assets/THSarabunPSK.ttf';

  // Bounding boxes (A4 595.32 x 841.92 pt)
  const PHOTO_BOX = { x: 472, y: 675, w: 94, h: 106 }; // Page 1 top-right photo frame
  const MAP_BOX = { x: 78, y: 173, w: 486, h: 326 };   // Page 9 sketch map frame

  const MARITAL_CHECKBOXES = [
    ['โสด', 'CheckBox1'],
    ['หมั้น', 'CheckBox2'],
    ['สมรส', 'CheckBox3'],
    ['หม้าย', 'CheckBox4'],
    ['แยกกันอยู่', 'CheckBox5'],
    ['หย่า', 'CheckBox6'],
  ];

  let cachedTemplateBytes = null;
  let cachedFontBytes = null;

  async function fetchAssetBytes(url) {
    const resp = await fetch(url);
    if (!resp.ok) throw new Error(`ไม่สามารถโหลดไฟล์ ${url} ได้ (HTTP ${resp.status})`);
    return new Uint8Array(await resp.arrayBuffer());
  }

  async function ensureAssets() {
    if (!cachedTemplateBytes) {
      cachedTemplateBytes = await fetchAssetBytes(TEMPLATE_URL);
    }
    if (!cachedFontBytes) {
      cachedFontBytes = await fetchAssetBytes(FONT_URL);
    }
    return { templateBytes: cachedTemplateBytes, fontBytes: cachedFontBytes };
  }

  function s(v) {
    return v == null ? '' : String(v).trim();
  }

  function firstNonEmpty(...vals) {
    for (const v of vals) {
      const t = s(v);
      if (t) return t;
    }
    return '';
  }

  function splitLines(text, maxLines) {
    const raw = String(text || '').replace(/\r\n/g, '\n');
    if (!raw.trim()) return [];
    const lines = raw.split('\n');
    if (lines.length <= maxLines) return lines;
    const out = lines.slice(0, maxLines - 1);
    out.push(lines.slice(maxLines - 1).join(' '));
    return out;
  }

  function dataUrlToBytes(dataUrl) {
    if (!dataUrl || typeof dataUrl !== 'string') return null;
    const m = /^data:(image\/[a-zA-Z0-9.+-]+);base64,(.+)$/.exec(dataUrl);
    if (!m) return null;
    const mime = m[1].toLowerCase();
    const bin = atob(m[2]);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) {
      bytes[i] = bin.charCodeAt(i);
    }
    return { mime, bytes };
  }

  async function embedImageDataUrl(pdfDoc, page, dataUrl, box) {
    const decoded = dataUrlToBytes(dataUrl);
    if (!decoded) return false;
    try {
      let img;
      if (decoded.mime.includes('png') || (decoded.bytes[0] === 0x89 && decoded.bytes[1] === 0x50)) {
        img = await pdfDoc.embedPng(decoded.bytes);
      } else if (decoded.mime.includes('jpeg') || decoded.mime.includes('jpg') || (decoded.bytes[0] === 0xff && decoded.bytes[1] === 0xd8)) {
        img = await pdfDoc.embedJpg(decoded.bytes);
      } else {
        // Convert unsupported formats (e.g. WebP) to PNG via canvas
        const pngDataUrl = await convertImageToPngDataUrl(dataUrl);
        const pngDecoded = dataUrlToBytes(pngDataUrl);
        if (!pngDecoded) return false;
        img = await pdfDoc.embedPng(pngDecoded.bytes);
      }
      const scale = Math.min(box.w / img.width, box.h / img.height);
      const drawW = img.width * scale;
      const drawH = img.height * scale;
      const drawX = box.x + (box.w - drawW) / 2;
      const drawY = box.y + (box.h - drawH) / 2;
      page.drawImage(img, { x: drawX, y: drawY, width: drawW, height: drawH });
      return true;
    } catch (err) {
      console.warn('embedImageDataUrl warning:', err);
      return false;
    }
  }

  function convertImageToPngDataUrl(srcDataUrl) {
    return new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => {
        const c = document.createElement('canvas');
        c.width = img.naturalWidth || img.width;
        c.height = img.naturalHeight || img.height;
        const ctx = c.getContext('2d');
        ctx.drawImage(img, 0, 0);
        resolve(c.toDataURL('image/png'));
      };
      img.onerror = () => reject(new Error('Image conversion failed'));
      img.src = srcDataUrl;
    });
  }

  async function generateRpp1Pdf(rawData, options = {}) {
    const { PDFDocument, PDFTextField, PDFCheckBox, TextAlignment } = global.PDFLib;
    const { photoDataUrl = '', sketchMapDataUrl = '', flatten = false } = options;
    const d = global.Rpp1Schema.normalizeRpp1Data(rawData);

    const p = d.personal;
    const reg = d.reg_address;
    const curr = d.curr_same_as_reg ? d.reg_address : d.curr_address;
    const c = d.contact;
    const al = d.alien;
    const mil = d.military;
    const mi = d.map_info;

    const fullNameNoRank = [p.first_name, p.middle_name, p.last_name].filter(Boolean).join(' ');
    const fullNameWithRank = [p.prefix_rank, fullNameNoRank].filter(Boolean).join(' ');

    const { templateBytes, fontBytes } = await ensureAssets();
    const pdfDoc = await PDFDocument.load(templateBytes);
    pdfDoc.registerFontkit(global.fontkit);
    const thaiFont = await pdfDoc.embedFont(fontBytes, { subset: false });

    const form = pdfDoc.getForm();
    const pages = pdfDoc.getPages();

    // Signature rank boxes in the original PDF template are only ~21-26pt wide,
    // which clips Thai ranks like "น.ท.", "จ.ส.อ.", "ว่าที่ ร.ต." down to 1-2 chars.
    const RANK_SIG_FIELDS = new Set(['Text558', 'Text559', 'Text561', 'Text563', 'Text564']);
    // Keep Arabic digits for email and social media handles
    const KEEP_ARABIC_FIELDS = new Set(['Text38', 'Text39', 'Text40', 'Text41', 'Text505']);
    // Signature/date/continuation fields that should remain blank if unfilled rather than showing '-'
    const SKIP_DASH_FIELDS = new Set([
      'Text67', 'Text65',
      'Text457', 'Text506',
      'Text558', 'Text559', 'Text560', 'Text561', 'Text562', 'Text563', 'Text564', 'Text565', 'Text566',
    ]);
    const THAI_COMBINING_RE = /[\u0E31\u0E34-\u0E3A\u0E47-\u0E4E]/;

    function rowsOrDash(arr, max) {
      return (Array.isArray(arr) && arr.length > 0 ? arr : [{}]).slice(0, max);
    }

    function splitIntoTwoLines(text, font, size) {
      const clean = text.replace(/\s+/g, ' ').trim();
      if (!clean) return [clean, ''];

      // Prefer splitting at a space nearest to visual half-width
      const totalW = font.widthOfTextAtSize(clean, size);
      const halfW = totalW / 2;
      let bestSpaceIdx = -1;
      let bestSpaceDiff = Infinity;
      for (let i = 1; i < clean.length - 1; i++) {
        if (clean[i] === ' ') {
          const leftW = font.widthOfTextAtSize(clean.slice(0, i), size);
          const diff = Math.abs(leftW - halfW);
          if (diff < bestSpaceDiff) {
            bestSpaceDiff = diff;
            bestSpaceIdx = i;
          }
        }
      }
      if (bestSpaceIdx > 0) {
        return [clean.slice(0, bestSpaceIdx).trim(), clean.slice(bestSpaceIdx + 1).trim()];
      }

      // Fallback: no spaces (long continuous Thai string) -> split near midpoint avoiding combining marks
      let splitIdx = Math.floor(clean.length / 2);
      while (splitIdx < clean.length - 1 && THAI_COMBINING_RE.test(clean[splitIdx])) {
        splitIdx += 1;
      }
      return [clean.slice(0, splitIdx), clean.slice(splitIdx)];
    }

    const setTextSafe = (name, value, fontSize = 11) => {
      const rawVal = s(value);
      if (!rawVal && SKIP_DASH_FIELDS.has(name)) return;
      const val = !rawVal
        ? '-'
        : (KEEP_ARABIC_FIELDS.has(name)
            ? global.Rpp1Schema.toArabicDigits(rawVal)
            : global.Rpp1Schema.toThaiDigits(rawVal));
      try {
        const field = form.getField(name);
        if (field instanceof PDFTextField) {
          const widgets = field.acroField.getWidgets();
          if (RANK_SIG_FIELDS.has(name) && widgets && widgets.length > 0) {
            for (const w of widgets) {
              const r = w.getRectangle();
              if (r.width < 72) {
                w.setRectangle({ x: r.x, y: r.y, width: 72, height: r.height });
              }
            }
          }

          // TH SarabunPSK metrics are ~1.36x smaller than standard fonts;
          // map nominal 9/10/11pt to 13/14/15pt to match the official form text.
          const baseSize = Math.round((fontSize || 11) * 1.36);
          let finalText = val;
          let finalSize = baseSize;

          if (widgets && widgets.length > 0) {
            const rect = widgets[0].getRectangle();
            const availW = Math.max(12, rect.width - 6);
            const availH = rect.height || 18;
            try {
              const singleW = thaiFont.widthOfTextAtSize(val, baseSize);
              if (singleW > availW) {
                const singleFitSize = baseSize * (availW / singleW);
                // If single line only needs slight shrink (>= 11.5pt), keep single line;
                // otherwise wrap into 2 balanced lines inside the box when box height allows.
                if (singleFitSize >= 11.5 || availH < 15) {
                  finalSize = Math.max(7, Math.floor(singleFitSize * 2) / 2);
                } else {
                  const [line1, line2] = splitIntoTwoLines(val, thaiFont, baseSize);
                  if (line1 && line2) {
                    field.enableMultiline();
                    finalText = `${line1}\n${line2}`;
                    // Fit height for 2 lines inside pdf-lib multiline appearance (TH SarabunPSK)
                    const maxByHeight = Math.max(5.5, Math.floor(((availH - 2.5) / 2.55) * 2) / 2);
                    let twoSize = Math.min(baseSize, maxByHeight);
                    const maxLineW = Math.max(
                      thaiFont.widthOfTextAtSize(line1, twoSize),
                      thaiFont.widthOfTextAtSize(line2, twoSize)
                    );
                    if (maxLineW > availW) {
                      twoSize = Math.max(5, Math.floor((twoSize * (availW / maxLineW)) * 2) / 2);
                    }
                    finalSize = twoSize;
                  } else {
                    finalSize = Math.max(7, Math.floor(singleFitSize * 2) / 2);
                  }
                }
              }
            } catch {}
          }

          field.setText(finalText);
          try {
            field.setAlignment(RANK_SIG_FIELDS.has(name) ? TextAlignment.Left : TextAlignment.Center);
          } catch {}
          try { field.setFontSize(finalSize); } catch {}
        }
      } catch {}
    };

    const setCheckSafe = (name, checked) => {
      try {
        const field = form.getField(name);
        if (field instanceof PDFCheckBox) {
          if (checked) field.check();
          else field.uncheck();
        }
      } catch {}
    };

    // ==================== PAGE 1 ====================
    setTextSafe('Text67', p.photo_date, 10);
    setTextSafe('Pre', p.prefix_rank);
    setTextSafe('Name', p.first_name);
    setTextSafe('Midname', p.middle_name);
    setTextSafe('Text1', p.last_name);
    setTextSafe('Text2', p.gender);
    setTextSafe('Text3', p.age);

    setTextSafe('Text4', p.prev_first_name);
    setTextSafe('Text5', p.name_change_doc);
    setTextSafe('Text6', p.prev_last_name);
    setTextSafe('Text7', p.surname_change_doc);
    setTextSafe('Text8', p.nickname);

    setTextSafe('Text9', p.national_id);
    setTextSafe('Text10', p.birth_date);
    setTextSafe('Text11', p.birth_place);
    setTextSafe('Text12', p.race);
    setTextSafe('Text13', p.nationality);
    setTextSafe('Text14', p.religion);
    setTextSafe('Text15', p.prev_religion);
    setTextSafe('Text16', p.prev_nationality);
    setTextSafe('Text17', p.naturalization_doc);

    // ข้อ 5 ที่อยู่ตามทะเบียนบ้าน
    setTextSafe('Text18', reg.house_no);
    setTextSafe('Text19', reg.village);
    setTextSafe('Text20', reg.moo);
    setTextSafe('Text21', reg.soi);
    setTextSafe('Text22', reg.road);
    setTextSafe('Text23', reg.subdistrict);
    setTextSafe('Text24', reg.district);
    setTextSafe('Text25', reg.province);
    setTextSafe('Text26', reg.phone || c.home_phone);

    // ข้อ 6 ที่อยู่ปัจจุบัน + ช่องทางการติดต่อ
    setTextSafe('Text27', curr.house_no);
    setTextSafe('Text28', curr.village);
    setTextSafe('Text29', curr.moo);
    setTextSafe('Text30', curr.soi);
    setTextSafe('Text31', curr.road);
    setTextSafe('Text32', curr.subdistrict);
    setTextSafe('Text33', curr.district);
    setTextSafe('Text34', curr.province);
    setTextSafe('Text35', curr.phone || c.home_phone);

    setTextSafe('Text36', c.home_phone);
    setTextSafe('Text37', c.mobile_phone);
    setTextSafe('Text38', c.email, 10);
    setTextSafe('Text39', c.line_id, 10);
    setTextSafe('Text40', c.facebook, 10);
    setTextSafe('Text41', c.instagram, 10);
    setTextSafe('Text42', c.other_contact, 10);

    // ข้อ 7 ต่างด้าว
    setTextSafe('Text43', al.alien_id_no);
    setTextSafe('Text44', al.alien_id_date);
    setTextSafe('Text45', al.alien_id_place);
    setTextSafe('Text46', al.alien_id_district);
    setTextSafe('Text47', al.alien_id_province);
    setTextSafe('Text48', al.residence_no);
    setTextSafe('Text49', al.residence_date);
    setTextSafe('Text50', al.residence_place);
    setTextSafe('Text51', al.residence_district);
    setTextSafe('Text52', al.residence_province);
    setTextSafe('Text53', al.thai_resident_id);
    setTextSafe('Text54', al.birth_country);
    setTextSafe('Text55', al.entry_date);
    setTextSafe('Text56', al.work_permit_no);
    setTextSafe('Text57', al.work_permit_issuer);
    setTextSafe('Text58', al.work_permit_issue_date);
    setTextSafe('Text59', al.work_permit_expire_date);

    // ==================== PAGE 2 ====================
    setTextSafe('Text60', p.height_cm);
    setTextSafe('Text61', p.weight_kg);
    setTextSafe('Text62', p.scar_mark);
    setTextSafe('Text63', p.blood_type);

    rowsOrDash(d.addresses_15y, 7).forEach((row, i) => {
      const r = i + 1;
      setTextSafe(`Table1_${r}`, row.year_from, 10);
      setTextSafe(`Table1_c2_${r}`, row.year_to, 10);
      setTextSafe(`Table1_c3_${r}`, row.address, 10);
    });

    const eduPage = pages[1];
    rowsOrDash(d.education, 7).forEach((row, i) => {
      const r = i + 1;
      setTextSafe(`Table2_${r}`, row.year_from, 10);
      setTextSafe(`Table2_c2_${r}`, row.year_to, 10);

      const schoolVal = row.school_name || row.detail || '';
      const degreeVal = row.degree_major || '';
      const gpaVal = row.gpa || '';

      const c3Name = `Table2_c3_${r}`;
      const c4Name = `Table2_c4_${r}`;
      const c5Name = `Table2_c5_${r}`;

      try {
        const c3Field = form.getTextField(c3Name);
        const c3Widget = c3Field.acroField.getWidgets()[0];
        if (c3Widget && eduPage) {
          const orig = c3Widget.getRectangle();
          // Resize Table2_c3_r only if template still has full-width column
          if (orig.width > 250) {
            c3Widget.setRectangle({
              x: orig.x + 8,
              y: orig.y,
              width: 146,
              height: orig.height,
            });
          }
          // Get or create middle column (วุฒิการศึกษา/สาขาวิชาเอก)
          let c4Field;
          try { c4Field = form.getTextField(c4Name); } catch {
            c4Field = form.createTextField(c4Name);
            c4Field.addToPage(eduPage, {
              x: orig.x + 158,
              y: orig.y,
              width: 132,
              height: orig.height,
              borderWidth: 0,
            });
            const w4 = c4Field.acroField.getWidgets()[0];
            if (w4) {
              w4.dict.delete(global.PDFLib.PDFName.of('MK'));
              w4.dict.delete(global.PDFLib.PDFName.of('BS'));
            }
          }
          // Get or create right column (คะแนนเฉลี่ยสะสม)
          let c5Field;
          try { c5Field = form.getTextField(c5Name); } catch {
            c5Field = form.createTextField(c5Name);
            c5Field.addToPage(eduPage, {
              x: orig.x + 292,
              y: orig.y,
              width: Math.max(60, orig.width - 308),
              height: orig.height,
              borderWidth: 0,
            });
            const w5 = c5Field.acroField.getWidgets()[0];
            if (w5) {
              w5.dict.delete(global.PDFLib.PDFName.of('MK'));
              w5.dict.delete(global.PDFLib.PDFName.of('BS'));
            }
          }
          setTextSafe(c3Name, schoolVal, 10);
          setTextSafe(c4Name, degreeVal, 10);
          setTextSafe(c5Name, gpaVal, 10);
          try { c3Field.setAlignment(TextAlignment.Left); } catch {}
          try { c4Field.setAlignment(TextAlignment.Left); } catch {}
          try { c5Field.setAlignment(TextAlignment.Center); } catch {}
        } else {
          setTextSafe(c3Name, [schoolVal, degreeVal, gpaVal].filter(Boolean).join(' / '), 10);
        }
      } catch {
        setTextSafe(c3Name, [schoolVal, degreeVal, gpaVal].filter(Boolean).join(' / '), 10);
      }
    });

    rowsOrDash(d.activities, 6).forEach((row, i) => {
      const r = i + 1;
      setTextSafe(`Table3_${r}`, row.year_from, 10);
      setTextSafe(`Table3_c2_${r}`, row.year_to, 10);
      setTextSafe(`Table3_c3_${r}`, row.institution, 10);
      setTextSafe(`Table3_c4_${r}`, row.position, 10);
    });

    // ==================== PAGE 3 ====================
    rowsOrDash(d.languages, 5).forEach((row, i) => {
      const r = i + 1;
      setTextSafe(`Table4_${r}`, row.language, 10);
      setTextSafe(`Table4_c2_${r}`, row.read_level, 10);
      setTextSafe(`Table4_c3_${r}`, row.listen_level, 10);
      setTextSafe(`Table4_c4_${r}`, row.write_level, 10);
      setTextSafe(`Table4_c5_${r}`, row.speak_level, 10);
    });

    rowsOrDash(d.work_history, 8).forEach((row, i) => {
      const r = i + 1;
      setTextSafe(`Table5_${r}`, row.year_from, 10);
      setTextSafe(`Table5_c2_${r}`, row.year_to, 10);
      setTextSafe(`Table5_c3_${r}`, row.employer_info, 10);
      setTextSafe(`Table5_c4_${r}`, row.position, 10);
      setTextSafe(`Table5_c5_${r}`, row.reason_leave, 10);
    });

    setTextSafe('Text195', d.hobbies_special_jobs);

    setTextSafe('Text196', mil.service_status);
    setTextSafe('Text197', mil.reserve_status);
    setTextSafe('Text198', mil.rank_override || p.prefix_rank);
    setTextSafe('Text199', mil.military_id_code);
    setTextSafe('Text200', mil.branch_unit);
    setTextSafe('Text201', mil.unit_location);
    setTextSafe('Text202', mil.enlist_date);
    setTextSafe('Text203', mil.discharge_date);
    setTextSafe('Text204', mil.service_years);
    setTextSafe('Text205', mil.discharge_reason);
    setTextSafe('Text206', mil.last_commander);
    setTextSafe('Text207', mil.special_duty_place);
    setTextSafe('Text208', mil.special_duty_when);
    setTextSafe('Text209', mil.special_duty_duration);
    setTextSafe('Text210', mil.exemption_by);

    // ==================== PAGE 4 ====================
    const writingLines = splitLines(d.writing_social, 6);
    (writingLines.length ? writingLines : ['-']).forEach((line, i) => {
      setTextSafe(`Table6_${i + 1}`, line, 10);
    });

    rowsOrDash(d.organizations, 7).forEach((row, i) => {
      const r = i + 1;
      setTextSafe(`Table7_${r}`, row.year_from, 10);
      setTextSafe(`Table7_c2_${r}`, row.year_to, 10);
      setTextSafe(`Table7_c3_${r}`, row.detail, 10);
    });

    rowsOrDash(d.foreign_travel, 7).forEach((row, i) => {
      const r = i + 1;
      setTextSafe(`Table8_${r}`, row.year_from, 10);
      setTextSafe(`Table8_c2_${r}`, row.year_to, 10);
      setTextSafe(`Table8_c3_${r}`, row.city_country, 10);
      setTextSafe(`Table8_c4_${r}`, row.purpose_funding, 10);
    });

    // ==================== PAGE 5 ====================
    rowsOrDash(d.id_documents, 4).forEach((row, i) => {
      const r = i + 1;
      setTextSafe(`Table9_${r}`, row.doc_type, 10);
      setTextSafe(`Table9_c2_${r}`, row.doc_no, 10);
      setTextSafe(`Table9_c3_${r}`, row.issued_at, 10);
      setTextSafe(`Table9_c4_${r}`, row.issue_expire_date, 10);
    });

    rowsOrDash(d.legal_cases, 4).forEach((row, i) => {
      const r = i + 1;
      setTextSafe(`Table10_${r}`, row.date, 10);
      setTextSafe(`Table10_c2_${r}`, row.location, 10);
      setTextSafe(`Table10_c3_${r}`, row.charge, 10);
      setTextSafe(`Table10_c4_${r}`, row.outcome, 10);
    });

    const discLines = splitLines(d.disciplinary_history, 3);
    (discLines.length ? discLines : ['-']).forEach((line, i) => {
      setTextSafe(`Table11_${i + 1}`, line, 10);
    });

    const parentKeys = [
      'full_name', 'birth_date', 'birth_place', 'national_id',
      'race_religion', 'nationality_prev_curr', 'address_phone',
      'occupation_position', 'workplace_phone',
    ];
    parentKeys.forEach((key, idx) => {
      const r = idx + 1;
      setTextSafe(`Table12_${r}`, d.father[key], 10);
      setTextSafe(`Table12_c2_${r}`, d.mother[key], 10);
    });

    // ==================== PAGE 6 ====================
    for (const [label, cbName] of MARITAL_CHECKBOXES) {
      setCheckSafe(cbName, d.marital_status === label);
    }

    const spouseKeys = [
      'full_name', 'birth_date', 'birth_place', 'race_religion',
      'nationality_prev_curr', 'occupation_position', 'workplace_phone',
      'marriage_date', 'marriage_place', 'address_phone',
      'divorce_date', 'divorce_place', 'separation_reason', 'last_address_before_event',
    ];
    spouseKeys.forEach((key, idx) => {
      const r = idx + 1;
      setTextSafe(`Table13_${r}`, d.prev_spouse[key], 10);
      setTextSafe(`Table13_c2_${r}`, d.curr_spouse[key], 10);
    });

    const childKeys = [
      'full_name', 'birth_date', 'race_nat_rel', 'address',
      'occupation', 'school_work', 'phone',
    ];
    rowsOrDash(d.children, 4).forEach((child, colIdx) => {
      const colPrefix = colIdx === 0 ? 'Table14_' : `Table14_c${colIdx + 1}_`;
      childKeys.forEach((key, rowIdx) => {
        setTextSafe(`${colPrefix}${rowIdx + 1}`, child[key], 9);
      });
    });

    // ==================== PAGE 7 ====================
    const sibMainKeys = ['birth_date', 'race_nat_rel', 'national_id', 'address', 'occupation', 'school_work', 'phone'];
    const sibSpouseKeys = ['spouse_race_nat_rel', 'spouse_occupation', 'spouse_school_work', 'spouse_phone'];
    rowsOrDash(d.siblings, 4).forEach((sib, colIdx) => {
      const c15 = colIdx === 0 ? 'Table15_1' : `Table15_c${colIdx + 1}_1`;
      const p16 = colIdx === 0 ? 'Table16_' : `Table16_c${colIdx + 1}_`;
      const c17 = colIdx === 0 ? 'Table17_1' : `Table17_c${colIdx + 1}_1`;
      const p18 = colIdx === 0 ? 'Table18_' : `Table18_c${colIdx + 1}_`;
      setTextSafe(c15, sib.full_name, 9);
      sibMainKeys.forEach((key, r) => setTextSafe(`${p16}${r + 1}`, sib[key], 9));
      setTextSafe(c17, sib.spouse_name, 9);
      sibSpouseKeys.forEach((key, r) => setTextSafe(`${p18}${r + 1}`, sib[key], 9));
    });

    const govRelKeys = ['full_name', 'relation', 'race_nat_rel', 'occupation', 'workplace_phone', 'address_phone'];
    rowsOrDash(d.gov_relatives, 4).forEach((rel, colIdx) => {
      const pref = colIdx === 0 ? 'Table19_' : `Table19_c${colIdx + 1}_`;
      govRelKeys.forEach((key, r) => setTextSafe(`${pref}${r + 1}`, rel[key], 9));
    });

    const foreignRelKeys = ['full_name', 'relation', 'race_nat_rel', 'occupation', 'school_work', 'address', 'reason_abroad'];
    rowsOrDash(d.foreign_contacts, 3).forEach((rel, colIdx) => {
      const pref = colIdx === 0 ? 'Table20_' : `Table20_c${colIdx + 1}_`;
      foreignRelKeys.forEach((key, r) => setTextSafe(`${pref}${r + 1}`, rel[key], 9));
    });

    // ==================== PAGE 8 ====================
    rowsOrDash(d.cohabitants, 5).forEach((row, i) => {
      const r = i + 1;
      setTextSafe(`Table21_${r}`, row.full_name, 10);
      setTextSafe(`Table21_c2_${r}`, row.relation, 10);
    });

    rowsOrDash(d.close_friends, 5).forEach((row, i) => {
      const r = i + 1;
      setTextSafe(`Table22_${r}`, row.full_name, 9);
      setTextSafe(`Table22_c2_${r}`, row.years_known, 9);
      setTextSafe(`Table22_c3_${r}`, row.race_nat_rel, 9);
      setTextSafe(`Table22_c4_${r}`, row.address_phone, 9);
      setTextSafe(`Table22_c5_${r}`, row.workplace_phone, 9);
    });

    rowsOrDash(d.sponsors, 3).forEach((row, i) => {
      const r = i + 1;
      setTextSafe(`Table23_${r}`, row.full_name, 9);
      setTextSafe(`Table23_c2_${r}`, row.race_nat_rel, 9);
      setTextSafe(`Table23_c3_${r}`, row.address_phone, 9);
      setTextSafe(`Table23_c4_${r}`, row.workplace_phone, 9);
    });

    const stmtLines = splitLines(d.additional_statement, 2);
    setTextSafe('Text64', stmtLines[0] || '', 10);
    setTextSafe('Text65', stmtLines[1] || '', 10);
    setTextSafe('Text66', d.agency_name, 10);
    setTextSafe('Text558', p.prefix_rank, 10);
    setTextSafe('Text457', fullNameNoRank, 10);
    setTextSafe('Text458', d.supervisor_name_pos, 10);
    setTextSafe('Text559', d.supervisor_rank, 10);
    setTextSafe('Text560', d.record_date, 10);

    // ==================== PAGE 9 ====================
    setTextSafe('Text459', curr.house_no);
    setTextSafe('Text460', curr.village);
    setTextSafe('Text461', curr.moo);
    setTextSafe('Text462', curr.soi);
    setTextSafe('Text463', curr.road);
    setTextSafe('Text464', curr.subdistrict);
    setTextSafe('Text465', curr.district);
    setTextSafe('Text466', curr.province);
    setTextSafe('Text467', curr.phone || c.mobile_phone);

    setTextSafe('Text468', mi.house_owner_name);
    setTextSafe('Text469', mi.house_owner_phone);
    setTextSafe('Text470', mi.emergency_name);
    setTextSafe('Text471', mi.emergency_relation);
    setTextSafe('Text472', mi.emergency_house_no);
    setTextSafe('Text473', mi.emergency_village);
    setTextSafe('Text474', mi.emergency_moo);
    setTextSafe('Text475', mi.emergency_soi);
    setTextSafe('Text476', mi.emergency_road);
    setTextSafe('Text477', mi.emergency_subdistrict);
    setTextSafe('Text478', mi.emergency_district);
    setTextSafe('Text479', mi.emergency_province);
    setTextSafe('Text480', mi.emergency_phone);
    setTextSafe('Text561', p.prefix_rank, 10);
    setTextSafe('Text562', d.record_date, 10);

    // ==================== PAGE 10 ====================
    setTextSafe('Text481', fullNameWithRank);
    setTextSafe('Text482', p.gender);
    setTextSafe('Text483', p.blood_type);

    setTextSafe('Text484', reg.house_no);
    setTextSafe('Text485', reg.moo);
    setTextSafe('Text486', reg.village);
    setTextSafe('Text487', reg.soi);
    setTextSafe('Text488', reg.road);
    setTextSafe('Text489', reg.subdistrict);
    setTextSafe('Text490', reg.district);
    setTextSafe('Text491', reg.province);
    setTextSafe('Text492', reg.postal_code);

    if (d.curr_same_as_reg) {
      setCheckSafe('CheckBox7', false);
      setCheckSafe('CheckBox8', true);
    } else {
      const hasCurr = Boolean(curr.house_no || curr.province || curr.district);
      setCheckSafe('CheckBox7', hasCurr);
      setCheckSafe('CheckBox8', false);
      setTextSafe('Text493', curr.house_no);
      setTextSafe('Text494', curr.moo);
      setTextSafe('Text495', curr.village);
      setTextSafe('Text496', curr.soi);
      setTextSafe('Text497', curr.road);
      setTextSafe('Text498', curr.subdistrict);
      setTextSafe('Text499', curr.district);
      setTextSafe('Text500', curr.province);
      setTextSafe('Text501', curr.postal_code);
    }

    setTextSafe('Text502', c.mobile_phone);
    setTextSafe('Text503', c.home_phone);
    setTextSafe('Text504', c.office_phone);
    setTextSafe('Text505', c.email, 10);

    setTextSafe('Text563', p.prefix_rank, 10);
    setTextSafe('Text506', fullNameNoRank, 10);
    setTextSafe('Text564', d.supervisor_rank, 10);
    setTextSafe('Text565', d.supervisor_position, 10);
    setTextSafe('Text566', d.record_date, 10);

    // Update appearances with Thai font so Thai characters render on all PDF viewers
    form.updateFieldAppearances(thaiFont);

    if (pages[0] && photoDataUrl) {
      await embedImageDataUrl(pdfDoc, pages[0], photoDataUrl, PHOTO_BOX);
    }
    if (pages[8] && sketchMapDataUrl) {
      await embedImageDataUrl(pdfDoc, pages[8], sketchMapDataUrl, MAP_BOX);
    }

    if (flatten) {
      form.flatten();
    }

    return await pdfDoc.save();
  }

  // ==================== REVERSE PARSER: IMPORT FILLED ACROFORM PDF ====================
  async function parseRpp1PdfBytes(uint8Array) {
    const { PDFDocument, PDFTextField, PDFCheckBox } = global.PDFLib;
    const textMap = {};
    const checkMap = {};
    let nonEmptyCount = 0;

    const pdfDoc = await PDFDocument.load(uint8Array, { ignoreEncryption: true });
    const form = pdfDoc.getForm();
    const fields = form.getFields();

    for (const field of fields) {
      const name = field.getName();
      try {
        if (field instanceof PDFTextField) {
          const val = s(field.getText()).replace(/\s*\r?\n\s*/g, ' ');
          if (val && val !== '-') {
            textMap[name] = val;
            nonEmptyCount += 1;
          }
        } else if (field instanceof PDFCheckBox) {
          const checked = field.isChecked();
          checkMap[name] = checked;
          if (checked) nonEmptyCount += 1;
        }
      } catch {}
    }

    if (nonEmptyCount === 0) {
      return {
        parsedFieldsCount: 0,
        data: global.Rpp1Schema.createEmptyRpp1Data(),
      };
    }

    return {
      parsedFieldsCount: nonEmptyCount,
      data: buildRpp1DataFromMaps(textMap, checkMap),
    };
  }

  function buildRpp1DataFromMaps(textMap, checkMap) {
    const g = (name) => textMap[name] || '';
    const d = global.Rpp1Schema.createEmptyRpp1Data();

    d.personal.photo_date = g('Text67');
    d.personal.prefix_rank = firstNonEmpty(g('Pre'), g('Text198'), g('Text558'), g('Text561'), g('Text563'));
    d.personal.first_name = g('Name');
    d.personal.middle_name = g('Midname');
    d.personal.last_name = g('Text1');
    d.personal.gender = firstNonEmpty(g('Text2'), g('Text482'));
    d.personal.age = g('Text3');
    d.personal.prev_first_name = g('Text4');
    d.personal.name_change_doc = g('Text5');
    d.personal.prev_last_name = g('Text6');
    d.personal.surname_change_doc = g('Text7');
    d.personal.nickname = g('Text8');
    d.personal.national_id = g('Text9');
    d.personal.birth_date = g('Text10');
    d.personal.birth_place = g('Text11');
    d.personal.race = g('Text12') || 'ไทย';
    d.personal.nationality = g('Text13') || 'ไทย';
    d.personal.religion = g('Text14') || 'พุทธ';
    d.personal.prev_religion = g('Text15');
    d.personal.prev_nationality = g('Text16');
    d.personal.naturalization_doc = g('Text17');

    d.personal.height_cm = g('Text60');
    d.personal.weight_kg = g('Text61');
    d.personal.scar_mark = g('Text62');
    d.personal.blood_type = firstNonEmpty(g('Text63'), g('Text483'));

    if (!d.personal.first_name && g('Text481')) {
      const parts = g('Text481').split(/\s+/).filter(Boolean);
      if (parts.length >= 3) {
        d.personal.prefix_rank = d.personal.prefix_rank || parts[0];
        d.personal.first_name = parts[1];
        d.personal.last_name = parts.slice(2).join(' ');
      } else if (parts.length === 2) {
        d.personal.first_name = parts[0];
        d.personal.last_name = parts[1];
      }
    }

    d.reg_address = {
      house_no: firstNonEmpty(g('Text18'), g('Text484')),
      village: firstNonEmpty(g('Text19'), g('Text486')),
      moo: firstNonEmpty(g('Text20'), g('Text485')),
      soi: firstNonEmpty(g('Text21'), g('Text487')),
      road: firstNonEmpty(g('Text22'), g('Text488')),
      subdistrict: firstNonEmpty(g('Text23'), g('Text489')),
      district: firstNonEmpty(g('Text24'), g('Text490')),
      province: firstNonEmpty(g('Text25'), g('Text491')),
      postal_code: g('Text492'),
      phone: g('Text26'),
    };

    d.curr_same_as_reg = Boolean(checkMap.CheckBox8);
    d.curr_address = {
      house_no: firstNonEmpty(g('Text27'), g('Text459'), g('Text493')),
      village: firstNonEmpty(g('Text28'), g('Text460'), g('Text495')),
      moo: firstNonEmpty(g('Text29'), g('Text461'), g('Text494')),
      soi: firstNonEmpty(g('Text30'), g('Text462'), g('Text496')),
      road: firstNonEmpty(g('Text31'), g('Text463'), g('Text497')),
      subdistrict: firstNonEmpty(g('Text32'), g('Text464'), g('Text498')),
      district: firstNonEmpty(g('Text33'), g('Text465'), g('Text499')),
      province: firstNonEmpty(g('Text34'), g('Text466'), g('Text500')),
      postal_code: g('Text501'),
      phone: firstNonEmpty(g('Text35'), g('Text467')),
    };

    d.contact = {
      home_phone: firstNonEmpty(g('Text36'), g('Text503')),
      mobile_phone: firstNonEmpty(g('Text37'), g('Text502')),
      office_phone: g('Text504'),
      email: firstNonEmpty(g('Text38'), g('Text505')),
      line_id: g('Text39'),
      facebook: g('Text40'),
      instagram: g('Text41'),
      other_contact: g('Text42'),
    };

    d.alien = {
      alien_id_no: g('Text43'),
      alien_id_date: g('Text44'),
      alien_id_place: g('Text45'),
      alien_id_district: g('Text46'),
      alien_id_province: g('Text47'),
      residence_no: g('Text48'),
      residence_date: g('Text49'),
      residence_place: g('Text50'),
      residence_district: g('Text51'),
      residence_province: g('Text52'),
      thai_resident_id: g('Text53'),
      birth_country: g('Text54'),
      entry_date: g('Text55'),
      work_permit_no: g('Text56'),
      work_permit_issuer: g('Text57'),
      work_permit_issue_date: g('Text58'),
      work_permit_expire_date: g('Text59'),
    };

    const readRows = (count, mapper) => {
      const arr = [];
      for (let i = 1; i <= count; i++) {
        const obj = mapper(i);
        if (Object.values(obj).some((v) => s(v).length > 0)) arr.push(obj);
      }
      return arr;
    };

    d.addresses_15y = readRows(7, (r) => ({
      year_from: g(`Table1_${r}`),
      year_to: g(`Table1_c2_${r}`),
      address: g(`Table1_c3_${r}`),
    }));
    d.education = readRows(7, (r) => {
      const school_name = g(`Table2_c3_${r}`);
      const degree_major = g(`Table2_c4_${r}`);
      const gpa = g(`Table2_c5_${r}`);
      return {
        year_from: g(`Table2_${r}`),
        year_to: g(`Table2_c2_${r}`),
        school_name,
        degree_major,
        gpa,
        detail: [school_name, degree_major, gpa].filter(Boolean).join(' / '),
      };
    });
    d.activities = readRows(6, (r) => ({
      year_from: g(`Table3_${r}`),
      year_to: g(`Table3_c2_${r}`),
      institution: g(`Table3_c3_${r}`),
      position: g(`Table3_c4_${r}`),
    }));

    d.languages = readRows(5, (r) => ({
      language: g(`Table4_${r}`),
      read_level: g(`Table4_c2_${r}`),
      listen_level: g(`Table4_c3_${r}`),
      write_level: g(`Table4_c4_${r}`),
      speak_level: g(`Table4_c5_${r}`),
    }));
    d.work_history = readRows(8, (r) => ({
      year_from: g(`Table5_${r}`),
      year_to: g(`Table5_c2_${r}`),
      employer_info: g(`Table5_c3_${r}`),
      position: g(`Table5_c4_${r}`),
      reason_leave: g(`Table5_c5_${r}`),
    }));
    d.hobbies_special_jobs = g('Text195');
    d.military = {
      service_status: g('Text196'),
      reserve_status: g('Text197'),
      rank_override: g('Text198') && g('Text198') !== d.personal.prefix_rank ? g('Text198') : '',
      military_id_code: g('Text199'),
      branch_unit: g('Text200'),
      unit_location: g('Text201'),
      enlist_date: g('Text202'),
      discharge_date: g('Text203'),
      service_years: g('Text204'),
      discharge_reason: g('Text205'),
      last_commander: g('Text206'),
      special_duty_place: g('Text207'),
      special_duty_when: g('Text208'),
      special_duty_duration: g('Text209'),
      exemption_by: g('Text210'),
    };

    d.writing_social = [1, 2, 3, 4, 5, 6].map((r) => g(`Table6_${r}`)).filter(Boolean).join('\n');
    d.organizations = readRows(7, (r) => ({
      year_from: g(`Table7_${r}`),
      year_to: g(`Table7_c2_${r}`),
      detail: g(`Table7_c3_${r}`),
    }));
    d.foreign_travel = readRows(7, (r) => ({
      year_from: g(`Table8_${r}`),
      year_to: g(`Table8_c2_${r}`),
      city_country: g(`Table8_c3_${r}`),
      purpose_funding: g(`Table8_c4_${r}`),
    }));

    d.id_documents = readRows(4, (r) => ({
      doc_type: g(`Table9_${r}`),
      doc_no: g(`Table9_c2_${r}`),
      issued_at: g(`Table9_c3_${r}`),
      issue_expire_date: g(`Table9_c4_${r}`),
    }));
    d.legal_cases = readRows(4, (r) => ({
      date: g(`Table10_${r}`),
      location: g(`Table10_c2_${r}`),
      charge: g(`Table10_c3_${r}`),
      outcome: g(`Table10_c4_${r}`),
    }));
    d.disciplinary_history = [1, 2, 3].map((r) => g(`Table11_${r}`)).filter(Boolean).join('\n');

    const parentKeys = [
      'full_name', 'birth_date', 'birth_place', 'national_id',
      'race_religion', 'nationality_prev_curr', 'address_phone',
      'occupation_position', 'workplace_phone',
    ];
    parentKeys.forEach((key, idx) => {
      d.father[key] = g(`Table12_${idx + 1}`);
      d.mother[key] = g(`Table12_c2_${idx + 1}`);
    });

    for (const [label, cbName] of MARITAL_CHECKBOXES) {
      if (checkMap[cbName]) {
        d.marital_status = label;
        break;
      }
    }
    const spouseKeys = [
      'full_name', 'birth_date', 'birth_place', 'race_religion',
      'nationality_prev_curr', 'occupation_position', 'workplace_phone',
      'marriage_date', 'marriage_place', 'address_phone',
      'divorce_date', 'divorce_place', 'separation_reason', 'last_address_before_event',
    ];
    spouseKeys.forEach((key, idx) => {
      d.prev_spouse[key] = g(`Table13_${idx + 1}`);
      d.curr_spouse[key] = g(`Table13_c2_${idx + 1}`);
    });

    const childKeys = ['full_name', 'birth_date', 'race_nat_rel', 'address', 'occupation', 'school_work', 'phone'];
    for (let colIdx = 0; colIdx < 4; colIdx++) {
      const pref = colIdx === 0 ? 'Table14_' : `Table14_c${colIdx + 1}_`;
      const child = {};
      childKeys.forEach((key, r) => { child[key] = g(`${pref}${r + 1}`); });
      if (Object.values(child).some(Boolean)) d.children.push(child);
    }

    const sibMainKeys = ['birth_date', 'race_nat_rel', 'national_id', 'address', 'occupation', 'school_work', 'phone'];
    const sibSpouseKeys = ['spouse_race_nat_rel', 'spouse_occupation', 'spouse_school_work', 'spouse_phone'];
    for (let colIdx = 0; colIdx < 4; colIdx++) {
      const c15 = colIdx === 0 ? 'Table15_1' : `Table15_c${colIdx + 1}_1`;
      const p16 = colIdx === 0 ? 'Table16_' : `Table16_c${colIdx + 1}_`;
      const c17 = colIdx === 0 ? 'Table17_1' : `Table17_c${colIdx + 1}_1`;
      const p18 = colIdx === 0 ? 'Table18_' : `Table18_c${colIdx + 1}_`;
      const sib = { full_name: g(c15), spouse_name: g(c17) };
      sibMainKeys.forEach((key, r) => { sib[key] = g(`${p16}${r + 1}`); });
      sibSpouseKeys.forEach((key, r) => { sib[key] = g(`${p18}${r + 1}`); });
      if (Object.values(sib).some(Boolean)) d.siblings.push(sib);
    }

    const govRelKeys = ['full_name', 'relation', 'race_nat_rel', 'occupation', 'workplace_phone', 'address_phone'];
    for (let colIdx = 0; colIdx < 4; colIdx++) {
      const pref = colIdx === 0 ? 'Table19_' : `Table19_c${colIdx + 1}_`;
      const rel = {};
      govRelKeys.forEach((key, r) => { rel[key] = g(`${pref}${r + 1}`); });
      if (Object.values(rel).some(Boolean)) d.gov_relatives.push(rel);
    }

    const foreignRelKeys = ['full_name', 'relation', 'race_nat_rel', 'occupation', 'school_work', 'address', 'reason_abroad'];
    for (let colIdx = 0; colIdx < 3; colIdx++) {
      const pref = colIdx === 0 ? 'Table20_' : `Table20_c${colIdx + 1}_`;
      const rel = {};
      foreignRelKeys.forEach((key, r) => { rel[key] = g(`${pref}${r + 1}`); });
      if (Object.values(rel).some(Boolean)) d.foreign_contacts.push(rel);
    }

    d.cohabitants = readRows(5, (r) => ({
      full_name: g(`Table21_${r}`),
      relation: g(`Table21_c2_${r}`),
    }));
    d.close_friends = readRows(5, (r) => ({
      full_name: g(`Table22_${r}`),
      years_known: g(`Table22_c2_${r}`),
      race_nat_rel: g(`Table22_c3_${r}`),
      address_phone: g(`Table22_c4_${r}`),
      workplace_phone: g(`Table22_c5_${r}`),
    }));
    d.sponsors = readRows(3, (r) => ({
      full_name: g(`Table23_${r}`),
      race_nat_rel: g(`Table23_c2_${r}`),
      address_phone: g(`Table23_c3_${r}`),
      workplace_phone: g(`Table23_c4_${r}`),
    }));

    d.additional_statement = [g('Text64'), g('Text65')].filter(Boolean).join('\n');
    d.agency_name = g('Text66');
    d.supervisor_name_pos = g('Text458');
    d.supervisor_rank = firstNonEmpty(g('Text559'), g('Text564'));
    d.supervisor_position = g('Text565');
    d.record_date = firstNonEmpty(g('Text560'), g('Text562'), g('Text566'));

    d.map_info = {
      house_owner_name: g('Text468'),
      house_owner_phone: g('Text469'),
      emergency_name: g('Text470'),
      emergency_relation: g('Text471'),
      emergency_house_no: g('Text472'),
      emergency_village: g('Text473'),
      emergency_moo: g('Text474'),
      emergency_soi: g('Text475'),
      emergency_road: g('Text476'),
      emergency_subdistrict: g('Text477'),
      emergency_district: g('Text478'),
      emergency_province: g('Text479'),
      emergency_phone: g('Text480'),
    };

    return global.Rpp1Schema.normalizeRpp1Data(d);
  }

  global.Rpp1PdfEngine = {
    generateRpp1Pdf,
    parseRpp1PdfBytes,
    ensureAssets,
  };
})(window);

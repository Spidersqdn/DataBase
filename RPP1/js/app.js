// Main UI Controller for Standalone Offline RPP.1 PWA
// Zero network calls for user data — 100% client-side IndexedDB + pdf-lib

(function () {
  const STEPS = [
    { id: 1, title: '๑. ส่วนตัว & ที่อยู่', sub: 'ข้อ ๑–๘ (ซิงค์หน้า ๑, ๒, ๑๐)' },
    { id: 2, title: '๒. ที่อยู่ ๑๕ ปี / การศึกษา', sub: 'ข้อ ๙–๑๒' },
    { id: 3, title: '๓. การทำงาน & ทหาร', sub: 'ข้อ ๑๓–๑๕' },
    { id: 4, title: '๔. สมาคม / ตปท. / คดี', sub: 'ข้อ ๑๖–๒๐' },
    { id: 5, title: '๕. ครอบครัว', sub: 'ข้อ ๒๑–๒๔' },
    { id: 6, title: '๖. เครือญาติ & รับรอง', sub: 'ข้อ ๒๕–๓๐' },
    { id: 7, title: '๗. แผนที่ & ส่งออก PDF', sub: 'หน้า ๙ + ส่งออก PDF' },
  ];

  const MARITAL_OPTIONS = ['โสด', 'หมั้น', 'สมรส', 'หม้าย', 'แยกกันอยู่', 'หย่า'];
  const LANG_LEVELS = ['', 'ดีมาก', 'ดี', 'พอใช้'];
  const GENDER_OPTIONS = ['', 'ชาย', 'หญิง'];
  const BLOOD_OPTIONS = ['', 'A', 'B', 'AB', 'O', 'A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'];

  const state = {
    step: 1,
    data: window.Rpp1Schema.createEmptyRpp1Data(),
    photoDataUrl: '',
    sketchMapDataUrl: '',
    mapTab: 'upload', // 'upload' | 'canvas'
    updatedAt: '',
    exporting: false,
  };

  let saveTimer = null;
  let deferredInstallPrompt = null;

  function escapeHtml(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function getVal(obj, pathStr) {
    return pathStr.split('.').reduce((acc, k) => (acc && acc[k] !== undefined ? acc[k] : ''), obj);
  }

  function setVal(obj, pathStr, val) {
    const keys = pathStr.split('.');
    let cur = obj;
    for (let i = 0; i < keys.length - 1; i++) {
      if (!cur[keys[i]] || typeof cur[keys[i]] !== 'object') cur[keys[i]] = {};
      cur = cur[keys[i]];
    }
    cur[keys[keys.length - 1]] = val;
  }

  let toastTimer = null;
  function showToast(msg, duration = 3400) {
    const el = document.getElementById('toast');
    if (!el) return;
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('show'), duration);
  }

  function formatThaiTime(iso) {
    if (!iso) return 'ยังไม่ได้บันทึก';
    try {
      const d = new Date(iso);
      return `บันทึกลงเครื่องเมื่อ ${d.toLocaleTimeString('th-TH', { hour: '2-digit', minute: '2-digit', second: '2-digit' })}`;
    } catch {
      return 'บันทึกในเครื่องแล้ว';
    }
  }

  function updateProgressUI() {
    const pct = window.Rpp1Schema.calculateCompletion(state.data);
    const fill = document.getElementById('progressFill');
    const txt = document.getElementById('progressPct');
    if (fill) fill.style.width = `${pct}%`;
    if (txt) txt.textContent = `${pct}%`;
  }

  function scheduleSave(immediate = false) {
    updateProgressUI();
    const statusEl = document.getElementById('saveStatusText');
    if (statusEl) statusEl.textContent = 'กำลังบันทึกลงเครื่อง...';
    clearTimeout(saveTimer);
    const run = async () => {
      state.updatedAt = await window.Rpp1Storage.saveDraft({
        data: state.data,
        photoDataUrl: state.photoDataUrl,
        sketchMapDataUrl: state.sketchMapDataUrl,
      });
      if (statusEl) statusEl.textContent = formatThaiTime(state.updatedAt);
    };
    if (immediate) run();
    else saveTimer = setTimeout(run, 350);
  }

  // ==================== REUSABLE FIELD HELPERS ====================
  function fieldInput(pathStr, label, opts = {}) {
    const val = getVal(state.data, pathStr);
    const type = opts.type || 'text';
    const placeholder = opts.placeholder || '';
    const fullCls = opts.full ? ' full' : '';
    const dis = opts.disabled ? ' disabled' : '';

    if (opts.textarea) {
      return `
        <div class="field${fullCls}">
          <label>${escapeHtml(label)}</label>
          <textarea data-path="${pathStr}" rows="${opts.rows || 3}" placeholder="${escapeHtml(placeholder)}"${dis}>${escapeHtml(val)}</textarea>
        </div>
      `;
    }
    if (opts.options) {
      return `
        <div class="field${fullCls}">
          <label>${escapeHtml(label)}</label>
          <select data-path="${pathStr}"${dis}>
            ${opts.options
              .map((o) => `<option value="${escapeHtml(o)}" ${val === o ? 'selected' : ''}>${escapeHtml(o || '-- เลือก --')}</option>`)
              .join('')}
          </select>
        </div>
      `;
    }
    return `
      <div class="field${fullCls}">
        <label>${escapeHtml(label)}</label>
        <input type="${type}" data-path="${pathStr}" value="${escapeHtml(val)}" placeholder="${escapeHtml(placeholder)}"${dis} />
      </div>
    `;
  }

  function renderAddressGrid(prefix, disabledAll = false) {
    const items = [
      ['house_no', 'บ้านเลขที่'],
      ['village', 'หมู่บ้าน / อาคาร'],
      ['moo', 'หมู่ที่'],
      ['soi', 'ตรอก / ซอย'],
      ['road', 'ถนน'],
      ['subdistrict', 'ตำบล / แขวง'],
      ['district', 'อำเภอ / เขต'],
      ['province', 'จังหวัด'],
      ['postal_code', 'รหัสไปรษณีย์ (ใช้หน้า ๑๐)'],
      ['phone', 'โทรศัพท์ประจำที่อยู่'],
    ];
    return `
      <div class="form-grid">
        ${items.map(([k, lbl]) => fieldInput(`${prefix}.${k}`, lbl, { disabled: disabledAll })).join('')}
      </div>
    `;
  }

  function renderDynamicTable(arrayKey, title, hint, columns, maxRows) {
    const rows = Array.isArray(state.data[arrayKey]) ? state.data[arrayKey] : [];
    const canAdd = rows.length < maxRows;
    return `
      <section class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">${escapeHtml(title)}</h2>
            ${hint ? `<div class="card-hint">${escapeHtml(hint)} (สูงสุด ${maxRows} แถวใน PDF)</div>` : ''}
          </div>
          <button type="button" class="btn btn-primary btn-sm" data-add-row="${arrayKey}" data-max="${maxRows}" ${canAdd ? '' : 'disabled'}>
            + เพิ่มแถว (${rows.length}/${maxRows})
          </button>
        </div>
        ${rows.length === 0
          ? `<div class="card-hint" style="padding:8px 0;">ยังไม่มีรายการ — กดปุ่ม "+ เพิ่มแถว" เพื่อกรอกข้อมูล</div>`
          : `
            <div class="table-wrap">
              <table class="data-table">
                <thead>
                  <tr>
                    <th style="width:40px; text-align:center;">#</th>
                    ${columns.map((c) => `<th style="${c.width ? `width:${c.width};` : ''}">${escapeHtml(c.label)}</th>`).join('')}
                    <th style="width:52px; text-align:center;">ลบ</th>
                  </tr>
                </thead>
                <tbody>
                  ${rows.map((row, idx) => `
                    <tr>
                      <td style="text-align:center; color:var(--muted); font-weight:600;">${idx + 1}</td>
                      ${columns.map((c) => {
                        const v = row[c.key] || '';
                        if (c.options) {
                          return `<td><select data-arr="${arrayKey}" data-idx="${idx}" data-col="${c.key}">
                            ${c.options.map((o) => `<option value="${escapeHtml(o)}" ${v === o ? 'selected' : ''}>${escapeHtml(o || '-')}</option>`).join('')}
                          </select></td>`;
                        }
                        return `<td><input type="text" data-arr="${arrayKey}" data-idx="${idx}" data-col="${c.key}" value="${escapeHtml(v)}" placeholder="${escapeHtml(c.placeholder || '')}" /></td>`;
                      }).join('')}
                      <td style="text-align:center;">
                        <button type="button" class="btn btn-danger-outline btn-sm" data-del-row="${arrayKey}" data-idx="${idx}" title="ลบแถวนี้">✕</button>
                      </td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          `}
      </section>
    `;
  }

  function renderPersonCards(arrayKey, title, hint, fields, maxItems) {
    const items = Array.isArray(state.data[arrayKey]) ? state.data[arrayKey] : [];
    const canAdd = items.length < maxItems;
    return `
      <section class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">${escapeHtml(title)}</h2>
            ${hint ? `<div class="card-hint">${escapeHtml(hint)} (สูงสุด ${maxItems} คนใน PDF)</div>` : ''}
          </div>
          <button type="button" class="btn btn-primary btn-sm" data-add-row="${arrayKey}" data-max="${maxItems}" ${canAdd ? '' : 'disabled'}>
            + เพิ่มคนที่ ${items.length + 1} (${items.length}/${maxItems})
          </button>
        </div>
        ${items.length === 0
          ? `<div class="card-hint" style="padding:8px 0;">ยังไม่มีรายการ — กดปุ่ม "+ เพิ่ม" หากต้องการระบุ</div>`
          : items.map((item, idx) => `
              <div class="subcard">
                <div class="subcard-head">
                  <span>คนที่ ${idx + 1}</span>
                  <button type="button" class="btn btn-danger-outline btn-sm" data-del-row="${arrayKey}" data-idx="${idx}">ลบรายการนี้</button>
                </div>
                <div class="form-grid">
                  ${fields.map((f) => `
                    <div class="field${f.full ? ' full' : ''}">
                      <label>${escapeHtml(f.label)}</label>
                      <input type="text" data-arr="${arrayKey}" data-idx="${idx}" data-col="${f.key}" value="${escapeHtml(item[f.key] || '')}" placeholder="${escapeHtml(f.placeholder || '')}" />
                    </div>
                  `).join('')}
                </div>
              </div>
            `).join('')}
      </section>
    `;
  }

  // ==================== STEP RENDERERS ====================
  function renderStep1() {
    const sameReg = Boolean(state.data.curr_same_as_reg);
    return `
      <section class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">ข้อ ๑–๔ ข้อมูลส่วนตัวและรูปถ่าย</h2>
            <div class="card-hint">กรอกครั้งเดียว ระบบจะกระจายชื่อ ยศ เพศ กลุ่มเลือด ไปยังหน้า ๑, ๒, ๓, ๘, ๙, ๑๐ ให้อัตโนมัติ</div>
          </div>
        </div>

        <div class="photo-box">
          <div class="photo-preview photo-clickable" id="photoPreviewBox" role="button" tabindex="0" title="แตะ / คลิกเพื่อเพิ่มหรือเปลี่ยนรูปถ่าย">
            ${state.photoDataUrl ? `<img src="${state.photoDataUrl}" alt="รูปถ่ายหน้า ๑" />` : '📷<br/>แตะเพื่อเพิ่ม<br/>รูปถ่าย ๒ นิ้ว'}
          </div>
          <div style="flex:1; min-width:220px;">
            <div style="font-weight:700; color:var(--navy); margin-bottom:4px;">รูปถ่ายหน้าตรง (ฝังลงมุมขวาบนหน้า ๑ ของ PDF)</div>
            <div class="card-hint" style="margin-bottom:8px;">กดที่กรอบรูปหรือปุ่มด้านล่างเพื่อเลือกรูป (JPG / PNG) — เก็บในเครื่องเท่านั้น</div>
            <div style="display:flex; flex-wrap:wrap; gap:8px; align-items:center;">
              <label class="btn btn-primary btn-sm" style="margin:0;">
                📷 เลือกรูปถ่าย
                <input type="file" id="photoFileInput" accept="image/png,image/jpeg,image/webp" class="hidden" />
              </label>
              ${state.photoDataUrl ? `<button type="button" class="btn btn-danger-outline btn-sm" id="btnRemovePhoto">ลบรูป</button>` : ''}
              <div style="min-width:160px;">
                <input type="text" data-path="personal.photo_date" value="${escapeHtml(state.data.personal.photo_date)}" placeholder="ถ่ายเมื่อ (เช่น ม.ค. ๒๕๖๙)" style="padding:5px 8px; border:1px solid #cbd5e1; border-radius:7px; font-family:inherit; width:100%;" />
              </div>
            </div>
          </div>
        </div>

        <div class="form-grid">
          ${fieldInput('personal.prefix_rank', 'คำนำหน้านาม / ยศ', { placeholder: 'เช่น ร.อ., จ.ส.อ., นาย' })}
          ${fieldInput('personal.first_name', 'ชื่อตัว')}
          ${fieldInput('personal.middle_name', 'ชื่อรอง (ถ้ามี)')}
          ${fieldInput('personal.last_name', 'ชื่อสกุล')}
          ${fieldInput('personal.gender', 'เพศ', { options: GENDER_OPTIONS })}
          ${fieldInput('personal.age', 'อายุ (ปี)', { placeholder: 'เช่น 32' })}
          ${fieldInput('personal.nickname', 'ชื่อเล่น หรือชื่ออื่นๆ')}
          ${fieldInput('personal.national_id', 'เลขประจำตัวประชาชน ๑๓ หลัก', { placeholder: '1-xxxx-xxxxx-xx-x' })}
          ${fieldInput('personal.birth_date', 'วัน เดือน ปี เกิด', { placeholder: 'เช่น 15 ม.ค. 2538' })}
          ${fieldInput('personal.birth_place', 'สถานที่เกิด / โรงพยาบาลที่เกิด')}
          ${fieldInput('personal.race', 'เชื้อชาติ')}
          ${fieldInput('personal.nationality', 'สัญชาติ')}
          ${fieldInput('personal.religion', 'ศาสนา')}
          ${fieldInput('personal.prev_first_name', 'ชื่อตัวเดิม (ถ้าเคยเปลี่ยน)')}
          ${fieldInput('personal.name_change_doc', 'หลักฐานการเปลี่ยนชื่อ')}
          ${fieldInput('personal.prev_last_name', 'ชื่อสกุลเดิม (ถ้าเคยเปลี่ยน)')}
          ${fieldInput('personal.surname_change_doc', 'หลักฐานการเปลี่ยนชื่อสกุล')}
          ${fieldInput('personal.prev_religion', 'ศาสนาเดิม (ถ้ามี)')}
          ${fieldInput('personal.prev_nationality', 'สัญชาติเดิม (ถ้ามี)')}
          ${fieldInput('personal.naturalization_doc', 'หลักฐานการแปลงสัญชาติ (ถ้ามี)')}
        </div>
      </section>

      <section class="card">
        <div class="card-header">
          <h2 class="card-title">ข้อ ๘ ลักษณะทางกายภาพ</h2>
          <div class="card-hint">ซิงค์ไปยังหน้า ๒ และหน้า ๑๐</div>
        </div>
        <div class="form-grid">
          ${fieldInput('personal.height_cm', 'ส่วนสูง (ซม.)', { placeholder: 'เช่น 175' })}
          ${fieldInput('personal.weight_kg', 'น้ำหนัก (กก.)', { placeholder: 'เช่น 70' })}
          ${fieldInput('personal.blood_type', 'กลุ่มเลือด', { options: BLOOD_OPTIONS })}
          ${fieldInput('personal.scar_mark', 'ตำหนิ / แผลเป็น', { placeholder: 'เช่น แผลเป็นที่คิ้วขวา หรือ ไม่มี' })}
        </div>
      </section>

      <section class="card">
        <div class="card-header">
          <h2 class="card-title">ข้อ ๕ ที่อยู่ตามทะเบียนบ้าน</h2>
          <div class="card-hint">ซิงค์ไปยังหน้า ๑ และหน้า ๑๐</div>
        </div>
        ${renderAddressGrid('reg_address')}
      </section>

      <section class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">ข้อ ๖ ที่อยู่ปัจจุบัน & ช่องทางการติดต่อ</h2>
            <div class="card-hint">ซิงค์ไปยังหน้า ๑, หน้า ๙ (แผนที่) และหน้า ๑๐</div>
          </div>
          <label class="checkbox-row">
            <input type="checkbox" id="chkCurrSameAsReg" ${sameReg ? 'checked' : ''} />
            ที่อยู่ปัจจุบันตรงกับทะเบียนบ้าน
          </label>
        </div>
        ${sameReg
          ? `<div class="card-hint" style="margin-bottom:14px; color:var(--ok); font-weight:600;">✓ ใช้ที่อยู่ตามทะเบียนบ้านโดยอัตโนมัติ (หน้า ๑, ๙ และติ๊กช่อง "ตรงกับทะเบียนบ้าน" ในหน้า ๑๐)</div>`
          : `<div style="margin-bottom:14px;">${renderAddressGrid('curr_address')}</div>`}
        <div class="form-grid" style="padding-top:10px; border-top:1px solid #e6ecf3;">
          ${fieldInput('contact.mobile_phone', 'โทรศัพท์มือถือ', { type: 'tel' })}
          ${fieldInput('contact.home_phone', 'โทรศัพท์บ้าน', { type: 'tel' })}
          ${fieldInput('contact.office_phone', 'โทรศัพท์สำนักงาน (หน้า ๑๐)', { type: 'tel' })}
          ${fieldInput('contact.email', 'E-mail', { type: 'email' })}
          ${fieldInput('contact.line_id', 'Line ID')}
          ${fieldInput('contact.facebook', 'Facebook')}
          ${fieldInput('contact.instagram', 'Instagram')}
          ${fieldInput('contact.other_contact', 'ช่องทางติดต่ออื่นๆ')}
        </div>
      </section>

      <details class="collapsible">
        <summary>ข้อ ๗ ข้อมูลคนต่างด้าว / บุคคลบนพื้นที่สูง (คลิกเปิดเฉพาะกรณีที่มีข้อมูล)</summary>
        <div class="collapsible-body">
          <div class="form-grid">
            ${fieldInput('alien.alien_id_no', 'ใบสำคัญประจำตัวคนต่างด้าวเลขที่')}
            ${fieldInput('alien.alien_id_date', 'ลงวันที่')}
            ${fieldInput('alien.alien_id_place', 'ออกให้ ณ')}
            ${fieldInput('alien.alien_id_district', 'อำเภอ/เขต')}
            ${fieldInput('alien.alien_id_province', 'จังหวัด')}
            ${fieldInput('alien.residence_no', 'ใบสำคัญถิ่นที่อยู่เลขที่')}
            ${fieldInput('alien.residence_date', 'ลงวันที่')}
            ${fieldInput('alien.residence_place', 'ออกให้ ณ')}
            ${fieldInput('alien.residence_district', 'อำเภอ/เขต')}
            ${fieldInput('alien.residence_province', 'จังหวัด')}
            ${fieldInput('alien.thai_resident_id', 'เลขประจำตัวบุคคลที่ไม่มีสถานะทางทะเบียน')}
            ${fieldInput('alien.birth_country', 'ประเทศที่เกิด')}
            ${fieldInput('alien.entry_date', 'วันที่เดินทางเข้ามาในราชอาณาจักร')}
            ${fieldInput('alien.work_permit_no', 'ใบอนุญาตทำงานเลขที่')}
            ${fieldInput('alien.work_permit_issuer', 'ออกให้โดย')}
            ${fieldInput('alien.work_permit_issue_date', 'วันที่ออกใบอนุญาต')}
            ${fieldInput('alien.work_permit_expire_date', 'วันหมดอายุ')}
          </div>
        </div>
      </details>
    `;
  }

  function renderStep2() {
    return `
      ${renderDynamicTable('addresses_15y', 'ข้อ ๙ ที่อยู่ในระยะ ๑๕ ปีที่ผ่านมา', 'เรียงจากอดีตถึงปัจจุบัน', [
        { key: 'year_from', label: 'ตั้งแต่ (พ.ศ.)', width: '110px', placeholder: '2555' },
        { key: 'year_to', label: 'ถึง (พ.ศ.)', width: '110px', placeholder: '2560' },
        { key: 'address', label: 'ที่อยู่ (บ้านเลขที่ หมู่ ตำบล อำเภอ จังหวัด)' },
      ], 7)}

      ${renderDynamicTable('education', 'ข้อ ๑๐ การศึกษา / หลักสูตรทางทหาร', 'เรียงตามลำดับก่อนหลัง — แยกชื่อสถานศึกษา วุฒิการศึกษา และคะแนนเฉลี่ยสะสมตรงตามแบบฟอร์ม รปภ.๑', [
        { key: 'year_from', label: 'ตั้งแต่ (พ.ศ.)', width: '95px', placeholder: '2555' },
        { key: 'year_to', label: 'ถึง (พ.ศ.)', width: '95px', placeholder: '2557' },
        { key: 'school_name', label: 'ชื่อสถานศึกษา', placeholder: 'เช่น โรงเรียนเตรียมทหาร' },
        { key: 'degree_major', label: 'วุฒิการศึกษา (สาขาวิชาเอก)', placeholder: 'เช่น มัธยมศึกษา / ปริญญาตรี' },
        { key: 'gpa', label: 'คะแนนเฉลี่ยสะสม', width: '120px', placeholder: 'เช่น 3.81' },
      ], 7)}

      ${renderDynamicTable('activities', 'ข้อ ๑๑ กิจกรรมพิเศษในสถานศึกษา', 'ชมรม สโมสร กิจกรรมนักศึกษา', [
        { key: 'year_from', label: 'ตั้งแต่', width: '100px' },
        { key: 'year_to', label: 'ถึง', width: '100px' },
        { key: 'institution', label: 'สถานศึกษา / ชมรม' },
        { key: 'position', label: 'ตำแหน่ง / หน้าที่' },
      ], 6)}

      ${renderDynamicTable('languages', 'ข้อ ๑๒ ความสามารถด้านภาษา', 'เลือกความชำนาญ: ดีมาก / ดี / พอใช้', [
        { key: 'language', label: 'ภาษา', placeholder: 'เช่น อังกฤษ' },
        { key: 'read_level', label: 'อ่าน', width: '115px', options: LANG_LEVELS },
        { key: 'listen_level', label: 'ฟัง', width: '115px', options: LANG_LEVELS },
        { key: 'write_level', label: 'เขียน', width: '115px', options: LANG_LEVELS },
        { key: 'speak_level', label: 'พูด', width: '115px', options: LANG_LEVELS },
      ], 5)}
    `;
  }

  function renderStep3() {
    return `
      ${renderDynamicTable('work_history', 'ข้อ ๑๓ ประวัติการทำงานหรือรับราชการ', 'ระบุสถานที่ทำงาน ตำแหน่ง และเหตุที่ออก/โยกย้าย', [
        { key: 'year_from', label: 'ตั้งแต่', width: '95px' },
        { key: 'year_to', label: 'ถึง', width: '95px' },
        { key: 'employer_info', label: 'ชื่อหน่วยงาน / นายจ้าง / ที่ตั้ง' },
        { key: 'position', label: 'ตำแหน่ง / หน้าที่' },
        { key: 'reason_leave', label: 'เหตุที่ออก / คำสั่ง' },
      ], 8)}

      <section class="card">
        <div class="card-header">
          <h2 class="card-title">ข้อ ๑๔ อาชีพพิเศษอื่นๆ และงานอดิเรก</h2>
        </div>
        <div class="form-grid">
          ${fieldInput('hobbies_special_jobs', 'อาชีพพิเศษ / ความสามารถพิเศษ / งานอดิเรก', { full: true, placeholder: 'เช่น วิ่ง, ถ่ายภาพ, คอมพิวเตอร์' })}
        </div>
      </section>

      <section class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">ข้อ ๑๕ การรับราชการทหาร</h2>
            <div class="card-hint">หากเว้น "ยศในข้อ ๑๕" ว่างไว้ ระบบจะดึงยศจากข้อ ๑ มาเติมให้อัตโนมัติ</div>
          </div>
        </div>
        <div class="form-grid">
          ${fieldInput('military.service_status', 'สถานะปัจจุบัน', { placeholder: 'ทหารประจำการ / ทหารกองหนุน' })}
          ${fieldInput('military.reserve_status', 'หรือกำลังพลสำรอง (ถ้ามี)')}
          ${fieldInput('military.military_id_code', 'เลขประจำตัวทหาร / เครื่องหมายทะเบียนทหาร')}
          ${fieldInput('military.rank_override', 'ยศในข้อ ๑๕ (เว้นว่างถ้าเหมือนข้อ ๑)')}
          ${fieldInput('military.branch_unit', 'เหล่า และสังกัด')}
          ${fieldInput('military.unit_location', 'ที่ตั้งของหน่วย')}
          ${fieldInput('military.enlist_date', 'เข้าประจำการเมื่อ')}
          ${fieldInput('military.discharge_date', 'ถึง (เช่น ปัจจุบัน)')}
          ${fieldInput('military.service_years', 'จำนวนปีที่รับราชการมาแล้ว')}
          ${fieldInput('military.discharge_reason', 'เหตุที่ออก (ถ้ามี)')}
          ${fieldInput('military.last_commander', 'ผู้บังคับบัญชาโดยตรงคนสุดท้าย')}
          ${fieldInput('military.special_duty_place', 'เคยไปปฏิบัติราชการพิเศษที่')}
          ${fieldInput('military.special_duty_when', 'เมื่อ')}
          ${fieldInput('military.special_duty_duration', 'ระยะเวลา')}
          ${fieldInput('military.exemption_by', 'ได้รับการยกเว้นการเกณฑ์ทหาร โดย (ถ้ามี)')}
        </div>
      </section>
    `;
  }

  function renderStep4() {
    return `
      <section class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">ข้อ ๑๖ การเป็นนักเขียน / ผู้ดูแลสื่อสังคมออนไลน์</h2>
            <div class="card-hint">พิมพ์ขึ้นบรรทัดใหม่ได้สูงสุด ๖ บรรทัดใน PDF</div>
          </div>
        </div>
        <div class="form-grid">
          ${fieldInput('writing_social', 'รายละเอียดงานเขียน / เพจ / ช่องสื่อสังคมออนไลน์ (ถ้ามี)', { full: true, textarea: true, rows: 4 })}
        </div>
      </section>

      ${renderDynamicTable('organizations', 'ข้อ ๑๗ สมาชิกพรรคการเมือง สมาคม สโมสร กลุ่มออนไลน์', 'ระบุชื่อองค์กรและตำแหน่ง', [
        { key: 'year_from', label: 'ตั้งแต่', width: '100px' },
        { key: 'year_to', label: 'ถึง', width: '100px' },
        { key: 'detail', label: 'ชื่อพรรคการเมือง / สมาคม / สโมสร / กลุ่ม และตำแหน่ง' },
      ], 7)}

      ${renderDynamicTable('foreign_travel', 'ข้อ ๑๘ การเดินทางไปต่างประเทศ', 'ระบุเมือง ประเทศ วัตถุประสงค์ และผู้สนับสนุนค่าใช้จ่าย', [
        { key: 'year_from', label: 'ตั้งแต่', width: '100px' },
        { key: 'year_to', label: 'ถึง', width: '100px' },
        { key: 'city_country', label: 'เมือง / ประเทศ' },
        { key: 'purpose_funding', label: 'วัตถุประสงค์ / แหล่งทุน' },
      ], 7)}

      ${renderDynamicTable('id_documents', 'ข้อ ๑๙ หนังสือสำคัญแสดงตน', 'เช่น บัตรประจำตัวข้าราชการ, หนังสือเดินทาง (Passport), ใบขับขี่', [
        { key: 'doc_type', label: 'ประเภทเอกสาร' },
        { key: 'doc_no', label: 'เลขที่' },
        { key: 'issued_at', label: 'ออกให้ ณ / หน่วยงาน' },
        { key: 'issue_expire_date', label: 'วันออกบัตร - วันหมดอายุ' },
      ], 4)}

      ${renderDynamicTable('legal_cases', 'ข้อ ๒๐ คดีความ (ถ้าเคยมี)', 'คดีแพ่ง คดีอาญา หรือการถูกจับกุม', [
        { key: 'date', label: 'วัน/เดือน/ปี', width: '115px' },
        { key: 'location', label: 'สถานที่ / ศาล' },
        { key: 'charge', label: 'ข้อหา / มูลคดี' },
        { key: 'outcome', label: 'ผลคดี' },
      ], 4)}

      <section class="card">
        <div class="card-header">
          <h2 class="card-title">ข้อ ๒๐ (ต่อ) ประวัติการรับโทษทางวินัย</h2>
          <div class="card-hint">สูงสุด ๓ บรรทัดใน PDF</div>
        </div>
        <div class="form-grid">
          ${fieldInput('disciplinary_history', 'รายละเอียดโทษทางวินัย (ถ้าไม่มีให้เว้นว่างหรือพิมพ์ "ไม่มี")', { full: true, textarea: true, rows: 3 })}
        </div>
      </section>
    `;
  }

  function renderParentBlock(prefix, title) {
    return `
      <div class="subcard">
        <div class="subcard-head"><span>${escapeHtml(title)}</span></div>
        <div class="form-grid">
          ${fieldInput(`${prefix}.full_name`, 'ชื่อ - สกุล (หากถึงแก่กรรมระบุด้วย)')}
          ${fieldInput(`${prefix}.birth_date`, 'วัน เดือน ปี เกิด')}
          ${fieldInput(`${prefix}.birth_place`, 'สถานที่เกิด')}
          ${fieldInput(`${prefix}.national_id`, 'เลขประจำตัวประชาชน')}
          ${fieldInput(`${prefix}.race_religion`, 'เชื้อชาติ / ศาสนา')}
          ${fieldInput(`${prefix}.nationality_prev_curr`, 'สัญชาติเดิม / ปัจจุบัน')}
          ${fieldInput(`${prefix}.address_phone`, 'ที่อยู่และโทรศัพท์', { full: true })}
          ${fieldInput(`${prefix}.occupation_position`, 'อาชีพและตำแหน่ง')}
          ${fieldInput(`${prefix}.workplace_phone`, 'สถานที่ทำงานและโทรศัพท์')}
        </div>
      </div>
    `;
  }

  function renderSpouseBlock(prefix, title) {
    return `
      <div class="subcard">
        <div class="subcard-head"><span>${escapeHtml(title)}</span></div>
        <div class="form-grid">
          ${fieldInput(`${prefix}.full_name`, 'ชื่อ - สกุล (รวมสกุลเดิม)')}
          ${fieldInput(`${prefix}.birth_date`, 'วัน เดือน ปี เกิด')}
          ${fieldInput(`${prefix}.birth_place`, 'สถานที่เกิด')}
          ${fieldInput(`${prefix}.race_religion`, 'เชื้อชาติ / ศาสนา')}
          ${fieldInput(`${prefix}.nationality_prev_curr`, 'สัญชาติเดิม / ปัจจุบัน')}
          ${fieldInput(`${prefix}.occupation_position`, 'อาชีพและตำแหน่ง')}
          ${fieldInput(`${prefix}.workplace_phone`, 'สถานที่ทำงานและโทรศัพท์')}
          ${fieldInput(`${prefix}.marriage_date`, 'วัน เดือน ปี ที่สมรส')}
          ${fieldInput(`${prefix}.marriage_place`, 'สถานที่จดทะเบียนสมรส')}
          ${fieldInput(`${prefix}.address_phone`, 'ที่อยู่ปัจจุบันและโทรศัพท์', { full: true })}
          ${fieldInput(`${prefix}.divorce_date`, 'วันหย่า / เสียชีวิต (ถ้ามี)')}
          ${fieldInput(`${prefix}.divorce_place`, 'สถานที่หย่า (ถ้ามี)')}
          ${fieldInput(`${prefix}.separation_reason`, 'เหตุที่แยกกันอยู่/หย่า')}
          ${fieldInput(`${prefix}.last_address_before_event`, 'ที่อยู่ครั้งสุดท้ายก่อนแยก/เสียชีวิต')}
        </div>
      </div>
    `;
  }

  function renderStep5() {
    return `
      <section class="card">
        <div class="card-header">
          <h2 class="card-title">ข้อ ๒๑ บิดา และมารดา</h2>
        </div>
        <div class="form-grid-2">
          ${renderParentBlock('father', 'ข้อมูลบิดา')}
          ${renderParentBlock('mother', 'ข้อมูลมารดา')}
        </div>
      </section>

      <section class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">ข้อ ๒๒ สถานภาพการสมรส และคู่สมรส</h2>
            <div class="card-hint">ระบบจะติ๊กเครื่องหมาย ✓ ลงช่องสถานภาพหน้า ๖ ให้อัตโนมัติ</div>
          </div>
          <div style="min-width:190px;">
            ${fieldInput('marital_status', 'สถานภาพสมรส', { options: MARITAL_OPTIONS })}
          </div>
        </div>
        <div class="form-grid-2">
          ${renderSpouseBlock('curr_spouse', 'คู่สมรสปัจจุบัน')}
          ${renderSpouseBlock('prev_spouse', 'คู่สมรสเดิม (ถ้าเคยมี)')}
        </div>
      </section>

      ${renderPersonCards('children', 'ข้อ ๒๓ บุตร', 'กรอกข้อมูลบุตร (ถ้ามี)', [
        { key: 'full_name', label: 'ชื่อ - สกุล' },
        { key: 'birth_date', label: 'วัน เดือน ปี เกิด' },
        { key: 'race_nat_rel', label: 'เชื้อชาติ / สัญชาติ / ศาสนา' },
        { key: 'occupation', label: 'อาชีพ / กำลังศึกษา' },
        { key: 'school_work', label: 'สถานศึกษา / ที่ทำงาน' },
        { key: 'phone', label: 'โทรศัพท์' },
        { key: 'address', label: 'ที่อยู่ปัจจุบัน', full: true },
      ], 4)}

      ${renderPersonCards('siblings', 'ข้อ ๒๔ พี่น้องร่วมบิดามารดา และคู่สมรส', 'กรอกข้อมูลพี่น้อง', [
        { key: 'full_name', label: 'ชื่อ - สกุล พี่น้อง' },
        { key: 'birth_date', label: 'วัน เดือน ปี เกิด' },
        { key: 'race_nat_rel', label: 'เชื้อชาติ / สัญชาติ / ศาสนา' },
        { key: 'national_id', label: 'เลขประจำตัวประชาชน' },
        { key: 'occupation', label: 'อาชีพ' },
        { key: 'school_work', label: 'สถานที่ทำงาน / ศึกษา' },
        { key: 'phone', label: 'โทรศัพท์' },
        { key: 'address', label: 'ที่อยู่ปัจจุบัน', full: true },
        { key: 'spouse_name', label: 'ชื่อ - สกุล คู่สมรสของพี่น้อง' },
        { key: 'spouse_race_nat_rel', label: 'เชื้อชาติ/สัญชาติ/ศาสนา (คู่สมรส)' },
        { key: 'spouse_occupation', label: 'อาชีพ (คู่สมรส)' },
        { key: 'spouse_school_work', label: 'ที่ทำงาน (คู่สมรส)' },
        { key: 'spouse_phone', label: 'โทรศัพท์ (คู่สมรส)' },
      ], 4)}
    `;
  }

  function renderStep6() {
    return `
      ${renderPersonCards('gov_relatives', 'ข้อ ๒๕ ญาติที่รับราชการ', 'ญาติสนิทที่รับราชการทหาร ตำรวจ หรือพลเรือน', [
        { key: 'full_name', label: 'ยศ ชื่อ - สกุล' },
        { key: 'relation', label: 'เกี่ยวข้องเป็น' },
        { key: 'race_nat_rel', label: 'เชื้อชาติ / สัญชาติ / ศาสนา' },
        { key: 'occupation', label: 'ตำแหน่ง / อาชีพ' },
        { key: 'workplace_phone', label: 'สถานที่ทำงานและโทรศัพท์' },
        { key: 'address_phone', label: 'ที่อยู่และโทรศัพท์', full: true },
      ], 4)}

      ${renderPersonCards('foreign_contacts', 'ข้อ ๒๖ ญาติหรือเพื่อนที่อยู่ในต่างประเทศ', 'ระบุเฉพาะกรณีที่มี', [
        { key: 'full_name', label: 'ชื่อ - สกุล' },
        { key: 'relation', label: 'เกี่ยวข้องเป็น' },
        { key: 'race_nat_rel', label: 'เชื้อชาติ / สัญชาติ / ศาสนา' },
        { key: 'occupation', label: 'อาชีพ' },
        { key: 'school_work', label: 'สถานที่ทำงาน / ศึกษา' },
        { key: 'address', label: 'ที่อยู่ในต่างประเทศ', full: true },
        { key: 'reason_abroad', label: 'เหตุที่ไปอยู่ต่างประเทศ', full: true },
      ], 3)}

      ${renderDynamicTable('cohabitants', 'ข้อ ๒๗ ผู้ร่วมอาศัยอยู่ในที่อยู่ปัจจุบัน', 'ระบุชื่อและความสัมพันธ์', [
        { key: 'full_name', label: 'ชื่อ - สกุล' },
        { key: 'relation', label: 'เกี่ยวข้องเป็น' },
      ], 5)}

      ${renderDynamicTable('close_friends', 'ข้อ ๒๘ ผู้ใกล้ชิดสนิทสนม', 'เพื่อนสนิทหรือผู้ที่รู้จักคุ้นเคยดี', [
        { key: 'full_name', label: 'ชื่อ - สกุล' },
        { key: 'years_known', label: 'รู้จักมากี่ปี', width: '95px' },
        { key: 'race_nat_rel', label: 'เชื้อชาติ/สัญชาติ/ศาสนา' },
        { key: 'address_phone', label: 'ที่อยู่และโทรศัพท์' },
        { key: 'workplace_phone', label: 'ที่ทำงานและโทรศัพท์' },
      ], 5)}

      ${renderDynamicTable('sponsors', 'ข้อ ๒๙ ผู้อุปการะช่วยเหลือ', 'บุคคลที่อุปการะหรือให้การช่วยเหลือ (ถ้ามี)', [
        { key: 'full_name', label: 'ชื่อ - สกุล' },
        { key: 'race_nat_rel', label: 'เชื้อชาติ/สัญชาติ/ศาสนา' },
        { key: 'address_phone', label: 'ที่อยู่และโทรศัพท์' },
        { key: 'workplace_phone', label: 'ที่ทำงานและโทรศัพท์' },
      ], 3)}

      <section class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">ข้อ ๓๐ คำชี้แจงเพิ่มเติม และการรับรองประวัติ</h2>
            <div class="card-hint">ชื่อและยศเจ้าของประวัติจะถูกซิงค์ไปยังลายเซ็นหน้า ๘, ๙, ๑๐ อัตโนมัติ</div>
          </div>
        </div>
        <div class="form-grid">
          ${fieldInput('additional_statement', 'คำชี้แจงอื่นๆ เพิ่มเติม (สูงสุด ๒ บรรทัดใน PDF)', { full: true, textarea: true, rows: 2 })}
          ${fieldInput('agency_name', 'ชื่อหน่วย / ส่วนราชการ (ในคำรับรองหน้า ๘)', { placeholder: 'เช่น กองพันบินที่ ...' })}
          ${fieldInput('record_date', 'วัน เดือน ปี ที่บันทึก (ซิงค์หน้า ๘, ๙, ๑๐)', { placeholder: 'เช่น 8 ธ.ค. 2569' })}
          ${fieldInput('supervisor_name_pos', 'ผู้ควบคุมการบันทึกประวัติ (ยศ ชื่อ ตำแหน่ง - หน้า ๘)')}
          ${fieldInput('supervisor_rank', 'ยศเจ้าหน้าที่ผู้ควบคุม (หน้า ๘, ๑๐)')}
          ${fieldInput('supervisor_position', 'ตำแหน่งเจ้าหน้าที่ผู้ควบคุม (หน้า ๑๐)')}
        </div>
      </section>
    `;
  }

  function renderStep7() {
    const isCanvas = state.mapTab === 'canvas';
    return `
      <section class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">หน้า ๙ เจ้าบ้าน และผู้ติดต่อในกรณีเร่งด่วน</h2>
            <div class="card-hint">ที่อยู่ปัจจุบันของเจ้าของประวัติจะถูกดึงจากข้อ ๖ มาใส่ในหน้า ๙ ให้อัตโนมัติ</div>
          </div>
        </div>
        <div class="form-grid">
          ${fieldInput('map_info.house_owner_name', 'ชื่อเจ้าบ้าน (ที่อยู่ปัจจุบัน)')}
          ${fieldInput('map_info.house_owner_phone', 'โทรศัพท์เจ้าบ้าน', { type: 'tel' })}
          ${fieldInput('map_info.emergency_name', 'บุคคลที่จะขอให้ตามตัวได้ในกรณีเร่งด่วน')}
          ${fieldInput('map_info.emergency_relation', 'เกี่ยวข้องเป็น')}
          ${fieldInput('map_info.emergency_phone', 'โทรศัพท์ผู้ติดต่อเร่งด่วน', { type: 'tel' })}
          ${fieldInput('map_info.emergency_house_no', 'บ้านเลขที่ (ผู้ติดต่อเร่งด่วน)')}
          ${fieldInput('map_info.emergency_village', 'หมู่บ้าน')}
          ${fieldInput('map_info.emergency_moo', 'หมู่ที่')}
          ${fieldInput('map_info.emergency_soi', 'ตรอก / ซอย')}
          ${fieldInput('map_info.emergency_road', 'ถนน')}
          ${fieldInput('map_info.emergency_subdistrict', 'ตำบล / แขวง')}
          ${fieldInput('map_info.emergency_district', 'อำเภอ / เขต')}
          ${fieldInput('map_info.emergency_province', 'จังหวัด')}
        </div>
      </section>

      <section class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">หน้า ๙ แผนที่สังเขปแสดงที่ตั้งที่อยู่ปัจจุบัน</h2>
            <div class="card-hint">กดที่กรอบแผนที่เพื่อเปิดแผนที่ (ถนน OSM / ดาวเทียม) ปรับซูมเข้า-ออกและครอปตามที่เห็น พร้อมใส่สัญลักษณ์ที่หมายและทิศเหนือมุมขวาบนอัตโนมัติ</div>
          </div>
        </div>

        <div class="map-tabs" style="flex-wrap:wrap;">
          <button type="button" class="btn btn-sm btn-gold" id="btnOpenOsmMap">🗺️ เปิดแผนที่ (ถนน / ดาวเทียม)</button>
          <button type="button" class="btn btn-sm ${!isCanvas ? 'btn-primary' : ''}" id="tabMapUpload">🖼 ดู/อัปโหลดรูปแผนที่</button>
          <button type="button" class="btn btn-sm ${isCanvas ? 'btn-primary' : ''}" id="tabMapCanvas">✏️ วาดเพิ่มเติมบนหน้าจอ</button>
          ${state.sketchMapDataUrl ? `<button type="button" class="btn btn-danger-outline btn-sm" id="btnRemoveMap">ลบภาพแผนที่</button>` : ''}
        </div>

        ${!isCanvas
          ? `
            <div class="map-click-box" id="mapClickBox" title="คลิกเพื่อเปิดแผนที่เลือกจุด ปรับซูม และครอปตามกรอบ">
              <div style="display:flex; flex-wrap:wrap; align-items:center; gap:8px; margin-bottom:8px;">
                <span style="font-weight:700; color:var(--navy);">🗺️ กดที่กรอบแผนที่นี้เพื่อเปิดแผนที่ (ถนน / ดาวเทียม) ปรับซูมและครอป</span>
                <label class="btn btn-sm" style="margin:0;" id="lblUploadMapFile">
                  📁 หรืออัปโหลดรูปเอง
                  <input type="file" id="mapFileInput" accept="image/png,image/jpeg,image/webp" class="hidden" />
                </label>
              </div>
              ${state.sketchMapDataUrl
                ? `<img src="${state.sketchMapDataUrl}" alt="แผนที่สังเขป" class="map-preview-img" />`
                : `<div style="padding:36px 16px; text-align:center; color:var(--muted); background:#fff; border-radius:8px; border:1px solid var(--border);">
                    <div style="font-size:1.8rem; margin-bottom:4px;">🗺️</div>
                    <div style="font-weight:700; color:var(--navy);">แตะ / คลิกที่นี่เพื่อเปิดแผนที่ (ถนน OSM / ดาวเทียม)</div>
                    <div style="font-size:0.84rem; margin-top:4px;">ปักหมุดบ้านพัก • ปรับซูมเข้า-ออก • ครอปตามกรอบที่เห็น + สัญลักษณ์ที่หมาย + ทิศเหนือมุมขวาบน</div>
                  </div>`}
            </div>
          `
          : `
            <div class="map-toolbar" id="sketchToolbar">
              <button type="button" class="btn btn-sm active" data-tool="pen">✏️ ปากกา</button>
              <button type="button" class="btn btn-sm" data-tool="line">📏 เส้นตรง</button>
              <button type="button" class="btn btn-sm" data-tool="rect">▭ สี่เหลี่ยม</button>
              <button type="button" class="btn btn-sm" data-tool="house">🏠 ปักหมุดบ้าน</button>
              <button type="button" class="btn btn-sm" data-tool="north">🧭 ทิศเหนือ</button>
              <button type="button" class="btn btn-sm" data-tool="text">🔤 ข้อความ</button>
              <button type="button" class="btn btn-sm" data-tool="eraser">🧽 ยางลบ</button>
              <input type="color" data-color value="#111827" title="สีเส้น" style="width:34px; height:30px; border:1px solid #cbd5e1; border-radius:6px; cursor:pointer;" />
              <button type="button" class="btn btn-sm" data-tool="undo">↩ ย้อนกลับ</button>
              <button type="button" class="btn btn-danger-outline btn-sm" data-tool="clear">ล้างกระดาน</button>
            </div>
            <canvas id="sketchCanvas" class="sketch-canvas" width="720" height="480"></canvas>
          `}
      </section>

      <section class="export-panel">
        <h2 class="card-title" style="margin:0 0 6px;">ส่งออกไฟล์ PDF รปภ.๑ (ครบทั้ง ๑๐ หน้า)</h2>
        <div class="card-hint" style="color:#334155;">
          สร้างไฟล์ PDF ในเครื่องของคุณโดยตรง 100% (ไม่ส่งข้อมูลขึ้นอินเทอร์เน็ต) พร้อมฟอนต์ไทย TH SarabunPSK รูปถ่ายหน้า ๑ และแผนที่หน้า ๙ (กดแล้วจะแสดงตัวอย่างไฟล์ก่อนดาวน์โหลดหรือแชร์เข้า LINE)
        </div>
        <div class="export-actions">
          <button type="button" class="btn btn-gold" id="btnExportDbPdf">
            📄 ส่งออก PDF สำหรับนำเข้าฐานข้อมูล (แนะนำ)
          </button>
          <button type="button" class="btn btn-primary" id="btnExportFlatPdf">
            🖨 ส่งออก PDF แบบล็อกช่องสำหรับพิมพ์ (Flatten)
          </button>
          <button type="button" class="btn" id="btnBackupJsonBottom">
            💾 SAVE .json
          </button>
        </div>
        <div class="card-hint" style="margin-top:10px;">
          * โหมด <strong>"สำหรับนำเข้าฐานข้อมูล"</strong> จะคงช่องข้อมูล AcroForm ไว้ เพื่อให้ระบบฐานข้อมูล (SpiderINT) อ่านข้อมูลเข้าฐานข้อมูลได้แม่นยำ 100% ทุกช่อง
        </div>
      </section>
    `;
  }

  // ==================== RENDER & EVENT BINDING ====================
  function renderStepper() {
    const el = document.getElementById('stepper');
    if (!el) return;
    el.innerHTML = STEPS.map((st) => `
      <button type="button" class="step-btn ${st.id === state.step ? 'active' : ''}" data-goto-step="${st.id}">
        <span class="step-title">${st.title}</span>
        <span class="step-sub">${st.sub}</span>
      </button>
    `).join('');

    const ind = document.getElementById('stepIndicator');
    if (ind) ind.textContent = `ขั้นตอนที่ ${state.step} / ${STEPS.length}`;

    const prevBtn = document.getElementById('btnPrevStep');
    const nextBtn = document.getElementById('btnNextStep');
    if (prevBtn) prevBtn.disabled = state.step <= 1;
    if (nextBtn) {
      if (state.step >= STEPS.length) {
        nextBtn.textContent = '📄 ส่งออก PDF ทันที';
        nextBtn.classList.remove('btn-primary');
        nextBtn.classList.add('btn-gold');
      } else {
        nextBtn.textContent = 'ขั้นตอนถัดไป →';
        nextBtn.classList.add('btn-primary');
        nextBtn.classList.remove('btn-gold');
      }
    }
  }

  function renderCurrentStep() {
    renderStepper();
    const container = document.getElementById('stepContent');
    if (!container) return;

    const renderers = {
      1: renderStep1,
      2: renderStep2,
      3: renderStep3,
      4: renderStep4,
      5: renderStep5,
      6: renderStep6,
      7: renderStep7,
    };
    container.innerHTML = (renderers[state.step] || renderStep1)();
    bindStepDynamicWidgets();
    updateProgressUI();
  }

  function readFileAsDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ''));
      reader.onerror = () => reject(new Error('ไม่สามารถอ่านไฟล์รูปภาพได้'));
      reader.readAsDataURL(file);
    });
  }

  function bindStepDynamicWidgets() {
    // Photo upload (Step 1)
    const photoInput = document.getElementById('photoFileInput');
    const photoPreviewBox = document.getElementById('photoPreviewBox');
    if (photoPreviewBox && photoInput) {
      photoPreviewBox.addEventListener('click', () => photoInput.click());
      photoPreviewBox.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          photoInput.click();
        }
      });
    }
    if (photoInput) {
      photoInput.addEventListener('change', async (e) => {
        const file = e.target.files && e.target.files[0];
        if (!file) return;
        try {
          state.photoDataUrl = await readFileAsDataUrl(file);
          scheduleSave(true);
          renderCurrentStep();
          showToast('บันทึกรูปถ่ายลงเครื่องแล้ว');
        } catch (err) {
          showToast(err.message);
        }
      });
    }
    const removePhotoBtn = document.getElementById('btnRemovePhoto');
    if (removePhotoBtn) {
      removePhotoBtn.addEventListener('click', () => {
        state.photoDataUrl = '';
        scheduleSave(true);
        renderCurrentStep();
      });
    }

    // Current address same as registered (Step 1)
    const chkSame = document.getElementById('chkCurrSameAsReg');
    if (chkSame) {
      chkSame.addEventListener('change', (e) => {
        state.data.curr_same_as_reg = Boolean(e.target.checked);
        scheduleSave(true);
        renderCurrentStep();
      });
    }

    // Map tabs & upload & canvas (Step 7)
    const tabUpload = document.getElementById('tabMapUpload');
    const tabCanvas = document.getElementById('tabMapCanvas');
    if (tabUpload) {
      tabUpload.addEventListener('click', () => {
        state.mapTab = 'upload';
        renderCurrentStep();
      });
    }
    if (tabCanvas) {
      tabCanvas.addEventListener('click', () => {
        state.mapTab = 'canvas';
        renderCurrentStep();
      });
    }

    const openOsmHandler = () => {
      if (!window.Rpp1OsmPicker) {
        showToast('ไม่พบโมดูลแผนที่ OSM');
        return;
      }
      const p = state.data.personal;
      const defaultLabel = p.first_name ? `บ้านพัก ${p.prefix_rank || ''}${p.first_name}`.trim() : 'ที่หมาย (บ้านพัก)';
      window.Rpp1OsmPicker.openOsmPicker({
        initialLabel: defaultLabel,
        onSelect: (pngDataUrl) => {
          state.sketchMapDataUrl = pngDataUrl;
          state.mapTab = 'upload';
          scheduleSave(true);
          renderCurrentStep();
          showToast('ครอปแผนที่ตามกรอบพร้อมสัญลักษณ์ที่หมายและทิศเหนือเรียบร้อยแล้ว');
        },
      });
    };

    const btnOpenOsm = document.getElementById('btnOpenOsmMap');
    if (btnOpenOsm) btnOpenOsm.addEventListener('click', openOsmHandler);

    const mapClickBox = document.getElementById('mapClickBox');
    if (mapClickBox) {
      mapClickBox.addEventListener('click', (e) => {
        if (e.target.closest('#lblUploadMapFile') || e.target.id === 'mapFileInput') return;
        openOsmHandler();
      });
    }

    const mapInput = document.getElementById('mapFileInput');
    if (mapInput) {
      mapInput.addEventListener('change', async (e) => {
        const file = e.target.files && e.target.files[0];
        if (!file) return;
        try {
          state.sketchMapDataUrl = await readFileAsDataUrl(file);
          scheduleSave(true);
          renderCurrentStep();
          showToast('บันทึกภาพแผนที่ลงเครื่องแล้ว');
        } catch (err) {
          showToast(err.message);
        }
      });
    }

    const removeMapBtn = document.getElementById('btnRemoveMap');
    if (removeMapBtn) {
      removeMapBtn.addEventListener('click', () => {
        state.sketchMapDataUrl = '';
        scheduleSave(true);
        renderCurrentStep();
      });
    }

    const canvasEl = document.getElementById('sketchCanvas');
    const toolbarEl = document.getElementById('sketchToolbar');
    if (canvasEl) {
      window.Rpp1SketchCanvas.initSketchCanvas(canvasEl, toolbarEl, state.sketchMapDataUrl, (dataUrl) => {
        state.sketchMapDataUrl = dataUrl;
        scheduleSave();
      });
    }

    // Export buttons on Step 7
    const btnDb = document.getElementById('btnExportDbPdf');
    const btnFlat = document.getElementById('btnExportFlatPdf');
    const btnJsonB = document.getElementById('btnBackupJsonBottom');
    if (btnDb) btnDb.addEventListener('click', () => exportPdf(false));
    if (btnFlat) btnFlat.addEventListener('click', () => exportPdf(true));
    if (btnJsonB) btnJsonB.addEventListener('click', exportJsonBackup);
  }

  // ==================== EXPORT / SHARE / IMPORT ACTIONS ====================
  function buildFileName(ext, suffix = '') {
    const p = state.data.personal;
    const raw = [p.prefix_rank, p.first_name, p.last_name].filter(Boolean).join('_').trim();
    const safe = raw.replace(/[\\/:*?"<>|\s]+/g, '_') || 'แบบประวัติบุคคล';
    return `รปภ1_${safe}${suffix}.${ext}`;
  }

  function triggerDownload(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => {
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    }, 1000);
  }

  async function exportPdf(flatten = false) {
    return openGeneratedPdfPreview(flatten, 'export');
  }

  function openPdfSharePreviewModal(pdfBytes, filename, flatten = false) {
    const blob = new Blob([pdfBytes], { type: 'application/pdf' });
    const blobUrl = URL.createObjectURL(blob);
    const pdfFile = new File([pdfBytes], filename, { type: 'application/pdf' });
    const sizeKb = Math.max(1, Math.round(pdfBytes.length / 1024));
    const sizeLabel = sizeKb >= 1024 ? `${(sizeKb / 1024).toFixed(2)} MB` : `${sizeKb} KB`;
    const modeLabel = flatten ? 'โหมดล็อกช่องสำหรับพิมพ์ (Flatten)' : 'รูปแบบ AcroForm พร้อมนำเข้าฐานข้อมูล';

    const prevBodyOverflow = document.body.style.overflow;
    const prevHtmlOverflow = document.documentElement.style.overflow;
    document.body.style.overflow = 'hidden';
    document.documentElement.style.overflow = 'hidden';

    const backdrop = document.createElement('div');
    backdrop.className = 'osm-modal-backdrop';
    backdrop.innerHTML = `
      <div class="osm-modal" role="dialog" aria-modal="true" aria-label="ตัวอย่างไฟล์ PDF รปภ.๑">
        <div class="osm-modal-head">
          <div>
            <div style="font-weight:700; font-size:1rem;">📄 ตัวอย่างไฟล์ PDF (${escapeHtml(filename)})</div>
            <div style="font-size:0.78rem; color:#cbd5e1;">ขนาด ${sizeLabel} • ครบ ๑๐ หน้า • ${modeLabel}</div>
          </div>
          <button type="button" class="btn btn-ghost-light btn-sm" id="previewBtnClose">✕ ปิด</button>
        </div>

        <div class="osm-toolbar" style="justify-content:space-between;">
          <span style="font-size:0.84rem; color:#334155;">ตรวจสอบความถูกต้องของข้อมูล รูปถ่าย และแผนที่ ก่อนดาวน์โหลดหรือแชร์เข้า LINE</span>
          <a href="${blobUrl}" target="_blank" rel="noopener" class="btn btn-sm" style="text-decoration:none;">🔎 เปิดดูเต็มจอ</a>
        </div>

        <div class="pdf-preview-wrap">
          <object data="${blobUrl}#toolbar=1&navpanes=0" type="application/pdf" class="pdf-preview-frame" aria-label="ตัวอย่างไฟล์ PDF รปภ.๑">
            <iframe src="${blobUrl}#toolbar=1&navpanes=0" class="pdf-preview-frame" title="ตัวอย่างไฟล์ PDF รปภ.๑"></iframe>
          </object>
        </div>

        <div class="osm-modal-foot">
          <button type="button" class="btn" id="previewBtnBack">← กลับไปแก้ไข</button>
          <div style="display:flex; gap:8px; flex-wrap:wrap;">
            <button type="button" class="btn btn-gold" id="previewBtnDownload">💾 ดาวน์โหลดไฟล์ PDF</button>
            <button type="button" class="btn btn-line" id="previewBtnConfirmShare">📤 แชร์เข้า LINE</button>
          </div>
        </div>
      </div>
    `;

    document.body.appendChild(backdrop);

    const closeModal = () => {
      document.body.style.overflow = prevBodyOverflow;
      document.documentElement.style.overflow = prevHtmlOverflow;
      backdrop.remove();
      setTimeout(() => URL.revokeObjectURL(blobUrl), 1500);
    };

    backdrop.querySelector('#previewBtnClose').addEventListener('click', closeModal);
    backdrop.querySelector('#previewBtnBack').addEventListener('click', closeModal);

    backdrop.querySelector('#previewBtnDownload').addEventListener('click', () => {
      triggerDownload(blob, filename);
      showToast(`ดาวน์โหลด ${filename} เรียบร้อยแล้ว`);
    });

    backdrop.querySelector('#previewBtnConfirmShare').addEventListener('click', async () => {
      try {
        if (navigator.share && navigator.canShare && navigator.canShare({ files: [pdfFile] })) {
          await navigator.share({
            files: [pdfFile],
            title: filename,
            text: `แบบฟอร์มประวัติบุคคล รปภ.๑ (${filename})`,
          });
          showToast('เปิดหน้าต่างแชร์ไฟล์เรียบร้อยแล้ว');
          closeModal();
        } else {
          triggerDownload(blob, filename);
          showToast(`เบราว์เซอร์นี้ไม่รองรับการแชร์ไฟล์ตรง — ดาวน์โหลด ${filename} แล้ว สามารถส่งเข้า LINE PC ได้เลย`, 5500);
        }
      } catch (err) {
        if (err && err.name === 'AbortError') {
          showToast('ยกเลิกการแชร์');
        } else {
          console.error(err);
          showToast(`ไม่สามารถแชร์ไฟล์ได้: ${err.message}`, 6000);
        }
      }
    });
  }

  async function openGeneratedPdfPreview(flatten = false) {
    if (state.exporting) return;
    state.exporting = true;
    showToast('กำลังสร้างตัวอย่างไฟล์ PDF รปภ.๑ ครบ ๑๐ หน้า (ประมวลผลในเครื่อง)...', 5000);
    try {
      const pdfBytes = await window.Rpp1PdfEngine.generateRpp1Pdf(state.data, {
        photoDataUrl: state.photoDataUrl,
        sketchMapDataUrl: state.sketchMapDataUrl,
        flatten,
      });
      const filename = buildFileName('pdf', flatten ? '_สำหรับพิมพ์' : '');
      openPdfSharePreviewModal(pdfBytes, filename, flatten);
    } catch (err) {
      console.error(err);
      showToast(`ไม่สามารถสร้างตัวอย่าง PDF ได้: ${err.message}`, 6000);
    } finally {
      state.exporting = false;
    }
  }

  async function sharePdf(flatten = false) {
    return openGeneratedPdfPreview(flatten);
  }

  function exportJsonBackup() {
    const payload = {
      format: 'rpp1_offline_pwa_v1',
      exported_at: new Date().toISOString(),
      data: state.data,
      photoDataUrl: state.photoDataUrl,
      sketchMapDataUrl: state.sketchMapDataUrl,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json;charset=utf-8' });
    const filename = buildFileName('json');
    triggerDownload(blob, filename);
    showToast(`บันทึกร่าง ${filename} ลงเครื่องแล้ว`);
  }

  async function handleImportFile(file) {
    if (!file) return;
    const name = file.name.toLowerCase();
    try {
      if (name.endsWith('.json')) {
        const text = await file.text();
        const parsed = JSON.parse(text);
        const rawData = parsed.data ? parsed.data : parsed;
        state.data = window.Rpp1Schema.normalizeRpp1Data(rawData);
        if (parsed.photoDataUrl) state.photoDataUrl = parsed.photoDataUrl;
        if (parsed.sketchMapDataUrl) state.sketchMapDataUrl = parsed.sketchMapDataUrl;
        scheduleSave(true);
        renderCurrentStep();
        showToast('นำเข้าข้อมูลจากไฟล์ JSON เรียบร้อยแล้ว');
      } else if (name.endsWith('.pdf')) {
        showToast('กำลังอ่านข้อมูลจากไฟล์ PDF รปภ.๑...', 4000);
        const buf = new Uint8Array(await file.arrayBuffer());
        const res = await window.Rpp1PdfEngine.parseRpp1PdfBytes(buf);
        if (res.parsedFieldsCount === 0) {
          showToast('ไม่พบข้อมูล AcroForm ในไฟล์ PDF นี้ (อาจเป็นไฟล์สแกนหรือไฟล์ที่ถูกล็อก Flatten)', 5500);
          return;
        }
        state.data = res.data;
        scheduleSave(true);
        renderCurrentStep();
        showToast(`นำเข้าข้อมูลจาก PDF สำเร็จ (${res.parsedFieldsCount} ช่อง)`);
      } else {
        showToast('รองรับเฉพาะไฟล์ .pdf หรือ .json เท่านั้น');
      }
    } catch (err) {
      console.error(err);
      showToast(`ไม่สามารถนำเข้าไฟล์ได้: ${err.message}`, 5000);
    }
  }

  // ==================== GLOBAL DELEGATED EVENTS ====================
  function bindGlobalEvents() {
    // Stepper click
    document.getElementById('stepper').addEventListener('click', (e) => {
      const btn = e.target.closest('button[data-goto-step]');
      if (!btn) return;
      state.step = Number(btn.dataset.gotoStep) || 1;
      renderCurrentStep();
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });

    // Bottom navigation
    document.getElementById('btnPrevStep').addEventListener('click', () => {
      if (state.step > 1) {
        state.step -= 1;
        renderCurrentStep();
        window.scrollTo({ top: 0, behavior: 'smooth' });
      }
    });
    document.getElementById('btnNextStep').addEventListener('click', () => {
      if (state.step < STEPS.length) {
        state.step += 1;
        renderCurrentStep();
        window.scrollTo({ top: 0, behavior: 'smooth' });
      } else {
        exportPdf(false);
      }
    });

    // Delegated form inputs (accept both Thai & Arabic digits, store as Arabic)
    const contentEl = document.getElementById('stepContent');
    const handleFieldChange = (e) => {
      const t = e.target;
      if (t.dataset.path) {
        setVal(state.data, t.dataset.path, window.Rpp1Schema.toArabicDigits(t.value));
        scheduleSave();
      } else if (t.dataset.arr !== undefined && t.dataset.idx !== undefined && t.dataset.col) {
        const arr = state.data[t.dataset.arr];
        const idx = Number(t.dataset.idx);
        if (Array.isArray(arr) && arr[idx]) {
          arr[idx][t.dataset.col] = window.Rpp1Schema.toArabicDigits(t.value);
          scheduleSave();
        }
      }
    };
    contentEl.addEventListener('input', handleFieldChange);
    contentEl.addEventListener('change', handleFieldChange);

    // Add / Delete dynamic rows
    contentEl.addEventListener('click', (e) => {
      const addBtn = e.target.closest('button[data-add-row]');
      if (addBtn) {
        const key = addBtn.dataset.addRow;
        const max = Number(addBtn.dataset.max) || 10;
        if (!Array.isArray(state.data[key])) state.data[key] = [];
        if (state.data[key].length < max) {
          state.data[key].push({});
          scheduleSave(true);
          renderCurrentStep();
        }
        return;
      }
      const delBtn = e.target.closest('button[data-del-row]');
      if (delBtn) {
        const key = delBtn.dataset.delRow;
        const idx = Number(delBtn.dataset.idx);
        if (Array.isArray(state.data[key])) {
          state.data[key].splice(idx, 1);
          scheduleSave(true);
          renderCurrentStep();
        }
      }
    });

    // Topbar buttons
    document.getElementById('btnExportPdfTop').addEventListener('click', () => exportPdf(false));
    document.getElementById('btnBackupJson').addEventListener('click', exportJsonBackup);

    const importInput = document.getElementById('hiddenImportInput');
    document.getElementById('btnImportFile').addEventListener('click', () => {
      importInput.value = '';
      importInput.click();
    });
    importInput.addEventListener('change', (e) => {
      const file = e.target.files && e.target.files[0];
      if (file) handleImportFile(file);
    });

    document.getElementById('btnClearAll').addEventListener('click', async () => {
      if (!confirm('ยืนยันลบข้อมูลร่าง รูปถ่าย และแผนที่ทั้งหมดออกจากเครื่องนี้?\n(ควรส่งออก PDF หรือสำรอง .JSON ไว้ก่อน)')) {
        return;
      }
      await window.Rpp1Storage.clearDraft();
      state.data = window.Rpp1Schema.createEmptyRpp1Data();
      state.photoDataUrl = '';
      state.sketchMapDataUrl = '';
      state.updatedAt = '';
      state.step = 1;
      renderCurrentStep();
      document.getElementById('saveStatusText').textContent = 'ล้างข้อมูลในเครื่องเรียบร้อยแล้ว';
      showToast('ล้างข้อมูลทั้งหมดออกจากเครื่องแล้ว');
    });

    // PWA Install Prompt
    const installBtn = document.getElementById('btnInstallPwa');
    window.addEventListener('beforeinstallprompt', (e) => {
      e.preventDefault();
      deferredInstallPrompt = e;
      installBtn.classList.remove('hidden');
    });
    installBtn.addEventListener('click', async () => {
      if (!deferredInstallPrompt) return;
      deferredInstallPrompt.prompt();
      const choice = await deferredInstallPrompt.userChoice;
      if (choice && choice.outcome === 'accepted') {
        installBtn.classList.add('hidden');
      }
      deferredInstallPrompt = null;
    });

    // Online / Offline indicator
    const updateNetBadge = () => {
      const badge = document.getElementById('offlineBadge');
      if (!badge) return;
      badge.textContent = navigator.onLine
        ? '🔒 Offline-Ready • เก็บข้อมูลในเครื่องเท่านั้น'
        : '✈️ โหมด Offline 100% • ใช้งานได้ปกติ';
    };
    window.addEventListener('online', updateNetBadge);
    window.addEventListener('offline', updateNetBadge);
    updateNetBadge();
  }

  // ==================== INIT ====================
  async function init() {
    bindGlobalEvents();

    // Load saved local draft from IndexedDB
    const saved = await window.Rpp1Storage.loadDraft();
    if (saved && saved.data) {
      state.data = window.Rpp1Schema.normalizeRpp1Data(saved.data);
      state.photoDataUrl = saved.photoDataUrl || '';
      state.sketchMapDataUrl = saved.sketchMapDataUrl || '';
      state.updatedAt = saved.updatedAt || '';
      const statusEl = document.getElementById('saveStatusText');
      if (statusEl) statusEl.textContent = formatThaiTime(state.updatedAt);
    }

    renderCurrentStep();

    // Register Service Worker for full offline capability
    if ('serviceWorker' in navigator) {
      try {
        await navigator.serviceWorker.register('./sw.js');
      } catch (err) {
        console.warn('Service Worker registration skipped:', err);
      }
    }

    // Warm up PDF template & font cache in memory silently
    window.Rpp1PdfEngine.ensureAssets().catch(() => {});
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();

// Canonical Single-Source-of-Truth Schema for แบบฟอร์ม รปภ.๑ (ประวัติบุคคล)
// 100% compatible with SpiderINT database importer (rpp1Schema.js / rpp1Pdf.js)

(function (global) {
  function str(v) {
    return v == null ? '' : String(v).trim();
  }

  function emptyAddress() {
    return {
      house_no: '',
      village: '',
      moo: '',
      soi: '',
      road: '',
      subdistrict: '',
      district: '',
      province: '',
      postal_code: '',
      phone: '',
    };
  }

  function emptyParent() {
    return {
      full_name: '',
      birth_date: '',
      birth_place: '',
      national_id: '',
      race_religion: '',
      nationality_prev_curr: '',
      address_phone: '',
      occupation_position: '',
      workplace_phone: '',
    };
  }

  function emptySpouse() {
    return {
      full_name: '',
      birth_date: '',
      birth_place: '',
      race_religion: '',
      nationality_prev_curr: '',
      occupation_position: '',
      workplace_phone: '',
      marriage_date: '',
      marriage_place: '',
      address_phone: '',
      divorce_date: '',
      divorce_place: '',
      separation_reason: '',
      last_address_before_event: '',
    };
  }

  function createEmptyRpp1Data() {
    return {
      personal: {
        photo_date: '',
        prefix_rank: '',
        first_name: '',
        middle_name: '',
        last_name: '',
        gender: '',
        age: '',
        prev_first_name: '',
        name_change_doc: '',
        prev_last_name: '',
        surname_change_doc: '',
        nickname: '',
        national_id: '',
        birth_date: '',
        birth_place: '',
        race: 'ไทย',
        nationality: 'ไทย',
        religion: 'พุทธ',
        prev_religion: '',
        prev_nationality: '',
        naturalization_doc: '',
        height_cm: '',
        weight_kg: '',
        scar_mark: '',
        blood_type: '',
      },
      reg_address: emptyAddress(),
      curr_same_as_reg: false,
      curr_address: emptyAddress(),
      contact: {
        home_phone: '',
        mobile_phone: '',
        office_phone: '',
        email: '',
        line_id: '',
        facebook: '',
        instagram: '',
        other_contact: '',
      },
      alien: {
        alien_id_no: '',
        alien_id_date: '',
        alien_id_place: '',
        alien_id_district: '',
        alien_id_province: '',
        residence_no: '',
        residence_date: '',
        residence_place: '',
        residence_district: '',
        residence_province: '',
        thai_resident_id: '',
        birth_country: '',
        entry_date: '',
        work_permit_no: '',
        work_permit_issuer: '',
        work_permit_issue_date: '',
        work_permit_expire_date: '',
      },
      addresses_15y: [],
      education: [],
      activities: [],
      languages: [],
      work_history: [],
      hobbies_special_jobs: '',
      military: {
        service_status: 'ทหารประจำการ',
        reserve_status: '',
        military_id_code: '',
        rank_override: '',
        branch_unit: '',
        unit_location: '',
        enlist_date: '',
        discharge_date: 'ปัจจุบัน',
        service_years: '',
        discharge_reason: '',
        last_commander: '',
        special_duty_place: '',
        special_duty_when: '',
        special_duty_duration: '',
        exemption_by: '',
      },
      writing_social: '',
      organizations: [],
      foreign_travel: [],
      id_documents: [],
      legal_cases: [],
      disciplinary_history: '',
      father: emptyParent(),
      mother: emptyParent(),
      marital_status: 'โสด',
      prev_spouse: emptySpouse(),
      curr_spouse: emptySpouse(),
      children: [],
      siblings: [],
      gov_relatives: [],
      foreign_contacts: [],
      cohabitants: [],
      close_friends: [],
      sponsors: [],
      additional_statement: '',
      agency_name: '',
      supervisor_name_pos: '',
      supervisor_rank: '',
      supervisor_position: '',
      record_date: '',
      map_info: {
        house_owner_name: '',
        house_owner_phone: '',
        emergency_name: '',
        emergency_relation: '',
        emergency_house_no: '',
        emergency_village: '',
        emergency_moo: '',
        emergency_soi: '',
        emergency_road: '',
        emergency_subdistrict: '',
        emergency_district: '',
        emergency_province: '',
        emergency_phone: '',
      },
    };
  }

  const THAI_DIGITS = '๐๑๒๓๔๕๖๗๘๙';

  function toArabicDigits(v) {
    if (v == null) return '';
    return String(v).replace(/[๐-๙]/g, (ch) => String(THAI_DIGITS.indexOf(ch)));
  }

  function toThaiDigits(v) {
    if (v == null) return '';
    const text = toArabicDigits(String(v));
    // If the entire string contains English/Latin letters and no Thai letters, keep Arabic digits
    if (/[A-Za-z]/.test(text) && !/[\u0E00-\u0E7F]/.test(text)) {
      return text;
    }
    // Otherwise convert token-by-token: keep Arabic digits in any token containing A-Za-z (e.g. OF2000171, UH-60M)
    return text.replace(/\S+/g, (token) => {
      if (/[A-Za-z]/.test(token)) return token;
      return token.replace(/[0-9]/g, (ch) => THAI_DIGITS[Number(ch)]);
    });
  }

  function normalizeArrayItems(arr) {
    if (!Array.isArray(arr)) return [];
    return arr.map((item) => {
      if (!item || typeof item !== 'object') return item;
      const clean = {};
      for (const key of Object.keys(item)) {
        clean[key] = typeof item[key] === 'string' ? toArabicDigits(item[key]) : item[key];
      }
      return clean;
    });
  }

  function normalizeEducationItems(arr) {
    return normalizeArrayItems(arr).map((item) => {
      if (!item || typeof item !== 'object') return item;
      const out = { ...item };
      if (!out.school_name && out.detail) {
        out.school_name = out.detail;
      }
      return out;
    });
  }

  function mergeObject(base, src) {
    const out = { ...base };
    if (!src || typeof src !== 'object') return out;
    for (const k of Object.keys(base)) {
      if (src[k] !== undefined && src[k] !== null) {
        if (typeof base[k] === 'boolean') {
          out[k] = Boolean(src[k]);
        } else if (typeof base[k] === 'string') {
          out[k] = toArabicDigits(String(src[k]));
        } else if (Array.isArray(base[k])) {
          out[k] = k === 'education' ? normalizeEducationItems(src[k]) : normalizeArrayItems(src[k]);
        } else if (typeof base[k] === 'object') {
          out[k] = mergeObject(base[k], src[k]);
        }
      }
    }
    return out;
  }

  function normalizeRpp1Data(raw) {
    return mergeObject(createEmptyRpp1Data(), raw);
  }

  function calculateCompletion(raw) {
    const d = normalizeRpp1Data(raw);
    const curr = d.curr_same_as_reg ? d.reg_address : d.curr_address;
    const checks = [
      d.personal.prefix_rank,
      d.personal.first_name,
      d.personal.last_name,
      d.personal.gender,
      d.personal.national_id,
      d.personal.birth_date,
      d.personal.birth_place,
      d.personal.blood_type,
      d.personal.height_cm,
      d.personal.weight_kg,
      d.reg_address.house_no,
      d.reg_address.subdistrict,
      d.reg_address.district,
      d.reg_address.province,
      curr.house_no,
      curr.province,
      d.contact.mobile_phone,
      d.education.length > 0 ? 'ok' : '',
      d.military.military_id_code,
      d.military.branch_unit,
      d.father.full_name,
      d.mother.full_name,
      d.marital_status,
      d.map_info.emergency_name,
      d.map_info.emergency_phone,
    ];
    const filled = checks.filter((v) => str(v).length > 0).length;
    return Math.round((filled / checks.length) * 100);
  }

  global.Rpp1Schema = {
    createEmptyRpp1Data,
    normalizeRpp1Data,
    calculateCompletion,
    emptyAddress,
    emptyParent,
    emptySpouse,
    toArabicDigits,
    toThaiDigits,
  };
})(window);

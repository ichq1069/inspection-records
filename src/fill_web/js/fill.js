/* 队员填报 · 填写页：11 种字段渲染、图片压缩、草稿自动保存、校验、提交 / 编辑待同步 */
(function () {
  'use strict';
  var MF = window.MF = window.MF || {};
  var util = MF.util;
  var store = MF.store;
  var ui = MF.ui;
  var h = util.el;

  var TYPES = ['text', 'textarea', 'number', 'date', 'select', 'radio', 'checkbox', 'multiselect', 'unit', 'image', 'file'];
  var IMAGE_EXTS = ['jpg', 'jpeg', 'png', 'gif', 'bmp', 'webp', 'heic', 'heif'];
  var FILE_EXTS = ['pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'txt', 'zip', 'rar', '7z', 'jpg', 'jpeg', 'png', 'webp'];
  var MIME_MAP = {
    pdf: 'application/pdf',
    doc: 'application/msword',
    docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    xls: 'application/vnd.ms-excel',
    xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    ppt: 'application/vnd.ms-powerpoint',
    pptx: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    txt: 'text/plain',
    zip: 'application/zip',
    rar: 'application/vnd.rar',
    '7z': 'application/x-7z-compressed',
    jpg: 'image/jpeg',
    jpeg: 'image/jpeg',
    png: 'image/png',
    webp: 'image/webp'
  };
  var IMAGE_MAX_SIDE = 1600;
  var IMAGE_QUALITY = 0.8;
  var MB = 1024 * 1024;
  var DRAFT_DEBOUNCE = 400;

  /* 当前填写会话（同一时刻只有一个） */
  var F = null;

  /* ---------------- 字段属性工具 ---------------- */

  function errMsg(e) { return util.errMsg(e); }

  function ftype(field) {
    var t = String(field && field.type != null ? field.type : '').toLowerCase();
    return TYPES.indexOf(t) >= 0 ? t : 'text';
  }

  function isReq(field) {
    var v = field && field.required;
    return v === true || v === 1 || v === '1' || v === 'true';
  }

  function maxCountOf(field) {
    var def = ftype(field) === 'image' ? 6 : 3;
    var n = Number(field && field.max_count);
    if (!isFinite(n) || n <= 0) n = def;
    n = Math.floor(n);
    if (n < 1) n = 1;
    if (n > 20) n = 20;
    return n;
  }

  function minCountOf(field) {
    var raw = field && field.min_count;
    var has = raw !== undefined && raw !== null && raw !== '' && isFinite(Number(raw));
    var n = has ? Math.floor(Number(raw)) : (isReq(field) ? 1 : 0);
    if (n < 0) n = 0;
    var mx = maxCountOf(field);
    if (n > mx) n = mx;
    return n;
  }

  function maxMbOf(field) {
    var def = ftype(field) === 'image' ? 8 : 20;
    var n = Number(field && field.max_mb);
    if (!isFinite(n) || n <= 0) n = def;
    return n;
  }

  function isNumericStr(s) {
    return /^[+-]?(\d+(\.\d*)?|\.\d+)$/.test(s) && isFinite(Number(s));
  }

  function isValidDateStr(s) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s);
    if (!m) return false;
    var y = Number(m[1]), mo = Number(m[2]), d = Number(m[3]);
    var dt = new Date(y, mo - 1, d);
    return dt.getFullYear() === y && dt.getMonth() === mo - 1 && dt.getDate() === d;
  }

  function fileExt(name) {
    var m = /\.([A-Za-z0-9]+)$/.exec(String(name || ''));
    return m ? m[1].toLowerCase() : '';
  }

  function guessMime(ext) {
    return MIME_MAP[ext] || 'application/octet-stream';
  }

  function isImageFile(file) {
    if (file && typeof file.type === 'string' && file.type.indexOf('image/') === 0) return true;
    return IMAGE_EXTS.indexOf(fileExt(file && file.name)) >= 0;
  }

  /* 字段选项：source=="units" 时取本地单位库名称；否则取 options；当前值始终保留在选项里 */
  function optionsOf(session, field) {
    var out = [];
    var seen = {};
    function add(v) {
      var s = String(v == null ? '' : v);
      if (s === '' || seen[s]) return;
      seen[s] = true;
      out.push(s);
    }
    if (field && field.source === 'units') {
      var units = session.units || [];
      for (var i = 0; i < units.length; i++) {
        if (units[i] && units[i].name) add(units[i].name);
      }
    } else if (field && Array.isArray(field.options)) {
      for (var j = 0; j < field.options.length; j++) add(field.options[j]);
    }
    var cur = session.data ? session.data[field.id] : null;
    if (Array.isArray(cur)) {
      for (var k = 0; k < cur.length; k++) add(cur[k]);
    } else if (typeof cur === 'string' && cur !== '') {
      add(cur);
    }
    return out;
  }

  /* ---------------- 默认值与数据整形 ---------------- */

  function initialValue(field, memberName, today) {
    var t = ftype(field);
    var d = field.default;
    if (t === 'text' || t === 'textarea') {
      if (t === 'text' && field.default_from === 'member') return memberName || '';
      return d === null || d === undefined ? '' : String(d);
    }
    if (t === 'number') return d === null || d === undefined ? '' : String(d);
    if (t === 'date') {
      var ds = (typeof d === 'string') ? util.trim(d) : d;
      if (ds === 'today' || ds === '@today' || field.default_from === 'today' || d === true) return today;
      if (typeof ds === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(ds)) return ds;
      return '';
    }
    if (t === 'select' || t === 'radio') return d === null || d === undefined ? '' : String(d);
    if (t === 'checkbox' || t === 'multiselect') {
      if (Array.isArray(d)) return d.map(function (x) { return String(x); });
      if (typeof d === 'string' && d !== '') return [d];
      return [];
    }
    if (t === 'unit') {
      var u = { name: '', address: '', contact: '', phone: '' };
      if (d && typeof d === 'object') {
        var ks = ['name', 'address', 'contact', 'phone'];
        for (var i = 0; i < ks.length; i++) {
          if (d[ks[i]] !== null && d[ks[i]] !== undefined) u[ks[i]] = String(d[ks[i]]);
        }
      }
      return u;
    }
    if (t === 'image' || t === 'file') return [];
    return d === null || d === undefined ? '' : String(d);
  }

  function initialData(form, memberName, today) {
    var data = {};
    var fields = (form && Array.isArray(form.fields)) ? form.fields : [];
    for (var i = 0; i < fields.length; i++) {
      if (!fields[i] || !fields[i].id) continue;
      data[fields[i].id] = initialValue(fields[i], memberName, today);
    }
    return data;
  }

  /* 自动计数：把带 auto_count_from 的数字字段按对应文本字段的条数实时重算（只读） */
  function recalcAutoCounts(session) {
    var fields = (session && session.form && session.form.fields) || [];
    for (var i = 0; i < fields.length; i++) {
      var f = fields[i];
      if (!f || ftype(f) !== 'number' || !f.auto_count_from) continue;
      var srcId = String(f.auto_count_from);
      if (!(srcId in session.data)) continue;
      var cnt = util.countHazardItems(session.data[srcId]);
      session.data[f.id] = String(cnt);
      var dom = session.doms && session.doms[f.id];
      if (dom && dom.focusEl && 'value' in dom.focusEl) {
        try { dom.focusEl.value = String(cnt); } catch (e0) { /* 忽略 */ }
      }
    }
  }

  function normalizeLoadedValue(field, v) {
    var t = ftype(field);
    if (t === 'number') {
      if (v === null || v === undefined || v === '') return '';
      if (typeof v === 'number') return isFinite(v) ? String(v) : '';
      return String(v);
    }
    if (t === 'checkbox' || t === 'multiselect') {
      if (Array.isArray(v)) return v.map(function (x) { return String(x); });
      if (typeof v === 'string' && v !== '') return [v];
      return [];
    }
    if (t === 'unit') {
      var u = { name: '', address: '', contact: '', phone: '' };
      if (v && typeof v === 'object') {
        var ks = ['name', 'address', 'contact', 'phone'];
        for (var i = 0; i < ks.length; i++) {
          if (v[ks[i]] !== null && v[ks[i]] !== undefined) u[ks[i]] = String(v[ks[i]]);
        }
      }
      return u;
    }
    if (t === 'image' || t === 'file') {
      var out = [];
      if (Array.isArray(v)) {
        for (var j = 0; j < v.length; j++) {
          var m = v[j];
          if (m && typeof m === 'object' && typeof m.uid === 'string' && m.uid) out.push(store.normMeta(m));
        }
      }
      return out;
    }
    if (v === null || v === undefined) return '';
    if (typeof v === 'object') return '';
    return String(v);
  }

  /* 旧数据覆盖到默认值上；快照里没有的旧键原样保留，避免编辑旧记录时丢字段 */
  function mergeLoadedData(form, base, loaded) {
    var byId = {};
    var fields = (form && Array.isArray(form.fields)) ? form.fields : [];
    for (var i = 0; i < fields.length; i++) {
      if (fields[i] && fields[i].id) byId[fields[i].id] = fields[i];
    }
    var data = base;
    var extra = {};
    var keys = Object.keys(loaded && typeof loaded === 'object' ? loaded : {});
    for (var k = 0; k < keys.length; k++) {
      var key = keys[k];
      if (!byId[key]) {
        extra[key] = util.clone(loaded[key]);
        continue;
      }
      data[key] = normalizeLoadedValue(byId[key], loaded[key]);
    }
    return { data: data, extra: extra };
  }

  function normalizeUnitQuota(uq) {
    if (!uq || typeof uq !== 'object') {
      return { enabled: false, per_unit: 1, field_id: '', units: [], used: {} };
    }
    var units = [];
    if (Array.isArray(uq.units)) {
      for (var i = 0; i < uq.units.length; i++) {
        var nm = util.trim(uq.units[i] == null ? '' : String(uq.units[i]));
        if (nm && units.indexOf(nm) < 0) units.push(nm);
      }
    }
    var used = {};
    if (uq.used && typeof uq.used === 'object' && !Array.isArray(uq.used)) {
      Object.keys(uq.used).forEach(function (k) {
        var n = Math.floor(Number(uq.used[k]) || 0);
        if (k && n > 0) used[k] = n;
      });
    }
    var per = Math.floor(Number(uq.per_unit) || 1);
    if (!isFinite(per) || per < 1) per = 1;
    if (per > 9999) per = 9999;
    return { enabled: !!uq.enabled, per_unit: per, field_id: String(uq.field_id == null ? '' : uq.field_id), units: units, used: used };
  }

  function quotaUnitInfo(form, field, session) {
    var uq = form && form.unit_quota;
    if (!uq || !uq.enabled) return null;
    var fldId = String(uq.field_id || '');
    if (fldId) {
      if (fldId !== String(field.id)) return null;
    } else {
      var unitFields = (form.fields || []).filter(function (x) { return x && x.type === 'unit'; });
      if (!unitFields.length || unitFields[0].id !== field.id) return null;
    }
    var units = Array.isArray(uq.units) ? uq.units.slice() : [];
    var hasTags = Array.isArray(uq.tags) && uq.tags.length > 0;
    if (!units.length && !hasTags && session && Array.isArray(session.units)) {
      units = session.units.map(function (u) { return util.trim(u && u.name != null ? String(u.name) : ''); }).filter(function (x) { return !!x; });
    }
    var used = {};
    var rawUsed = (uq.used && typeof uq.used === 'object') ? uq.used : {};
    Object.keys(rawUsed).forEach(function (k) { used[k] = Number(rawUsed[k]) || 0; });
    /* 编辑已同步记录 / 修改已同步记录时，服务端统计配额会排除该记录自身，前端同步排除 */
    if (session && session.excludeUnit) {
      var exName = util.trim(String(session.excludeUnit));
      if (exName && used[exName] > 0) used[exName] = used[exName] - 1;
    }
    return { per_unit: Math.max(1, Math.floor(Number(uq.per_unit) || 1)), units: units, used: used };
  }

  /* 所选单位是否已占满单位配额（占满时仍允许填写，提交时确认是否强制推送到主程序） */
  function unitNeedsForce(session, field, unitName) {
    var qinfo = quotaUnitInfo(session.form, field, session);
    if (!qinfo) return false;
    var un = util.trim(String(unitName == null ? '' : unitName));
    if (!un || qinfo.units.indexOf(un) < 0) return false;
    return (Math.floor(Number(qinfo.used[un]) || 0)) >= qinfo.per_unit;
  }

  function computeForceQuota(session) {
    var fields = session.form.fields || [];
    for (var i = 0; i < fields.length; i++) {
      var field = fields[i];
      if (!field || ftype(field) !== 'unit') continue;
      if (!quotaUnitInfo(session.form, field, session)) continue;
      var u = session.data[field.id];
      var un = util.trim((u && typeof u === 'object') ? (u.name == null ? '' : String(u.name)) : '');
      if (!un) continue;
      if (unitNeedsForce(session, field, un)) return { fid: field.id, unit: un };
    }
    return null;
  }

  function plainForm(f) {
    return {
      id: String(f.id),
      name: f.name == null ? '' : String(f.name),
      description: f.description == null ? '' : String(f.description),
      version: Number(f.version) || 1,
      hash: f.hash == null ? '' : String(f.hash),
      published_at: f.published_at == null ? '' : String(f.published_at),
      auto_sync: f.auto_sync === false ? false : true,
      quota_limit: Math.max(0, Math.floor(Number(f.quota_limit) || 0)),
      quota_used: Math.max(0, Math.floor(Number(f.quota_used) || 0)),
      unit_quota: normalizeUnitQuota(f.unit_quota),
      fields: Array.isArray(f.fields) ? f.fields : []
    };
  }

  async function loadUnits() {
    try {
      var list = await store.getAll('units');
      list = (list || []).filter(function (u) { return u && u.name; });
      list.sort(function (a, b) { return String(a.name).localeCompare(String(b.name)); });
      return list;
    } catch (e) {
      return [];
    }
  }

  function currentMemberName() {
    var ident = store.pairedIdentity() || store.currentIdentity();
    return (ident && ident.member && ident.member.name) ? String(ident.member.name) : '';
  }

  function makeSession(o) {
    return {
      mode: o.mode,
      form: o.form,
      data: o.data,
      units: o.units || [],
      backTarget: o.backTarget || '#/home',
      draftId: o.draftId || null,
      draftCreatedAt: o.draftCreatedAt || null,
      draftExists: !!o.draftId,
      recordUid: o.recordUid || null,
      preserveExtra: {},
      originalData: null,
      originalVersion: 0,
      originalSnapshot: null,
      latestSnapshot: null,
      versionChanged: false,
      versionDiff: null,
      snapshotFallback: false,
      reviseOfAccepted: false,
      excludeUnit: '',
      forceQuota: false,
      forceQuotaUnit: '',
      forceQuotaField: '',
      forceQuotaAck: false,
      baseStamp: '',
      dropExtra: false,
      syncedRecord: null,
      errors: {},
      doms: {},
      objectUrls: {},
      removedUids: {},
      sessionNewUids: {},
      persistedRefs: {},
      dirty: false,
      changeSeq: 0,
      timer: null,
      timerPending: false,
      saveChain: Promise.resolve(),
      submitting: false,
      finished: false,
      el: null,
      submitBtn: null,
      draftBtn: null
    };
  }

  async function buildNewSession(formId) {
    var form = await store.get('forms', formId);
    if (!form) return { error: '表单不存在，可能尚未同步到本机，请返回首页刷新。' };
    if (form.withdrawn) return { error: '该表单已撤回，不能新建填报；已有的草稿仍可继续填写并提交。' };
    var snap = plainForm(form);
    var units = await loadUnits();
    var data = initialData(snap, currentMemberName(), util.todayStr());
    return makeSession({ mode: 'new', form: snap, data: data, units: units, backTarget: '#/home' });
  }

  async function buildDraftSession(draftId) {
    var d = await store.get('drafts', draftId);
    if (!d) return { error: '草稿不存在，可能已提交或已删除。' };
    var snap = await store.getSnapshot(d.form_id, d.form_version);
    if (!snap) return { error: '找不到该草稿对应的表单定义，无法继续填写。' };
    var form = plainForm(snap);
    var units = await loadUnits();
    var base = initialData(form, currentMemberName(), util.todayStr());
    var merged = mergeLoadedData(form, base, d.data);
    var session = makeSession({
      mode: 'draft', form: form, data: merged.data, units: units, backTarget: '#/home',
      draftId: d.draft_id, draftCreatedAt: d.created_at || util.isoWithOffset(new Date())
    });
    session.preserveExtra = merged.extra;
    session.persistedRefs = store.collectUidsFromData(merged.data);
    return session;
  }

  async function buildRecordSession(uid) {
    var rec = await store.get('outbox', uid);
    if (!rec) return { error: '待同步记录不存在，可能已被删除或已同步。' };
    var snap = await store.getSnapshot(rec.form_id, rec.form_version);
    if (!snap) return { error: '找不到该记录对应的表单定义，无法编辑。' };
    var form = plainForm(snap);
    var units = await loadUnits();
    var base = initialData(form, currentMemberName(), util.todayStr());
    var merged = mergeLoadedData(form, base, rec.data);
    var session = makeSession({
      mode: 'record', form: form, data: merged.data, units: units, backTarget: '#/records?tab=outbox',
      recordUid: rec.record_uid
    });
    if (rec.revise) {
      session.reviseOfAccepted = true;
      session.excludeUnit = rec.original_unit || '';
      session.originalData = rec.original_data ? util.clone(rec.original_data) : null;
      session.originalVersion = Number(rec.original_version) || Number(rec.form_version) || 1;
      session.baseStamp = rec.base_stamp || '';
    }
    session.preserveExtra = merged.extra;
    session.persistedRefs = store.collectUidsFromData(merged.data);
    return session;
  }

  /* ---------------- 已同步记录编辑：版本对比 / 内容变更对比 ---------------- */

  function typeName(t) {
    var map = { text: '单行文本', textarea: '多行文本', number: '数字', date: '日期', select: '下拉单选',
      radio: '单选', checkbox: '多选', multiselect: '下拉多选', unit: '单位信息', image: '图片', file: '附件' };
    return map[t] || String(t || '');
  }

  function unitNameForQuota(form, data) {
    if (!form || !data || typeof data !== 'object') return '';
    var uq = form.unit_quota;
    var fldId = (uq && uq.enabled && uq.field_id) ? String(uq.field_id) : '';
    var fields = form.fields || [];
    var target = null;
    var i;
    if (fldId) {
      for (i = 0; i < fields.length; i++) {
        if (fields[i] && String(fields[i].id) === fldId) { target = fields[i]; break; }
      }
    }
    if (!target) {
      for (i = 0; i < fields.length; i++) {
        if (fields[i] && fields[i].type === 'unit') { target = fields[i]; break; }
      }
    }
    if (!target) return '';
    var v = data[target.id];
    if (v && typeof v === 'object' && v.name != null) return util.trim(String(v.name));
    if (typeof v === 'string') return util.trim(v);
    return '';
  }

  function diffFormVersions(oldSnap, newSnap) {
    var oldFields = (oldSnap && Array.isArray(oldSnap.fields)) ? oldSnap.fields : [];
    var newFields = (newSnap && Array.isArray(newSnap.fields)) ? newSnap.fields : [];
    var oldMap = {}, newMap = {};
    oldFields.forEach(function (f) { if (f && f.id) oldMap[f.id] = f; });
    newFields.forEach(function (f) { if (f && f.id) newMap[f.id] = f; });
    var added = [], removed = [], changed = [];
    newFields.forEach(function (nf) {
      if (!nf || !nf.id) return;
      var of = oldMap[nf.id];
      if (!of) { added.push(nf); return; }
      var msgs = [];
      if (String(of.label || '') !== String(nf.label || '')) msgs.push('名称：' + (of.label || '') + ' → ' + (nf.label || ''));
      if (String(of.type || '') !== String(nf.type || '')) msgs.push('类型：' + typeName(of.type) + ' → ' + typeName(nf.type));
      if (!!of.required !== !!nf.required) msgs.push(!!nf.required ? '改为必填' : '改为非必填');
      var oo = Array.isArray(of.options) ? of.options : [];
      var no = Array.isArray(nf.options) ? nf.options : [];
      if (JSON.stringify(oo) !== JSON.stringify(no)) msgs.push('选项有调整');
      if (msgs.length) changed.push({ id: nf.id, label: nf.label || nf.id, msgs: msgs });
    });
    oldFields.forEach(function (of) {
      if (of && of.id && !newMap[of.id]) removed.push(of);
    });
    return { added: added, removed: removed, changed: changed, changedCount: added.length + removed.length + changed.length };
  }

  async function buildSyncedSession(uid) {
    var rec = await store.get('synced', uid);
    if (!rec) return { error: '已同步记录不存在或已被清理。' };
    var origSnap = await store.getSnapshot(rec.form_id, rec.form_version);
    var curForm = null;
    try { curForm = await store.get('forms', rec.form_id); } catch (e0) { curForm = null; }
    var exactSnap = (origSnap && Number(origSnap.version) === Number(rec.form_version)) ? origSnap : null;
    var latestSnap = exactSnap || origSnap || curForm;
    var versionChanged = false;
    if (curForm && (Number(curForm.version) || 0) > (Number(rec.form_version) || 0)) {
      latestSnap = curForm;
      versionChanged = true;
    }
    if (!latestSnap) return { error: '找不到该记录对应的表单定义，无法编辑。' };
    var form = plainForm(latestSnap);
    if (curForm && curForm.id === form.id) {
      form.unit_quota = normalizeUnitQuota(curForm.unit_quota);
      form.auto_sync = curForm.auto_sync === false ? false : true;
      form.quota_limit = Math.max(0, Math.floor(Number(curForm.quota_limit) || 0));
      form.quota_used = Math.max(0, Math.floor(Number(curForm.quota_used) || 0));
    }
    var units = await loadUnits();
    var base = initialData(form, currentMemberName(), util.todayStr());
    var loaded = (rec.data && typeof rec.data === 'object') ? rec.data : {};
    var merged = mergeLoadedData(form, base, loaded);
    var session = makeSession({
      mode: 'synced', form: form, data: merged.data, units: units,
      backTarget: '#/detail?uid=' + encodeURIComponent(uid), recordUid: uid
    });
    var snapshotFallback = !!rec.snapshot_fallback || (!exactSnap && !!origSnap && Number(origSnap.version) !== Number(rec.form_version));
    session.syncedRecord = rec;
    session.originalData = util.clone(loaded);
    session.originalVersion = Number(rec.form_version) || (origSnap ? Number(origSnap.version) || 1 : 1);
    session.originalSnapshot = exactSnap;
    session.latestSnapshot = latestSnap;
    session.versionChanged = versionChanged;
    session.snapshotFallback = snapshotFallback;
    session.versionDiff = (versionChanged && exactSnap) ? diffFormVersions(exactSnap, latestSnap) : { added: [], removed: [], changed: [], changedCount: 0 };
    session.reviseOfAccepted = true;
    session.baseStamp = rec.server_stamp || '';
    session.dropExtra = versionChanged || snapshotFallback;
    session.excludeUnit = unitNameForQuota(form, loaded);
    session.preserveExtra = session.dropExtra ? {} : merged.extra;
    session.persistedRefs = store.collectUidsFromData(merged.data);
    return session;
  }

  /* ---------------- 草稿保存 ---------------- */

  function clearTimer(session) {
    if (session.timer) {
      clearTimeout(session.timer);
      session.timer = null;
    }
    session.timerPending = false;
  }

  function scheduleSave(session) {
    if (session.mode === 'record' || session.mode === 'synced' || session.finished) return;
    if (session.timer) clearTimeout(session.timer);
    session.timerPending = true;
    session.timer = setTimeout(function () {
      session.timer = null;
      session.timerPending = false;
      if (F !== session || session.finished) return;
      saveDraft(false).catch(function (e) {
        if (F === session) ui.toast('草稿自动保存失败：' + errMsg(e), 'err');
      });
    }, DRAFT_DEBOUNCE);
  }

  function saveDraft(explicit) {
    var session = F;
    if (!session || session.finished || session.mode === 'record') return Promise.resolve();
    session.saveChain = session.saveChain.then(function () {
      return doSaveDraft(session, explicit);
    }, function () {
      return doSaveDraft(session, explicit);
    });
    return session.saveChain;
  }

  async function doSaveDraft(session, explicit) {
    if (session.finished || session.mode === 'record' || session.mode === 'synced') return;
    if (!session.draftExists && !explicit && !session.dirty) return;
    var seqAtStart = session.changeSeq;
    var data = collectData(session);
    var now = util.isoWithOffset(new Date());
    if (!session.draftId) session.draftId = util.uuidV4();
    var draft = {
      draft_id: session.draftId,
      form_id: session.form.id,
      form_version: session.form.version,
      data: data,
      created_at: session.draftCreatedAt || now,
      updated_at: now
    };
    await store.put('drafts', draft);
    session.draftExists = true;
    session.draftCreatedAt = draft.created_at;
    if (session.changeSeq === seqAtStart) session.dirty = false;
    if (session.mode === 'new') {
      session.mode = 'draft';
      try {
        window.history.replaceState(null, '', '#/fill?draft=' + encodeURIComponent(session.draftId));
      } catch (e) { /* 忽略：不影响填写 */ }
    }
    var newRefs = store.collectUidsFromData(data);
    var cand = {};
    Object.keys(session.removedUids).forEach(function (u) { cand[u] = true; });
    Object.keys(session.persistedRefs).forEach(function (u) {
      if (!newRefs[u]) cand[u] = true;
    });
    session.persistedRefs = newRefs;
    try { await store.cleanupUnreferenced(cand); } catch (e2) { /* 忽略清理失败 */ }
    Object.keys(cand).forEach(function (u) {
      delete session.removedUids[u];
      delete session.sessionNewUids[u];
    });
  }

  /* ---------------- 数据收集与校验 ---------------- */

  function collectData(session) {
    var data = {};
    var fields = session.form.fields || [];
    for (var i = 0; i < fields.length; i++) {
      var field = fields[i];
      if (!field || !field.id) continue;
      var t = ftype(field);
      var v = session.data[field.id];
      if (t === 'number') {
        var s = util.trim(v == null ? '' : String(v));
        if (s === '') data[field.id] = '';
        else if (isNumericStr(s)) {
          var n = Number(s);
          data[field.id] = n === 0 ? 0 : n;
        } else data[field.id] = s;
      } else if (t === 'checkbox' || t === 'multiselect') {
        data[field.id] = Array.isArray(v) ? v.map(function (x) { return String(x); }) : [];
      } else if (t === 'unit') {
        var u = (v && typeof v === 'object') ? v : {};
        data[field.id] = {
          name: util.trim(u.name == null ? '' : String(u.name)),
          address: util.trim(u.address == null ? '' : String(u.address)),
          contact: util.trim(u.contact == null ? '' : String(u.contact)),
          phone: util.trim(u.phone == null ? '' : String(u.phone))
        };
      } else if (t === 'image' || t === 'file') {
        var list = Array.isArray(v) ? v : [];
        data[field.id] = list.map(function (m) { return store.normMeta(m); });
      } else {
        data[field.id] = v == null ? '' : String(v);
      }
    }
    if (!session.dropExtra) {
      var extra = session.preserveExtra || {};
      Object.keys(extra).forEach(function (k) {
        if (!(k in data)) data[k] = util.clone(extra[k]);
      });
    }
    return data;
  }

  function validateField(session, field) {
    if (field && field.hidden) return '';
    var t = ftype(field);
    var req = isReq(field);
    var label = String(field.label || field.id || '');
    var v = session.data[field.id];
    if (t === 'text' || t === 'textarea') {
      if (req && util.trim(v == null ? '' : String(v)) === '') return '请填写「' + label + '」';
      return '';
    }
    if (t === 'number') {
      var s = util.trim(v == null ? '' : String(v));
      if (s === '') return req ? '请填写「' + label + '」' : '';
      if (!isNumericStr(s)) return '「' + label + '」请填写有效数字';
      return '';
    }
    if (t === 'date') {
      var ds = util.trim(v == null ? '' : String(v));
      if (ds === '') return req ? '请选择「' + label + '」' : '';
      if (!isValidDateStr(ds)) return '「' + label + '」请选择有效日期';
      return '';
    }
    if (t === 'select' || t === 'radio') {
      var sv = v == null ? '' : String(v);
      if (req && util.trim(sv) === '') return '请选择「' + label + '」';
      return '';
    }
    if (t === 'checkbox' || t === 'multiselect') {
      var arr = Array.isArray(v) ? v : [];
      if (req && arr.length === 0) return '请至少选择一项「' + label + '」';
      return '';
    }
    if (t === 'unit') {
      var u = (v && typeof v === 'object') ? v : {};
      var uname = util.trim(u.name == null ? '' : u.name);
      var uqInfo = quotaUnitInfo(session.form, field, session);
      if (uqInfo) {
        if (!uqInfo.units.length) return '可填报单位名单为空，请先同步表单和单位库';
        if (uname === '') return '请选择「' + label + '」的单位（仅限配额单位名单）';
        if (uqInfo.units.indexOf(uname) < 0) return '「' + uname + '」不在本次可填报的单位名单中';
        /* 已填满的单位仍可选择，提交时确认后强制推送，由管理员对比前期数据选择合并或删除 */
        return '';
      }
      if (req && uname === '') return '请填写「' + label + '」的单位名称';
      return '';
    }
    if (t === 'image' || t === 'file') {
      var list = Array.isArray(v) ? v : [];
      var word = t === 'image' ? '张图片' : '个附件';
      var min = minCountOf(field);
      var max = maxCountOf(field);
      var mb = maxMbOf(field);
      var maxBytes = mb * MB;
      if (list.length < min) {
        if (t === 'image') return '请至少添加 ' + min + ' 张图片（' + label + '）';
        return '请至少添加 ' + min + ' 个附件（' + label + '）';
      }
      if (list.length > max) return '「' + label + '」最多只能添加 ' + max + ' ' + word;
      for (var i = 0; i < list.length; i++) {
        var m = list[i];
        if (!m || typeof m !== 'object' || !m.uid) return '「' + label + '」存在无效附件，请删除后重新添加';
        if (Number(m.size) > maxBytes) return '「' + (m.name || '附件') + '」超过 ' + mb + 'MB 上限，请删除后重新选择';
      }
      return '';
    }
    return '';
  }

  function collectErrors(session) {
    var errs = {};
    var fields = session.form.fields || [];
    for (var i = 0; i < fields.length; i++) {
      var field = fields[i];
      if (!field || !field.id) continue;
      var msg = validateField(session, field);
      if (msg) errs[field.id] = msg;
    }
    return errs;
  }

  async function checkAttachmentBlobs(session, errs) {
    var fields = session.form.fields || [];
    for (var i = 0; i < fields.length; i++) {
      var field = fields[i];
      if (!field || !field.id || field.hidden) continue;
      var t = ftype(field);
      if (t !== 'image' && t !== 'file') continue;
      var list = Array.isArray(session.data[field.id]) ? session.data[field.id] : [];
      for (var j = 0; j < list.length; j++) {
        var m = list[j];
        if (m && m.remote) continue; /* 管理员退回的附件仍在主程序，无需本机 blob */
        var be = null;
        try { be = await store.get('blobs', m.uid); } catch (e) { be = null; }
        if (!be || !be.blob) {
          errs[field.id] = '「' + (m.name || '附件') + '」数据丢失，请删除后重新添加';
          break;
        }
      }
    }
    return errs;
  }

  function paintErrors(session) {
    var first = null;
    var fields = session.form.fields || [];
    for (var i = 0; i < fields.length; i++) {
      var field = fields[i];
      var dom = session.doms[field.id];
      if (!dom) continue;
      var msg = session.errors[field.id] || '';
      dom.err.textContent = msg;
      if (msg) {
        dom.wrap.classList.add('has-error');
        if (!first) first = dom;
      } else {
        dom.wrap.classList.remove('has-error');
      }
    }
    return first;
  }

  function showErrors(session, errs) {
    session.errors = errs || {};
    var first = paintErrors(session);
    var firstMsg = '';
    var fields = session.form.fields || [];
    for (var i = 0; i < fields.length; i++) {
      if (errs[fields[i].id]) { firstMsg = errs[fields[i].id]; break; }
    }
    if (first) {
      try { first.wrap.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (e) {
        try { first.wrap.scrollIntoView(true); } catch (e2) { /* 忽略 */ }
      }
      var fe = first.focusEl;
      if (fe && typeof fe.focus === 'function') {
        try { fe.focus({ preventScroll: true }); } catch (e3) {
          try { fe.focus(); } catch (e4) { /* 忽略 */ }
        }
      }
    }
    if (firstMsg) ui.toast(firstMsg, 'err');
  }

  /* ---------------- 值变更 ---------------- */

  function setValue(session, field, value) {
    session.data[field.id] = value;
    recalcAutoCounts(session);
    session.dirty = true;
    session.changeSeq++;
    if (session.errors && session.errors[field.id]) {
      delete session.errors[field.id];
      var dom = session.doms[field.id];
      if (dom) {
        dom.err.textContent = '';
        dom.wrap.classList.remove('has-error');
      }
    }
    scheduleSave(session);
  }

  /* ---------------- 图片 ---------------- */

  function revokeObjectUrl(session, uid) {
    var u = session.objectUrls[uid];
    if (u) {
      try { URL.revokeObjectURL(u); } catch (e) { /* 忽略 */ }
      delete session.objectUrls[uid];
    }
  }

  function loadImageFromFile(file) {
    return new Promise(function (resolve, reject) {
      var url = '';
      try { url = URL.createObjectURL(file); } catch (e) { reject(e); return; }
      var img = new Image();
      img.onload = function () { resolve({ img: img, url: url }); };
      img.onerror = function () {
        try { URL.revokeObjectURL(url); } catch (e2) { /* 忽略 */ }
        reject(new Error('decode'));
      };
      img.src = url;
    });
  }

  function compressImage(file, maxSide) {
    return loadImageFromFile(file).then(function (res) {
      var img = res.img;
      var w = img.naturalWidth || img.width || 0;
      var ht = img.naturalHeight || img.height || 0;
      try { URL.revokeObjectURL(res.url); } catch (e) { /* 忽略 */ }
      if (!w || !ht) return Promise.reject(new Error('decode'));
      var scale = Math.min(1, maxSide / Math.max(w, ht));
      var tw = Math.max(1, Math.round(w * scale));
      var th = Math.max(1, Math.round(ht * scale));
      var canvas = document.createElement('canvas');
      canvas.width = tw;
      canvas.height = th;
      var ctx = canvas.getContext('2d');
      if (!ctx) return Promise.reject(new Error('canvas'));
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(0, 0, tw, th);
      ctx.drawImage(img, 0, 0, tw, th);
      return new Promise(function (resolve, reject) {
        if (typeof canvas.toBlob !== 'function') { reject(new Error('canvas')); return; }
        canvas.toBlob(function (blob) {
          if (!blob) { reject(new Error('canvas')); return; }
          resolve({ blob: blob, width: tw, height: th });
        }, 'image/jpeg', IMAGE_QUALITY);
      });
    });
  }

  function updateImageCount(session, field) {
    var dom = session.doms[field.id];
    if (!dom || !dom.countEl) return;
    var len = Array.isArray(session.data[field.id]) ? session.data[field.id].length : 0;
    dom.countEl.textContent = len + '/' + dom.maxCount;
    if (len >= dom.maxCount) dom.addBtn.classList.add('is-full');
    else dom.addBtn.classList.remove('is-full');
  }

  function appendImageCell(session, field, meta) {
    var dom = session.doms[field.id];
    if (!dom || !dom.grid) return;
    var cell = h('div', 'img-cell');
    cell.setAttribute('data-uid', meta.uid);
    var inner = h('div', 'img-inner');
    var img = h('img', 'img-thumb');
    img.alt = meta.name || '图片';
    img.setAttribute('draggable', 'false');
    img.style.display = 'none';
    var ph = h('div', 'img-ph', '加载中…');
    var delBtn = h('button', 'img-del', '×');
    delBtn.type = 'button';
    delBtn.setAttribute('aria-label', '删除图片');
    delBtn.addEventListener('click', function (ev) {
      if (ev && ev.stopPropagation) ev.stopPropagation();
      var arr = session.data[field.id];
      if (Array.isArray(arr)) {
        for (var i = 0; i < arr.length; i++) {
          if (arr[i] && arr[i].uid === meta.uid) { arr.splice(i, 1); break; }
        }
      }
      delete session.sessionNewUids[meta.uid];
      session.removedUids[meta.uid] = true;
      revokeObjectUrl(session, meta.uid);
      if (cell.parentNode) cell.parentNode.removeChild(cell);
      updateImageCount(session, field);
      setValue(session, field, Array.isArray(arr) ? arr : []);
    });
    inner.appendChild(img);
    inner.appendChild(ph);
    inner.appendChild(delBtn);
    cell.appendChild(inner);
    dom.grid.insertBefore(cell, dom.addBtn);

    function showUrl(url) {
      img.src = url;
      img.style.display = 'block';
      if (ph.parentNode) ph.parentNode.removeChild(ph);
    }
    if (session.objectUrls[meta.uid]) {
      showUrl(session.objectUrls[meta.uid]);
    } else {
      (function (uid) {
        store.get('blobs', uid).then(function (be) {
          if (session.objectUrls[uid]) { showUrl(session.objectUrls[uid]); return; }
          if (be && be.blob) {
            var url = '';
            try { url = URL.createObjectURL(be.blob); } catch (e) { url = ''; }
            if (url) {
              session.objectUrls[uid] = url;
              showUrl(url);
            } else {
              if (img.parentNode) img.parentNode.removeChild(img);
              ph.textContent = '无法预览';
            }
          } else if (meta && meta.remote) {
            if (img.parentNode) img.parentNode.removeChild(img);
            ph.textContent = '主程序已存图';
          } else {
            if (img.parentNode) img.parentNode.removeChild(img);
            ph.textContent = '图片数据缺失';
            ph.className = 'img-ph img-ph-miss';
          }
        }, function () {
          if (img.parentNode) img.parentNode.removeChild(img);
          ph.textContent = '图片数据缺失';
          ph.className = 'img-ph img-ph-miss';
        });
      })(meta.uid);
    }

    img.addEventListener('click', function () {
      var url = session.objectUrls[meta.uid];
      if (!url) return;
      var sheet = ui.openSheet(meta.name || '图片预览');
      var big = h('img', 'preview-img');
      big.src = url;
      big.alt = meta.name || '图片';
      sheet.body.appendChild(big);
    });
  }

  async function handleImageFiles(session, field, files) {
    var maxCount = maxCountOf(field);
    var maxMb = maxMbOf(field);
    var maxBytes = maxMb * MB;
    var arr = Array.isArray(session.data[field.id]) ? session.data[field.id] : (session.data[field.id] = []);
    var added = [];
    for (var i = 0; i < files.length; i++) {
      if (F !== session || session.finished) break;
      var file = files[i];
      if (arr.length >= maxCount) {
        ui.toast('最多可添加 ' + maxCount + ' 张图片，多余图片已忽略', 'info');
        break;
      }
      if (!isImageFile(file)) {
        ui.toast('「' + ((file && file.name) || '文件') + '」不是支持的图片格式，已忽略', 'err');
        continue;
      }
      var name = (file && file.name) ? String(file.name) : ('photo_' + util.randHex(6) + '.jpg');
      var out = null;
      try {
        out = await compressImage(file, IMAGE_MAX_SIDE);
      } catch (e) {
        out = null;
      }
      if (F !== session || session.finished) break;
      if (!out) {
        ui.toast('无法读取图片「' + name + '」，请改用系统相机拍照或转换为 JPG 后再试', 'err');
        continue;
      }
      if (out.blob.size > maxBytes) {
        ui.toast('图片「' + name + '」压缩后仍超过 ' + maxMb + 'MB 上限（' + util.formatSize(out.blob.size) + '），已忽略', 'err');
        continue;
      }
      if (arr.length >= maxCount) {
        ui.toast('最多可添加 ' + maxCount + ' 张图片，多余图片已忽略', 'info');
        break;
      }
      var uid = util.attUid();
      var meta = { uid: uid, name: name, mime: 'image/jpeg', size: out.blob.size, width: out.width, height: out.height };
      try {
        await store.put('blobs', { uid: uid, blob: out.blob, meta: meta });
      } catch (e2) {
        ui.toast('保存图片失败：' + errMsg(e2) + '（可能是存储空间不足）', 'err');
        continue;
      }
      added.push(uid);
      if (F !== session || session.finished) break;
      arr.push(meta);
      session.sessionNewUids[uid] = true;
      var url = '';
      try { url = URL.createObjectURL(out.blob); } catch (e3) { url = ''; }
      if (url) session.objectUrls[uid] = url;
      appendImageCell(session, field, meta);
      updateImageCount(session, field);
      setValue(session, field, arr);
    }
    if (F !== session || session.finished) {
      var cand = {};
      added.forEach(function (u) { cand[u] = true; });
      if (Object.keys(cand).length) {
        try { await store.cleanupUnreferenced(cand); } catch (e4) { /* 忽略 */ }
      }
    }
  }

  /* ---------------- 附件 ---------------- */

  function updateFileCount(session, field) {
    var dom = session.doms[field.id];
    if (!dom || !dom.fileCount) return;
    var len = Array.isArray(session.data[field.id]) ? session.data[field.id].length : 0;
    dom.fileCount.textContent = '已添加 ' + len + '/' + dom.maxCount;
    if (len >= dom.maxCount) dom.addFileBtn.classList.add('is-full');
    else dom.addFileBtn.classList.remove('is-full');
  }

  function appendFileRow(session, field, meta) {
    var dom = session.doms[field.id];
    if (!dom || !dom.fileList) return;
    var row = h('div', 'file-row');
    row.setAttribute('data-uid', meta.uid);
    var ext = fileExt(meta.name);
    var extEl = h('span', 'file-ext', ext ? ext.slice(0, 4) : 'FILE');
    var info = h('div', 'file-info');
    info.appendChild(h('div', 'file-name', meta.name || '附件'));
    info.appendChild(h('div', 'file-size', util.formatSize(meta.size)));
    var delBtn = h('button', 'file-del', '×');
    delBtn.type = 'button';
    delBtn.setAttribute('aria-label', '删除附件');
    delBtn.addEventListener('click', function () {
      var arr = session.data[field.id];
      if (Array.isArray(arr)) {
        for (var i = 0; i < arr.length; i++) {
          if (arr[i] && arr[i].uid === meta.uid) { arr.splice(i, 1); break; }
        }
      }
      delete session.sessionNewUids[meta.uid];
      session.removedUids[meta.uid] = true;
      if (row.parentNode) row.parentNode.removeChild(row);
      updateFileCount(session, field);
      setValue(session, field, Array.isArray(arr) ? arr : []);
    });
    row.appendChild(extEl);
    row.appendChild(info);
    row.appendChild(delBtn);
    dom.fileList.appendChild(row);
  }

  async function handleFileFiles(session, field, files) {
    var maxCount = maxCountOf(field);
    var maxMb = maxMbOf(field);
    var maxBytes = maxMb * MB;
    var arr = Array.isArray(session.data[field.id]) ? session.data[field.id] : (session.data[field.id] = []);
    for (var i = 0; i < files.length; i++) {
      if (F !== session || session.finished) return;
      var file = files[i];
      if (arr.length >= maxCount) {
        ui.toast('最多可添加 ' + maxCount + ' 个附件，多余文件已忽略', 'info');
        break;
      }
      var name = (file && file.name) ? String(file.name) : '附件';
      var ext = fileExt(name);
      if (FILE_EXTS.indexOf(ext) < 0) {
        ui.toast('不支持的文件类型：「' + name + '」，仅支持 PDF / Office / 文本 / 压缩包 / 图片', 'err');
        continue;
      }
      if (Number(file.size) > maxBytes) {
        ui.toast('文件「' + name + '」超过 ' + maxMb + 'MB 上限（' + util.formatSize(file.size) + '），已忽略', 'err');
        continue;
      }
      var uid = util.attUid();
      var mime = (file.type && String(file.type)) ? String(file.type) : guessMime(ext);
      var meta = { uid: uid, name: name, mime: mime, size: Number(file.size) || 0, width: 0, height: 0 };
      try {
        await store.put('blobs', { uid: uid, blob: file, meta: meta });
      } catch (e) {
        ui.toast('保存附件失败：' + errMsg(e) + '（可能是存储空间不足）', 'err');
        continue;
      }
      if (F !== session || session.finished) {
        try { await store.cleanupUnreferenced([uid]); } catch (e2) { /* 忽略 */ }
        return;
      }
      arr.push(meta);
      session.sessionNewUids[uid] = true;
      appendFileRow(session, field, meta);
      updateFileCount(session, field);
      setValue(session, field, arr);
    }
  }

  /* ---------------- 单位选择面板 ---------------- */

  function openUnitPicker(session, field, onPick, opts) {
    opts = opts || {};
    var restrict = !!opts.restrict;
    var usedMap = (opts.used && typeof opts.used === 'object') ? opts.used : {};
    var perUnit = Math.max(1, Math.floor(Number(opts.perUnit) || 1));
    var allUnits = session.units || [];
    var byName = {};
    for (var bi = 0; bi < allUnits.length; bi++) {
      if (allUnits[bi] && allUnits[bi].name) byName[String(allUnits[bi].name)] = allUnits[bi];
    }
    var units = [];
    if (restrict && Array.isArray(opts.unitNames)) {
      for (var ai = 0; ai < opts.unitNames.length; ai++) {
        var nm = util.trim(String(opts.unitNames[ai] == null ? '' : opts.unitNames[ai]));
        if (!nm) continue;
        var u0 = byName[nm];
        units.push(u0 ? u0 : { id: null, name: nm, address: '', contact: '', phone: '' });
      }
      units.sort(function (a, b) {
        var fa = (Number(usedMap[a.name]) || 0) >= perUnit ? 1 : 0;
        var fb = (Number(usedMap[b.name]) || 0) >= perUnit ? 1 : 0;
        if (fa !== fb) return fa - fb;
        return String(a.name).localeCompare(String(b.name));
      });
    } else {
      units = allUnits.slice();
    }
    var sheet = ui.openSheet(restrict ? '选择单位（配额名单）' : '选择单位');
    var search = h('input', 'inp unit-search');
    search.type = 'search';
    search.placeholder = restrict ? '搜索配额单位名称' : '搜索单位名称 / 地址 / 联系人';
    search.autocomplete = 'off';
    sheet.body.appendChild(search);
    var tip = null;
    if (restrict) {
      tip = h('div', 'unit-quota-tip', '本表单按单位配额填写：只能从配额单位名单中选择，每个单位最多 ' + perUnit + ' 份；已填满的单位仍可选择并强制推送，由管理员对比前期数据后合并或删除');
      sheet.body.appendChild(tip);
    }
    var listEl = h('div', 'unit-list');
    sheet.body.appendChild(listEl);

    function paint(kw) {
      listEl.textContent = '';
      var k = util.trim(kw).toLowerCase();
      var shown = 0;
      for (var i = 0; i < units.length; i++) {
        var u = units[i];
        if (!u || !u.name) continue;
        if (k) {
          var hay = (String(u.name) + ' ' + String(u.address || '') + ' ' + String(u.contact || '') + ' ' + String(u.phone || '')).toLowerCase();
          if (hay.indexOf(k) < 0) continue;
        }
        shown++;
        (function (unit) {
          var used = Math.floor(Number(usedMap[unit.name]) || 0);
          var full = restrict && used >= perUnit;
          var item = h('button', 'unit-item' + (full ? ' unit-item-full' : ''));
          item.type = 'button';
          item.appendChild(h('div', 'unit-item-name', full ? (unit.name + '（名额已满 · 可强制推送）') : unit.name));
          var sub = [];
          if (restrict) sub.push('已填 ' + used + '/' + perUnit + (full ? ' · 已满，可选强制推送' : ''));
          if (unit.address) sub.push(String(unit.address));
          if (unit.contact) sub.push('联系人：' + unit.contact);
          if (unit.phone) sub.push('电话：' + unit.phone);
          if (sub.length) item.appendChild(h('div', 'unit-item-sub', sub.join(' · ')));
          item.addEventListener('click', function () {
            if (full) {
              var okForce = false;
              try {
                okForce = window.confirm('「' + unit.name + '」已填报 ' + used + '/' + perUnit + ' 份（单位配额名额已满）。\n\n仍要选择该单位并强制推送到主程序吗？\n推送后由管理员对比前期数据，选择合并或删除。');
              } catch (eCf) { okForce = false; }
              if (!okForce) return;
              sheet.close();
              onPick(unit, true);
              return;
            }
            sheet.close();
            onPick(unit);
          });
          listEl.appendChild(item);
        })(u);
      }
      if (!shown) {
        var emptyTxt = units.length ? '没有匹配的单位'
          : (restrict ? '可填单位名单为空，请先同步表单和单位库（或联系管理员维护单位名单）'
            : '单位库为空，请手动填写，或先回首页同步单位库');
        listEl.appendChild(h('div', 'unit-empty', emptyTxt));
      }
    }

    search.addEventListener('input', function () { paint(search.value); });
    paint('');
  }

  /* ---------------- 表单内营业执照 OCR 辅助 ---------------- */

  function normUnitName(s) {
    return String(s == null ? '' : s).replace(/[\s（）()·.,，。]/g, '').toLowerCase();
  }

  /* 自动填写表单中名称类似「营业执照代码 / 统一社会信用代码 / 注册号」的文本字段 */
  function fillLicenseCodeFields(session, code) {
    if (!code) return 0;
    var fields = session.form.fields || [];
    var n = 0;
    for (var i = 0; i < fields.length; i++) {
      var f = fields[i];
      if (!f || !f.id) continue;
      var t = ftype(f);
      if (t !== 'text' && t !== 'textarea') continue;
      var label = String(f.label || '');
      if (!/(营业执照|统一社会信用代码|信用代码|注册号)/.test(label)) continue;
      var dom = session.doms && session.doms[f.id];
      var el = dom && dom.focusEl;
      if (el && 'value' in el) {
        el.value = code;
        try { el.dispatchEvent(new Event('input', { bubbles: true })); } catch (e0) { session.data[f.id] = code; }
      } else {
        session.data[f.id] = code;
      }
      n++;
    }
    return n;
  }

  /* 把识别到的单位及营业执照代码记入本机单位库（标记手动新增，后续同步自动提交到主程序） */
  async function rememberFormOcrUnit(pr, chosen) {
    try {
      var name = util.trim((chosen && chosen.name) || (pr && pr.name) || '');
      if (!name) return;
      var code = String((chosen && chosen.license_code) || (pr && pr.code) || '').replace(/\s+/g, '').toUpperCase().slice(0, 40);
      var addr = String((chosen && chosen.address) || (pr && pr.address) || '').trim();
      var cur = null;
      try { cur = await store.get('units', name); } catch (e0) { cur = null; }
      if (!cur && !code && !addr) return;
      var rec = {
        name: name,
        id: (cur && cur.id !== undefined && cur.id !== null) ? cur.id : null,
        address: (cur && cur.address) ? String(cur.address) : addr,
        contact: (cur && cur.contact) ? String(cur.contact) : '',
        phone: (cur && cur.phone) ? String(cur.phone) : '',
        license_code: (cur && cur.license_code) ? String(cur.license_code) : code,
        note: (cur && cur.note) ? String(cur.note) : '',
        local: true,
        updated_at: util.isoWithOffset(new Date())
      };
      if (cur && rec.address === String(cur.address || '') && rec.license_code === String(cur.license_code || '') &&
          rec.contact === String(cur.contact || '') && rec.phone === String(cur.phone || '') &&
          rec.note === String(cur.note || '') && rec.name === String(cur.name || '')) {
        return;
      }
      await store.put('units', rec);
    } catch (e) { /* 忽略单位库写入失败，不影响表单填写 */ }
  }

  /* ---------------- 字段渲染 ---------------- */

  function buildField(session, field) {
    var t = ftype(field);
    var wrap = h('div', 'field');
    wrap.setAttribute('data-fid', field.id);
    var label = h('div', 'field-label');
    if (isReq(field)) label.appendChild(h('span', 'req', '*'));
    label.appendChild(h('span', 'field-label-text', field.label || field.id));
    var inlineHint = '';
    if (t === 'image') inlineHint = '最多 ' + maxCountOf(field) + ' 张，单张 ≤ ' + maxMbOf(field) + 'MB';
    else if (t === 'file') inlineHint = '最多 ' + maxCountOf(field) + ' 个，单个 ≤ ' + maxMbOf(field) + 'MB';
    else if (t === 'checkbox' || t === 'multiselect') inlineHint = '可多选';
    if (inlineHint) label.appendChild(h('span', 'field-hint-inline', inlineHint));
    wrap.appendChild(label);
    if (field.help) wrap.appendChild(h('div', 'field-help', String(field.help)));
    var ctl = h('div', 'field-control');
    wrap.appendChild(ctl);
    var err = h('div', 'field-error');
    wrap.appendChild(err);
    var dom = { wrap: wrap, err: err, ctl: ctl, type: t, focusEl: null };
    session.doms[field.id] = dom;
    var placeholder = (field.placeholder !== null && field.placeholder !== undefined) ? String(field.placeholder) : '';

    if (t === 'text') {
      var inp = h('input', 'inp');
      inp.type = 'text';
      inp.autocomplete = 'off';
      inp.maxLength = 2000;
      if (placeholder) inp.placeholder = placeholder;
      inp.value = session.data[field.id] == null ? '' : String(session.data[field.id]);
      inp.addEventListener('input', function () { setValue(session, field, inp.value); });
      ctl.appendChild(inp);
      dom.focusEl = inp;
    } else if (t === 'textarea') {
      var ta = h('textarea', 'inp ta');
      ta.rows = 4;
      ta.maxLength = 5000;
      if (placeholder) ta.placeholder = placeholder;
      ta.value = session.data[field.id] == null ? '' : String(session.data[field.id]);
      ta.addEventListener('input', function () { setValue(session, field, ta.value); });
      ctl.appendChild(ta);
      dom.focusEl = ta;
    } else if (t === 'number') {
      var num = h('input', 'inp');
      num.type = 'text';
      num.setAttribute('inputmode', 'decimal');
      num.autocomplete = 'off';
      num.placeholder = placeholder || '请输入数字';
      var numAutoSrc = String(field.auto_count_from || '');
      if (numAutoSrc) {
        num.readOnly = true;
        num.className = 'inp inp-readonly';
        num.title = '自动根据对应的具体隐患条数计算，不能手动修改';
      }
      num.value = session.data[field.id] == null ? '' : String(session.data[field.id]);
      if (!numAutoSrc) {
        num.addEventListener('input', function () { setValue(session, field, num.value); });
      }
      ctl.appendChild(num);
      if (numAutoSrc) {
        var autoSrcLabel = '具体隐患';
        var allF = (session.form && session.form.fields) || [];
        for (var ai0 = 0; ai0 < allF.length; ai0++) {
          if (allF[ai0] && allF[ai0].id === numAutoSrc) { autoSrcLabel = String(allF[ai0].label || autoSrcLabel); break; }
        }
        ctl.appendChild(h('div', 'field-tip', '自动根据「' + autoSrcLabel + '」的条数计算（每条一行或按 1. 2. 3. 编号；空或“无”=0），不能手动修改'));
      }
      dom.focusEl = num;
    } else if (t === 'date') {
      var dt = h('input', 'inp');
      dt.type = 'date';
      dt.value = session.data[field.id] ? String(session.data[field.id]) : '';
      var onDate = function () { setValue(session, field, dt.value); };
      dt.addEventListener('input', onDate);
      dt.addEventListener('change', onDate);
      ctl.appendChild(dt);
      dom.focusEl = dt;
    } else if (t === 'select') {
      var sel = h('select', 'inp');
      var opts = optionsOf(session, field);
      var cur = session.data[field.id] == null ? '' : String(session.data[field.id]);
      var emptyOpt = h('option', '', placeholder || '请选择');
      emptyOpt.value = '';
      sel.appendChild(emptyOpt);
      for (var oi = 0; oi < opts.length; oi++) {
        var op = h('option', '', opts[oi]);
        op.value = opts[oi];
        sel.appendChild(op);
      }
      sel.value = cur;
      if (sel.value !== cur) sel.value = '';
      sel.addEventListener('change', function () { setValue(session, field, sel.value); });
      ctl.appendChild(sel);
      if (field.source === 'units' && !(session.units || []).length) {
        ctl.appendChild(h('div', 'field-tip', '单位库为空，请先在首页同步单位库，或在主程序中维护单位。'));
      }
      dom.focusEl = sel;
    } else if (t === 'radio' || t === 'checkbox' || t === 'multiselect') {
      var optList = optionsOf(session, field);
      var grid = h('div', 'opt-grid');
      if (!optList.length) grid.appendChild(h('div', 'field-empty-hint', '该字段未配置选项'));
      var single = (t === 'radio');
      var btns = [];
      (function (optsArr) {
        for (var i = 0; i < optsArr.length; i++) {
          (function (o) {
            var b = h('button', 'opt-btn', o);
            b.type = 'button';
            var on = single ? (String(session.data[field.id] == null ? '' : session.data[field.id]) === o)
              : (Array.isArray(session.data[field.id]) && session.data[field.id].indexOf(o) >= 0);
            if (on) b.className = 'opt-btn on';
            b.addEventListener('click', function () {
              if (single) {
                var curV = String(session.data[field.id] == null ? '' : session.data[field.id]);
                var nv = (curV === o) ? '' : o;
                for (var x = 0; x < btns.length; x++) btns[x].classList.remove('on');
                if (nv === o) b.classList.add('on');
                setValue(session, field, nv);
              } else {
                var arr = Array.isArray(session.data[field.id]) ? session.data[field.id].slice() : [];
                var idx = arr.indexOf(o);
                if (idx >= 0) { arr.splice(idx, 1); b.classList.remove('on'); }
                else { arr.push(o); b.classList.add('on'); }
                var ordered = [];
                for (var y = 0; y < optsArr.length; y++) {
                  if (arr.indexOf(optsArr[y]) >= 0 && ordered.indexOf(optsArr[y]) < 0) ordered.push(optsArr[y]);
                }
                for (var z = 0; z < arr.length; z++) {
                  if (ordered.indexOf(arr[z]) < 0) ordered.push(arr[z]);
                }
                setValue(session, field, ordered);
              }
            });
            btns.push(b);
            grid.appendChild(b);
          })(optList[i]);
        }
      })(optList);
      ctl.appendChild(grid);
      dom.focusEl = btns[0] || null;
    } else if (t === 'unit') {
      var u = (session.data[field.id] && typeof session.data[field.id] === 'object') ? session.data[field.id] : { name: '', address: '', contact: '', phone: '' };
      var uqInfo = quotaUnitInfo(session.form, field, session);
      var quotaField = !!uqInfo;
      var row = h('div', 'unit-name-row');
      var nameInp = h('input', 'inp');
      nameInp.type = 'text';
      nameInp.autocomplete = 'off';
      if (quotaField) {
        nameInp.readOnly = true;
        nameInp.className = 'inp inp-readonly';
        nameInp.placeholder = '请点击右侧「选择单位」（仅限配额名单）';
        nameInp.title = '本表单按单位配额填写，只能从配额单位名单中选择';
      } else {
        nameInp.placeholder = '单位名称（可手动输入）';
      }
      nameInp.value = u.name || '';
      var pickBtn = h('button', 'btn btn-ghost btn-pick-unit', '选择单位');
      pickBtn.type = 'button';
      row.appendChild(nameInp);
      row.appendChild(pickBtn);
      ctl.appendChild(row);
      var ocrRow = h('div', 'unit-ocr-row');
      var ocrBtn = h('button', 'btn btn-ghost btn-mini unit-ocr-btn', '拍照识别营业执照');
      ocrBtn.type = 'button';
      var ocrStat = h('span', 'ocr-inline-status', '');
      ocrRow.appendChild(ocrBtn);
      ocrRow.appendChild(ocrStat);
      ctl.appendChild(ocrRow);
      var subDefs = [
        { key: 'address', ph: '地址', tel: false },
        { key: 'contact', ph: '联系人', tel: false },
        { key: 'phone', ph: '电话', tel: true }
      ];
      var subInputs = {};
      function unitObj() {
        var cur = session.data[field.id];
        if (!cur || typeof cur !== 'object') {
          cur = { name: '', address: '', contact: '', phone: '' };
          session.data[field.id] = cur;
        }
        return cur;
      }
      nameInp.addEventListener('input', function () {
        if (quotaField) return; /* 配额表单只能通过单位名单选择 */
        var cur = unitObj();
        cur.name = nameInp.value;
        setValue(session, field, cur);
      });
      for (var si = 0; si < subDefs.length; si++) {
        (function (sd) {
          var inp2 = h('input', 'inp unit-sub');
          inp2.type = 'text';
          inp2.autocomplete = 'off';
          inp2.placeholder = sd.ph;
          if (sd.tel) inp2.setAttribute('inputmode', 'tel');
          inp2.value = u[sd.key] || '';
          inp2.addEventListener('input', function () {
            var cur2 = unitObj();
            cur2[sd.key] = inp2.value;
            setValue(session, field, cur2);
          });
          ctl.appendChild(inp2);
          subInputs[sd.key] = inp2;
        })(subDefs[si]);
      }
      var qtip = null;
      function refreshForceTip() {
        if (!qtip) return;
        if (session.forceQuota && session.forceQuotaField === field.id) {
          qtip.className = 'field-tip unit-quota-force';
          qtip.textContent = '「' + (session.forceQuotaUnit || '') + '」已填报数据：提交时将强制推送到主程序，由管理员对比前期数据后选择合并或删除。';
        } else {
          qtip.className = 'field-tip';
          qtip.textContent = '本表单按单位配额填写：只能从配额单位名单中选择，每个单位最多 ' + (uqInfo ? uqInfo.per_unit : 1) + ' 份（已满单位仍可选择强制推送，由管理员对比前期数据后处理）';
        }
      }
      function applyPickedUnit(unit, force) {
        var prev = (session.data[field.id] && typeof session.data[field.id] === 'object') ? session.data[field.id] : {};
        var same = String(prev.name || '') === String(unit.name || '');
        var nu = {
          name: unit.name || '',
          address: unit.address ? String(unit.address) : (same ? String(prev.address || '') : ''),
          contact: unit.contact ? String(unit.contact) : (same ? String(prev.contact || '') : ''),
          phone: unit.phone ? String(unit.phone) : (same ? String(prev.phone || '') : '')
        };
        nameInp.value = nu.name;
        subInputs.address.value = nu.address;
        subInputs.contact.value = nu.contact;
        subInputs.phone.value = nu.phone;
        setValue(session, field, nu);
        if (quotaField) {
          var needForce = unitNeedsForce(session, field, nu.name);
          var useForce = !!force && needForce;
          session.forceQuota = useForce;
          session.forceQuotaField = useForce ? field.id : '';
          session.forceQuotaUnit = useForce ? nu.name : '';
          session.forceQuotaAck = false;
          refreshForceTip();
        }
      }
      pickBtn.addEventListener('click', function () {
        var qinfo = quotaUnitInfo(session.form, field, session);
        if (!qinfo) {
          openUnitPicker(session, field, applyPickedUnit);
          return;
        }
        if (!qinfo.units.length) {
          ui.toast('可填单位名单为空，请先同步表单和单位库（或联系管理员维护单位名单）', 'info');
          return;
        }
        openUnitPicker(session, field, applyPickedUnit, {
          restrict: true, unitNames: qinfo.units, used: qinfo.used, perUnit: qinfo.per_unit
        });
      });
      /* 表单单位字段直接拍照 / 选图识别营业执照：自动填入单位信息、营业执照代码字段并记入本机单位库 */
      var ocrBusy = false;
      async function onFormOcr() {
        if (ocrBusy) return;
        if (!(MF.licenseOcr && MF.licenseOcr.pickAndRecognize)) {
          ui.toast('当前环境不支持营业执照识别', 'info');
          return;
        }
        ocrBusy = true;
        ocrBtn.disabled = true;
        ocrStat.textContent = '正在识别营业执照，请稍候…';
        try {
          var res = await MF.licenseOcr.pickAndRecognize();
          var pr = (res && res.parsed) || {};
          var code = String(pr.code || '').replace(/\s+/g, '').toUpperCase().slice(0, 40);
          var ocrName = util.trim(pr.name || '');
          if (!ocrName && !code) throw new Error('未能从图片中识别出单位名称或营业执照代码，请重试或手动填写');
          var allUnits = session.units || [];
          var byName = null, byCode = null;
          for (var ui0 = 0; ui0 < allUnits.length; ui0++) {
            var uu = allUnits[ui0];
            if (!uu || !uu.name) continue;
            if (ocrName && String(uu.name) === ocrName && !byName) byName = uu;
            if (code && String(uu.license_code || '').replace(/\s+/g, '').toUpperCase() === code && !byCode) byCode = uu;
          }
          var qinfo = quotaUnitInfo(session.form, field, session);
          var chosen = null;
          if (qinfo) {
            var quotaName = '';
            if (ocrName) {
              for (var qi = 0; qi < qinfo.units.length; qi++) {
                if (String(qinfo.units[qi]) === ocrName) { quotaName = String(qinfo.units[qi]); break; }
              }
              if (!quotaName) {
                var nn = normUnitName(ocrName);
                for (var qj = 0; qj < qinfo.units.length; qj++) {
                  if (normUnitName(qinfo.units[qj]) === nn) { quotaName = String(qinfo.units[qj]); break; }
                }
              }
            }
            if (!quotaName && byCode) {
              for (var qk = 0; qk < qinfo.units.length; qk++) {
                if (String(qinfo.units[qk]) === String(byCode.name)) { quotaName = String(qinfo.units[qk]); break; }
              }
            }
            if (!quotaName) {
              throw new Error('识别到「' + (ocrName || code || '单位') + '」不在本表单的配额单位名单中，请从「选择单位」选择或联系管理员维护名单');
            }
            var base = (byName && String(byName.name) === quotaName) ? byName : ((byCode && String(byCode.name) === quotaName) ? byCode : null);
            chosen = base ? Object.assign({}, base) : { name: quotaName, address: pr.address || '', contact: '', phone: '' };
            if (!chosen.address && pr.address) chosen.address = pr.address;
            if (!chosen.license_code && code) chosen.license_code = code;
          } else {
            chosen = byCode || byName || null;
            if (!chosen) {
              if (!ocrName) throw new Error('未识别出单位名称，请重试或手动填写');
              chosen = { name: ocrName, address: pr.address || '', contact: '', phone: '' };
            }
            if (!chosen.address && pr.address) chosen.address = pr.address;
            if (!chosen.license_code && code) chosen.license_code = code;
          }
          applyPickedUnit(chosen);
          var filled = fillLicenseCodeFields(session, code || chosen.license_code || '');
          await rememberFormOcrUnit(pr, chosen);
          ocrStat.textContent = '已识别：' + chosen.name + (filled ? '（已填营业执照代码）' : '');
          ui.toast('已识别营业执照：' + chosen.name + (code ? ' · ' + code : ''), 'ok', 3000);
        } catch (e) {
          ocrStat.textContent = '';
          if (e && e.cancelled) return;
          ui.toast('识别失败：' + errMsg(e), 'err', 3800);
        } finally {
          ocrBusy = false;
          ocrBtn.disabled = false;
        }
      }
      ocrBtn.addEventListener('click', function () { onFormOcr(); });
      if (quotaField) {
        nameInp.addEventListener('click', function () { pickBtn.click(); });
        qtip = h('div', 'field-tip', '');
        ctl.insertBefore(qtip, subInputs.address || null);
        if (u.name && unitNeedsForce(session, field, u.name)) {
          session.forceQuota = true;
          session.forceQuotaField = field.id;
          session.forceQuotaUnit = u.name;
        }
        refreshForceTip();
      }
      dom.focusEl = nameInp;
    } else if (t === 'image') {
      var maxCount = maxCountOf(field);
      var grid2 = h('div', 'img-grid');
      var fileInput = h('input', 'file-hidden');
      fileInput.type = 'file';
      fileInput.accept = 'image/*';
      fileInput.multiple = true;
      fileInput.addEventListener('change', function () {
        var copy = Array.prototype.slice.call(fileInput.files || []);
        fileInput.value = '';
        if (copy.length) {
          handleImageFiles(session, field, copy).catch(function (e) {
            ui.toast('添加图片失败：' + errMsg(e), 'err');
          });
        }
      });
      var addBtn = h('button', 'img-add');
      addBtn.type = 'button';
      var addInner = h('span', 'img-add-inner');
      addInner.appendChild(h('span', 'img-add-plus', '＋'));
      addInner.appendChild(h('span', 'img-add-text', '添加图片'));
      var countEl = h('span', 'img-count', '0/' + maxCount);
      addInner.appendChild(countEl);
      addBtn.appendChild(addInner);
      addBtn.addEventListener('click', function () {
        var curArr = session.data[field.id];
        var len = Array.isArray(curArr) ? curArr.length : 0;
        if (len >= maxCount) {
          ui.toast('最多可添加 ' + maxCount + ' 张图片，可先删除部分图片再添加', 'info');
          return;
        }
        fileInput.click();
      });
      grid2.appendChild(addBtn);
      ctl.appendChild(grid2);
      ctl.appendChild(fileInput);
      dom.grid = grid2;
      dom.addBtn = addBtn;
      dom.countEl = countEl;
      dom.fileInput = fileInput;
      dom.maxCount = maxCount;
      var arr0 = Array.isArray(session.data[field.id]) ? session.data[field.id] : [];
      for (var ai = 0; ai < arr0.length; ai++) appendImageCell(session, field, arr0[ai]);
      updateImageCount(session, field);
    } else if (t === 'file') {
      var fMax = maxCountOf(field);
      var listEl = h('div', 'file-list');
      var fInput = h('input', 'file-hidden');
      fInput.type = 'file';
      fInput.multiple = true;
      fInput.accept = '.' + FILE_EXTS.join(',.');
      fInput.addEventListener('change', function () {
        var copy2 = Array.prototype.slice.call(fInput.files || []);
        fInput.value = '';
        if (copy2.length) {
          handleFileFiles(session, field, copy2).catch(function (e) {
            ui.toast('添加附件失败：' + errMsg(e), 'err');
          });
        }
      });
      var fAdd = h('button', 'btn btn-ghost add-file-btn', '＋ 添加附件');
      fAdd.type = 'button';
      fAdd.addEventListener('click', function () {
        var curArr2 = session.data[field.id];
        var len2 = Array.isArray(curArr2) ? curArr2.length : 0;
        if (len2 >= fMax) {
          ui.toast('最多可添加 ' + fMax + ' 个附件，可先删除部分附件再添加', 'info');
          return;
        }
        fInput.click();
      });
      var fCount = h('span', 'file-count', '');
      ctl.appendChild(listEl);
      var addRow = h('div', 'file-add-row');
      addRow.appendChild(fAdd);
      addRow.appendChild(fCount);
      ctl.appendChild(addRow);
      ctl.appendChild(fInput);
      dom.fileList = listEl;
      dom.addFileBtn = fAdd;
      dom.fileCount = fCount;
      dom.fileInput = fInput;
      dom.maxCount = fMax;
      var arrF = Array.isArray(session.data[field.id]) ? session.data[field.id] : [];
      for (var fi = 0; fi < arrF.length; fi++) appendFileRow(session, field, arrF[fi]);
      updateFileCount(session, field);
    }
    return wrap;
  }

  /* ---------------- 提交 / 保存 ---------------- */

  function setSubmitting(session, busy) {
    if (session.submitBtn) {
      session.submitBtn.disabled = busy;
      if (session.mode === 'record') session.submitBtn.textContent = busy ? '保存中…' : '保存修改';
      else session.submitBtn.textContent = busy ? '提交中…' : '提交';
    }
    if (session.draftBtn) session.draftBtn.disabled = busy;
  }

  async function onSaveDraftClick() {
    var session = F;
    if (!session || session.submitting) return;
    clearTimer(session);
    try {
      await saveDraft(true);
      if (session !== F) return;
      ui.toast('草稿已保存', 'ok');
    } catch (e) {
      ui.toast('草稿保存失败：' + errMsg(e), 'err');
    }
  }

  function displayValueText(field, v) {
    var t = field ? field.type : '';
    var text = '';
    if (v === undefined || v === null) text = '';
    else if (t === 'unit') {
      var u = (typeof v === 'object') ? v : { name: String(v) };
      var parts = [];
      if (u.name) parts.push(String(u.name));
      if (u.address) parts.push('地址：' + u.address);
      if (u.contact) parts.push('联系人：' + u.contact);
      if (u.phone) parts.push('电话：' + u.phone);
      text = parts.join(' / ');
    } else if (t === 'image' || t === 'file') {
      var arr = Array.isArray(v) ? v : [];
      text = arr.map(function (m, i) {
        if (m && typeof m === 'object') return String(m.name || ('附件' + (i + 1)));
        return String(m);
      }).join('、');
    } else if (Array.isArray(v)) {
      text = v.map(function (x) { return String(x); }).join('、');
    } else if (typeof v === 'object') {
      text = JSON.stringify(v);
    } else {
      text = util.trim(String(v));
    }
    if (text === '') text = '（空）';
    if (text.length > 140) text = text.slice(0, 140) + '…';
    return text;
  }

  function normalizeCompareValue(field, v) {
    var t = field ? field.type : '';
    if (v === undefined || v === null) return '';
    if (t === 'unit') {
      var u = (typeof v === 'object') ? v : { name: String(v) };
      return ['name', 'address', 'contact', 'phone'].map(function (k) {
        return util.trim(u[k] == null ? '' : String(u[k]));
      }).join('|');
    }
    if (t === 'image' || t === 'file') {
      var arr = Array.isArray(v) ? v : [];
      return arr.map(function (m) {
        if (m && typeof m === 'object') return [m.uid || '', m.name || '', Number(m.size) || 0].join(':');
        return String(m);
      }).join('|');
    }
    if (Array.isArray(v)) return v.map(function (x) { return String(x); }).join('|');
    if (typeof v === 'object') return JSON.stringify(v);
    return util.trim(String(v));
  }

  function buildChangeList(session, newData) {
    var newFields = (session.form && session.form.fields) || [];
    var oldFields = (session.originalSnapshot && Array.isArray(session.originalSnapshot.fields)) ? session.originalSnapshot.fields : [];
    var oldMap = {}, newMap = {};
    oldFields.forEach(function (f) { if (f && f.id) oldMap[f.id] = f; });
    newFields.forEach(function (f) { if (f && f.id) newMap[f.id] = f; });
    var seen = {}, out = [];
    function consider(field, presentOld, presentNew) {
      if (!field || !field.id || seen[field.id]) return;
      seen[field.id] = true;
      var ov = session.originalData ? session.originalData[field.id] : undefined;
      var nv = newData[field.id];
      if (normalizeCompareValue(field, ov) === normalizeCompareValue(field, nv)) return;
      var note = '';
      if (presentOld && !presentNew) note = '字段已从新版本移除';
      else if (!presentOld && presentNew) note = '新版本新增字段';
      out.push({
        id: field.id,
        label: field.label || field.id,
        note: note,
        oldText: presentOld ? displayValueText(field, ov) : '（无）',
        newText: presentNew ? displayValueText(field, nv) : '（无）'
      });
    }
    newFields.forEach(function (f) {
      var presentOld = oldFields.length ? !!oldMap[f.id] : true;
      consider(f, presentOld, true);
    });
    oldFields.forEach(function (f) { consider(f, true, false); });
    if (session.originalData) {
      Object.keys(session.originalData).forEach(function (k) {
        if (seen[k]) return;
        var ov = session.originalData[k], nv = newData[k];
        if (JSON.stringify(ov) === JSON.stringify(nv)) return;
        seen[k] = true;
        out.push({ id: k, label: k, note: '', oldText: displayValueText(null, ov),
          newText: nv === undefined ? '（无）' : displayValueText(null, nv) });
      });
    }
    return out;
  }

  function buildVersionDiffCard(session) {
    var card = h('div', 'card ver-diff-card');
    card.appendChild(h('div', 'ver-diff-title', '表单版本对比：v' + (session.originalVersion || 1) + ' → v' + session.form.version));
    if (session.snapshotFallback) {
      card.appendChild(h('div', 'ver-diff-note', '提示：缺少原版本字段快照，字段差异可能不完整；保存时将按当前表单 v' + session.form.version + ' 校验。'));
    }
    if (session.versionChanged) {
      var vd = session.versionDiff || { added: [], removed: [], changed: [], changedCount: 0 };
      if (!vd.changedCount && !session.snapshotFallback) card.appendChild(h('div', 'ver-diff-note', '新旧版本字段结构无差异。'));
      (vd.added || []).forEach(function (f) {
        card.appendChild(h('div', 'ver-diff-line add', '＋ 新增字段：' + (f.label || f.id) + (f.required ? '（必填）' : '')));
      });
      (vd.removed || []).forEach(function (f) {
        card.appendChild(h('div', 'ver-diff-line del', '－ 移除字段：' + (f.label || f.id) + '（保存后不再保留）'));
      });
      (vd.changed || []).forEach(function (c) {
        card.appendChild(h('div', 'ver-diff-line', '～ ' + (c.label || c.id) + '：' + (c.msgs || []).join('；')));
      });
      card.appendChild(h('div', 'ver-diff-note', '按最新表单 v' + session.form.version + ' 编辑：相同字段保留原值，新增字段请补充；保存前会弹出内容变更对比确认。'));
    }
    return card;
  }

  function openDiffSheet(session, data, changes) {
    var sheet = ui.openSheet('确认修改已同步记录');
    var body = sheet.body;
    var vFrom = session.originalVersion || 1;
    var vTo = session.form.version;
    body.appendChild(h('div', 'diff-summary', '表单：' + (session.form.name || '未命名表单') + ' · 版本 v' + vFrom +
      (vTo !== vFrom ? ' → v' + vTo : '') + ' · 内容变更 ' + changes.length + ' 项'));
    if (session.versionChanged) {
      var vd = session.versionDiff || { added: [], removed: [], changed: [], changedCount: 0 };
      var vbox = h('div', 'diff-section');
      vbox.appendChild(h('div', 'diff-section-title', '表单版本变化（v' + vFrom + ' → v' + vTo + '）'));
      if (session.snapshotFallback) vbox.appendChild(h('div', 'diff-note', '缺少原版本快照，字段差异可能不完整，仅供参考。'));
      if (!vd.changedCount && !session.snapshotFallback) vbox.appendChild(h('div', 'diff-note', '新旧版本字段结构无差异（仅版本号变化）。'));
      (vd.added || []).forEach(function (f) {
        vbox.appendChild(h('div', 'diff-item diff-added', '＋ 新增字段：' + (f.label || f.id) + (f.required ? '（必填）' : '')));
      });
      (vd.removed || []).forEach(function (f) {
        vbox.appendChild(h('div', 'diff-item diff-removed', '－ 移除字段：' + (f.label || f.id) + '（保存后不再保留）'));
      });
      (vd.changed || []).forEach(function (c) {
        vbox.appendChild(h('div', 'diff-item', '～ ' + (c.label || c.id) + '：' + (c.msgs || []).join('；')));
      });
      body.appendChild(vbox);
    }
    var cbox = h('div', 'diff-section');
    cbox.appendChild(h('div', 'diff-section-title', '内容变更（' + changes.length + ' 项）'));
    if (!changes.length) {
      cbox.appendChild(h('div', 'diff-note', '字段内容没有变化' + (session.versionChanged ? '，仅按新表单版本提交' : '') + '。'));
    }
    changes.forEach(function (c) {
      var item = h('div', 'diff-change');
      item.appendChild(h('div', 'diff-change-label', c.label + (c.note ? '（' + c.note + '）' : '')));
      var od = h('div', 'diff-old', '原：' + c.oldText);
      var nd = h('div', 'diff-new', '新：' + c.newText);
      item.appendChild(od);
      item.appendChild(nd);
      cbox.appendChild(item);
    });
    body.appendChild(cbox);
    body.appendChild(h('div', 'diff-note', '提交后将更新主程序中原记录（记录编号不变）并写入改动日志；若管理员已修改该记录，会提示先同步最新记录。'));
    var actions = h('div', 'diff-actions');
    var cancel = h('button', 'btn btn-ghost', '返回继续编辑');
    cancel.type = 'button';
    cancel.addEventListener('click', function () { sheet.close(); });
    var ok = h('button', 'btn btn-primary', '确认提交修改');
    ok.type = 'button';
    ok.addEventListener('click', function () {
      if (session.submitting) return;
      sheet.close();
      finishSubmit(session, data);
    });
    actions.appendChild(cancel);
    actions.appendChild(ok);
    body.appendChild(actions);
  }

  async function submit() {
    var session = F;
    if (!session || session.submitting || session.finished) return;
    var errs = collectErrors(session);
    if (!util.hasKeys(errs)) {
      try {
        await checkAttachmentBlobs(session, errs);
      } catch (e) {
        ui.toast('校验附件失败：' + errMsg(e), 'err');
        return;
      }
      if (session !== F) return;
    }
    if (util.hasKeys(errs)) {
      showErrors(session, errs);
      return;
    }
    /* 单位配额已满：确认后强制推送，由主程序管理员对比前期数据后合并或删除 */
    if (session.mode !== 'synced') {
      var fqNeed = computeForceQuota(session);
      if (fqNeed) {
        if (!session.forceQuotaAck) {
          var okFq = false;
          try {
            okFq = window.confirm('「' + fqNeed.unit + '」已填报数据（单位配额名额已满）。\n\n确定强制推送到主程序吗？\n推送后由管理员对比前期数据，选择合并或删除。');
          } catch (eFq) { okFq = false; }
          if (!okFq) return;
          session.forceQuotaAck = true;
        }
        session.forceQuota = true;
        session.forceQuotaField = fqNeed.fid;
        session.forceQuotaUnit = fqNeed.unit;
      } else {
        session.forceQuota = false;
        session.forceQuotaField = '';
        session.forceQuotaUnit = '';
      }
    } else {
      session.forceQuota = false;
      session.forceQuotaField = '';
      session.forceQuotaUnit = '';
    }
    var data = collectData(session);
    if (session.mode === 'synced') {
      var changes = buildChangeList(session, data);
      if (!changes.length && !session.versionChanged) {
        ui.toast('内容没有变化，无需提交', 'info');
        return;
      }
      openDiffSheet(session, data, changes);
      return;
    }
    await finishSubmit(session, data);
  }

  async function finishSubmit(session, data) {
    if (!session || session.submitting || session.finished) return;
    if (F !== session) return;
    session.submitting = true;
    clearTimer(session);
    setSubmitting(session, true);
    try {
      var now = util.isoWithOffset(new Date());
      var prev = null;
      if (session.mode === 'record' || session.mode === 'synced') {
        prev = await store.get('outbox', session.recordUid);
        if (session.mode === 'record') {
          if (!prev) throw new Error('原待同步记录不存在，可能已被删除或已同步');
          if (prev.status === 'uploading') throw new Error('该记录正在同步中，请稍后再试');
        } else if (prev && prev.status === 'uploading') {
          throw new Error('该记录正在同步中，请稍后再试');
        }
      }
      var record;
      if (prev) {
        record = Object.assign({}, prev, { data: data, status: 'pending', last_error: '', force_quota: !!session.forceQuota, updated_at: now });
        if (record.attempts === null || record.attempts === undefined) record.attempts = 0;
      } else if (session.mode === 'synced') {
        record = {
          record_uid: session.recordUid,
          form_id: session.form.id,
          form_version: session.form.version,
          filled_at: (session.syncedRecord && session.syncedRecord.filled_at) || now,
          data: data,
          status: 'pending',
          revise: true,
          base_stamp: session.baseStamp || '',
          original_version: session.originalVersion || (session.syncedRecord && session.syncedRecord.form_version) || session.form.version,
          original_unit: session.excludeUnit || '',
          original_data: session.originalData ? util.clone(session.originalData) : null,
          force_quota: false,
          attempts: 0,
          last_error: '',
          created_at: now,
          updated_at: now
        };
      } else {
        record = {
          record_uid: util.uuidV4(),
          form_id: session.form.id,
          form_version: session.form.version,
          filled_at: now,
          data: data,
          status: 'pending',
          force_quota: !!session.forceQuota,
          attempts: 0,
          last_error: '',
          created_at: now,
          updated_at: now
        };
      }
      await store.put('outbox', record);
      if (session.mode === 'draft' && session.draftId) {
        await store.del('drafts', session.draftId);
      }
      var newRefs = store.collectUidsFromData(data);
      var cand = {};
      Object.keys(session.removedUids).forEach(function (u) { cand[u] = true; });
      Object.keys(session.persistedRefs || {}).forEach(function (u) {
        if (!newRefs[u]) cand[u] = true;
      });
      try { await store.cleanupUnreferenced(cand); } catch (e2) { /* 忽略清理失败 */ }
      session.finished = true;
      teardownDom(session);
      if (F === session) F = null;
      if (MF.app && MF.app.refreshBadge) MF.app.refreshBadge();
      var target;
      if (session.mode === 'synced') {
        ui.toast('修改已保存，正在同步…', 'ok');
        target = '#/records?tab=outbox';
      } else if (prev) {
        ui.toast('修改已保存，等待同步', 'ok');
        target = '#/records?tab=outbox';
      } else if (session.forceQuota) {
        ui.toast('已保存，待同步 1 条（强制推送，管理员将对比前期数据后合并或删除）', 'ok', 3400);
        target = '#/home';
      } else {
        ui.toast('已保存，待同步 1 条', 'ok');
        target = '#/home';
      }
      MF.app.navigate(target);
      if (session.mode === 'synced') {
        setTimeout(function () {
          try {
            if (store.pairedIdentity() && MF.sync && !MF.sync.isRunning()) MF.app.startSync();
          } catch (e3) { /* 忽略 */ }
        }, 220);
      }
    } catch (e) {
      session.submitting = false;
      setSubmitting(session, false);
      ui.toast((session.mode === 'record' || session.mode === 'synced' ? '保存失败：' : '提交失败：') + errMsg(e), 'err');
    }
  }
  /* ---------------- 挂载与生命周期 ---------------- */

  function mount(session, container) {
    container.textContent = '';
    var page = h('div', 'page fill-page');
    var head = h('div', 'fill-head');
    var titleRow = h('div', 'fill-title-row');
    titleRow.appendChild(h('span', 'fill-title', session.form.name || '未命名表单'));
    titleRow.appendChild(h('span', 'ver', 'v' + session.form.version));
    if (session.mode === 'record') titleRow.appendChild(h('span', 'badge badge-pending', session.reviseOfAccepted ? '修改已同步' : '编辑待同步'));
    if (session.mode === 'synced') {
      titleRow.appendChild(h('span', 'badge badge-info', session.versionChanged ? ('按最新 v' + session.form.version + ' 编辑') : '编辑已同步'));
    }
    head.appendChild(titleRow);
    if (session.form.description) head.appendChild(h('div', 'fill-desc', String(session.form.description)));
    page.appendChild(head);
    if (session.mode === 'synced' && (session.versionChanged || session.snapshotFallback)) {
      page.appendChild(buildVersionDiffCard(session));
    }
    var fieldsWrap = h('div', 'fields');
    var fields = session.form.fields || [];
    var visibleCount = 0;
    for (var vi = 0; vi < fields.length; vi++) {
      if (fields[vi] && fields[vi].id && !fields[vi].hidden) visibleCount++;
    }
    if (!visibleCount) fieldsWrap.appendChild(h('div', 'field-empty-hint', '该表单没有可填写的字段，可直接提交。'));
    for (var i = 0; i < fields.length; i++) {
      if (!fields[i] || !fields[i].id || fields[i].hidden) continue;
      fieldsWrap.appendChild(buildField(session, fields[i]));
    }
    page.appendChild(fieldsWrap);
    container.appendChild(page);
    recalcAutoCounts(session);

    var bar = h('div', 'fill-bar');
    var inner = h('div', 'fill-bar-inner');
    var leftBtn, rightBtn;
    if (session.mode === 'synced') {
      leftBtn = h('button', 'btn btn-ghost', '取消');
      leftBtn.type = 'button';
      leftBtn.addEventListener('click', function () { MF.app.navigate(session.backTarget || '#/records?tab=synced'); });
      rightBtn = h('button', 'btn btn-primary', '保存修改');
      rightBtn.type = 'button';
      rightBtn.addEventListener('click', function () { submit(); });
    } else if (session.mode === 'record') {
      leftBtn = h('button', 'btn btn-ghost', '取消');
      leftBtn.type = 'button';
      leftBtn.addEventListener('click', function () { MF.app.navigate('#/records?tab=outbox'); });
      rightBtn = h('button', 'btn btn-primary', '保存修改');
      rightBtn.type = 'button';
      rightBtn.addEventListener('click', function () { submit(); });
    } else {
      leftBtn = h('button', 'btn btn-ghost', '存草稿');
      leftBtn.type = 'button';
      leftBtn.addEventListener('click', function () { onSaveDraftClick(); });
      rightBtn = h('button', 'btn btn-primary', '提交');
      rightBtn.type = 'button';
      rightBtn.addEventListener('click', function () { submit(); });
    }
    inner.appendChild(leftBtn);
    inner.appendChild(rightBtn);
    bar.appendChild(inner);
    container.appendChild(bar);
    session.el = container;
    session.submitBtn = rightBtn;
    session.draftBtn = leftBtn;
  }

  function renderFillError(container, message, backTarget) {
    F = null;
    container.textContent = '';
    var page = h('div', 'page');
    var card = h('div', 'card empty-card');
    card.appendChild(h('div', 'empty-icon', '!'));
    card.appendChild(h('div', 'empty-title', '无法打开表单'));
    card.appendChild(h('div', 'empty-desc', message || '未知错误'));
    var b = h('button', 'btn btn-primary btn-block', '返回');
    b.type = 'button';
    b.addEventListener('click', function () { MF.app.navigate(backTarget || '#/home'); });
    card.appendChild(b);
    page.appendChild(card);
    container.appendChild(page);
  }

  function teardownDom(session) {
    clearTimer(session);
    var urls = session.objectUrls || {};
    Object.keys(urls).forEach(function (uid) {
      try { URL.revokeObjectURL(urls[uid]); } catch (e) { /* 忽略 */ }
      delete urls[uid];
    });
  }

  async function render(container, params, seq) {
    if (F) {
      try { await onLeave(); } catch (e) { /* 忽略 */ }
    }
    if (seq !== MF.app.renderSeq) return;
    container.textContent = '';
    container.appendChild(ui.loading('正在打开表单…'));
    if (!store.hasDb()) {
      if (seq !== MF.app.renderSeq) return;
      renderFillError(container, '尚未配对或本地数据不可用，请先前往「设置」配对。', '#/settings');
      return;
    }
    var session = null;
    try {
      if (params && params.synced) session = await buildSyncedSession(params.synced);
      else if (params && params.record) session = await buildRecordSession(params.record);
      else if (params && params.draft) session = await buildDraftSession(params.draft);
      else if (params && params.form) session = await buildNewSession(params.form);
      else session = { error: '缺少表单参数，请从首页进入填写。' };
    } catch (e2) {
      session = { error: '打开表单失败：' + errMsg(e2) };
    }
    if (seq !== MF.app.renderSeq) {
      if (session && !session.error) teardownDom(session);
      return;
    }
    if (!session || session.error) {
      renderFillError(container, (session && session.error) || '无法打开表单', '#/home');
      return;
    }
    if (session.recordUid && MF.notices && MF.notices.markReturnRead) {
      try { MF.notices.markReturnRead(session.recordUid); } catch (eMarkRead) { /* 忽略 */ }
    }
    F = session;
    mount(session, container);
  }

  async function onLeave() {
    var session = F;
    if (!session) return;
    if (!session.finished) {
      var pending = session.dirty || session.timerPending;
      clearTimer(session);
      if (session.mode !== 'record' && session.mode !== 'synced') {
        if (pending) {
          try {
            await saveDraft(true);
          } catch (e) {
            ui.toast('草稿保存失败：' + errMsg(e), 'err');
          }
        }
      } else {
        var cand = {};
        Object.keys(session.removedUids).forEach(function (u) { cand[u] = true; });
        Object.keys(session.sessionNewUids).forEach(function (u) { cand[u] = true; });
        if (Object.keys(cand).length) {
          try { await store.cleanupUnreferenced(cand); } catch (e2) { /* 忽略 */ }
        }
      }
    }
    teardownDom(session);
    if (F === session) F = null;
  }

  /* 切后台 / 页面隐藏时也落盘草稿 */
  function onHide() {
    var session = F;
    if (!session || session.finished || session.mode === 'record' || session.mode === 'synced') return;
    if (!session.dirty && !session.timerPending) return;
    clearTimer(session);
    saveDraft(true).catch(function () { /* 静默失败，下次变化仍会触发保存 */ });
  }

  function bindLifecycle() {
    document.addEventListener('visibilitychange', function () {
      if (document.visibilityState === 'hidden' || document.hidden) onHide();
    });
    window.addEventListener('pagehide', function () { onHide(); });
  }

  MF.fill = {
    render: render,
    onLeave: onLeave,
    onHide: onHide,
    backTarget: function () {
      if (F && F.mode === 'synced') return F.backTarget || (F.recordUid ? ('#/detail?uid=' + encodeURIComponent(F.recordUid)) : '#/records?tab=synced');
      return (F && F.mode === 'record') ? '#/records?tab=outbox' : '#/home';
    },
    isActive: function () { return !!F; }
  };

  bindLifecycle();
})();

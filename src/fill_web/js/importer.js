/* 队员填报 · 表单 JSON 解析与导入比较（标准包 / 旧式模板 / 字段数组） */
(function () {
  'use strict';
  var MF = window.MF = window.MF || {};
  var util = MF.util;
  var importer = {};

  var FIELD_TYPES = ['text', 'textarea', 'number', 'date', 'select', 'radio', 'checkbox', 'multiselect', 'unit', 'image', 'file'];

  function str(v) { return v === null || v === undefined ? '' : String(v); }

  function truthy(v) { return v === true || v === 1 || v === '1' || v === 'true'; }

  function pad4(n) {
    var s = String(n);
    while (s.length < 4) s = '0' + s;
    return s;
  }

  function fail(message) { return { ok: false, message: message }; }

  function normalizeFields(arr) {
    var out = [];
    var used = {};
    if (!Array.isArray(arr)) return out;
    for (var i = 0; i < arr.length; i++) {
      var f = arr[i];
      if (!f || typeof f !== 'object' || Array.isArray(f)) continue;
      var nf = Object.assign({}, f);
      var id = '';
      if (typeof f.id === 'string' || typeof f.id === 'number') id = util.trim(String(f.id));
      if (!id || used[id]) {
        var n = i + 1;
        var cand = '';
        do { cand = 'fld_' + pad4(n); n++; } while (used[cand]);
        id = cand;
      }
      used[id] = true;
      nf.id = id;
      nf.label = str(f.label) || id;
      var t = str(f.type).toLowerCase();
      nf.type = FIELD_TYPES.indexOf(t) >= 0 ? t : 'text';
      nf.required = truthy(f.required);
      var optsIn = f.options;
      if (typeof optsIn === 'string') optsIn = optsIn.split(/[\r\n,，]+/);
      if (!Array.isArray(optsIn)) optsIn = [];
      var optsOut = [];
      var seen = {};
      for (var j = 0; j < optsIn.length; j++) {
        var o = optsIn[j];
        var os = '';
        if (o && typeof o === 'object') os = str(o.label !== undefined ? o.label : o.value);
        else os = str(o);
        os = os.replace(/^\s+|\s+$/g, '');
        if (!os || seen[os]) continue;
        seen[os] = true;
        optsOut.push(os);
      }
      nf.options = optsOut;
      out.push(nf);
    }
    return out;
  }

  function normalizeUnits(arr) {
    var out = [];
    if (!Array.isArray(arr)) return out;
    var seen = {};
    for (var i = 0; i < arr.length; i++) {
      var it = arr[i];
      if (!it || typeof it !== 'object') continue;
      var nm = util.trim(str(it.name));
      if (!nm || seen[nm]) continue;
      seen[nm] = true;
      out.push({
        id: (it.id !== undefined && it.id !== null) ? it.id : null,
        name: nm,
        address: str(it.address),
        contact: str(it.contact),
        phone: str(it.phone)
      });
    }
    return out;
  }

  function normalizeUnitQuota(uq) {
    if (!uq || typeof uq !== 'object') {
      return { enabled: false, per_unit: 1, field_id: '', units: [], tags: [], used: {} };
    }
    var tags = [];
    if (Array.isArray(uq.tags)) {
      for (var ti = 0; ti < uq.tags.length; ti++) {
        var tg = util.trim(str(uq.tags[ti]));
        if (tg && tags.indexOf(tg) < 0) tags.push(tg);
      }
    }
    var units = [];
    if (Array.isArray(uq.units)) {
      for (var i = 0; i < uq.units.length; i++) {
        var nm = util.trim(str(uq.units[i]));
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
    return {
      enabled: truthy(uq.enabled),
      per_unit: per,
      field_id: util.trim(str(uq.field_id)),
      units: units,
      tags: tags,
      used: used
    };
  }

  function normalizeBundleTodos(arr) {
    var out = [];
    if (!Array.isArray(arr)) return out;
    for (var i = 0; i < arr.length; i++) {
      var t = arr[i];
      if (!t || typeof t !== 'object') continue;
      var id = Math.floor(Number(t.id));
      if (!isFinite(id) || id <= 0) continue;
      var ids = [];
      if (Array.isArray(t.member_ids)) {
        for (var j = 0; j < t.member_ids.length; j++) {
          var m = Math.floor(Number(t.member_ids[j]));
          if (isFinite(m) && m > 0 && ids.indexOf(m) < 0) ids.push(m);
        }
      }
      var allM = (t.all_members === undefined || t.all_members === null) ? (ids.length === 0) : truthy(t.all_members);
      out.push({
        id: id,
        title: util.trim(str(t.title)) || '待办事项',
        content: str(t.content),
        due_at: str(t.due_at),
        member_ids: ids,
        all_members: allM,
        updated_at: str(t.updated_at)
      });
    }
    return out;
  }

  function normalizeForm(f, seed) {
    var version = Math.floor(Number(f.version));
    if (!isFinite(version) || version < 1) version = 1;
    var id = util.trim(str(f.id));
    if (!id) id = 'imp_' + util.djb2(JSON.stringify(f) + '|' + (seed || ''));
    return {
      id: id,
      name: util.trim(str(f.name)) || '导入表单',
      description: str(f.description),
      version: version,
      hash: str(f.hash),
      published_at: str(f.published_at),
      auto_sync: (f.auto_sync === undefined || f.auto_sync === null) ? true : truthy(f.auto_sync),
      notify_members: (f.notify_members === undefined || f.notify_members === null) ? true : truthy(f.notify_members),
      quota_limit: Math.max(0, Math.floor(Number(f.quota_limit) || 0)),
      quota_used: Math.max(0, Math.floor(Number(f.quota_used) || 0)),
      unit_quota: normalizeUnitQuota(f.unit_quota),
      fields: normalizeFields(f.fields)
    };
  }

  function wrapLegacy(fieldsArr, meta, raw) {
    var form = {
      id: 'imp_' + util.djb2(raw),
      name: util.trim(str(meta && meta.name)) || '导入表单',
      description: str(meta && meta.description),
      version: 1,
      hash: '',
      published_at: '',
      auto_sync: true,
      quota_limit: 0,
      quota_used: 0,
      unit_quota: normalizeUnitQuota(null),
      fields: normalizeFields(fieldsArr)
    };
    return form;
  }

  function makePlan(form, units, source) {
    var hasImage = false, hasFile = false;
    for (var i = 0; i < form.fields.length; i++) {
      if (form.fields[i].type === 'image') hasImage = true;
      else if (form.fields[i].type === 'file') hasFile = true;
    }
    return {
      form: form,
      units: units || [],
      source: source || 'code',
      fieldCount: form.fields.length,
      hasImage: hasImage,
      hasFile: hasFile,
      unitCount: (units || []).length
    };
  }

  importer.parseParsed = function (parsed, raw, source) {
    if (parsed === null || parsed === undefined || typeof parsed !== 'object') {
      return fail('不是队员填报的表单文件');
    }
    if (Array.isArray(parsed)) {
      if (!parsed.length) return fail('不是队员填报的表单文件');
      var lf = wrapLegacy(parsed, {}, raw);
      return { ok: true, plan: makePlan(lf, [], source) };
    }
    var sc = Number(parsed.schema);
    if (isFinite(sc) && sc > 1) {
      return fail('文件由更新版本生成，请升级队员填报');
    }
    if (parsed.kind === 'xf-fill-bundle') {
      if (!Array.isArray(parsed.forms)) return fail('云端 bundle 格式不正确：缺少 forms');
      var bPlans = [];
      for (var bi = 0; bi < parsed.forms.length; bi++) {
        var pf = parsed.forms[bi];
        if (pf && typeof pf === 'object' && pf.form && typeof pf.form === 'object' && !Array.isArray(pf.form)) pf = pf.form;
        if (!pf || typeof pf !== 'object' || !Array.isArray(pf.fields)) continue;
        var bf = normalizeForm(pf, raw + '#' + bi);
        bPlans.push(makePlan(bf, [], source));
      }
      if (!bPlans.length) return fail('云端 bundle 中没有可导入的表单');
      return {
        ok: true,
        bundle: {
          kind: 'xf-fill-bundle',
          station: str(parsed.station),
          exported_at: str(parsed.exported_at),
          announcement: (parsed.announcement && typeof parsed.announcement === 'object') ? {
            text: str(parsed.announcement.text),
            updated_at: str(parsed.announcement.updated_at)
          } : null,
          plans: bPlans,
          units: normalizeUnits(parsed.units),
          todos: Array.isArray(parsed.todos) ? normalizeBundleTodos(parsed.todos) : null
        }
      };
    }
    if (parsed.kind !== undefined && parsed.kind !== null && parsed.kind !== 'xf-fill-form') {
      return fail('不是队员填报的表单文件');
    }
    var isStd = parsed.kind === 'xf-fill-form' || (parsed.form && typeof parsed.form === 'object' && !Array.isArray(parsed.form) && Array.isArray(parsed.form.fields));
    if (isStd) {
      var fr = parsed.form;
      if (!fr || typeof fr !== 'object' || Array.isArray(fr) || !Array.isArray(fr.fields)) {
        return fail('表单文件格式不正确：缺少 form 或 fields');
      }
      var form = normalizeForm(fr, raw);
      var units = normalizeUnits(parsed.units);
      return { ok: true, plan: makePlan(form, units, source) };
    }
    if (Array.isArray(parsed.fields)) {
      if (!parsed.fields.length) return fail('不是队员填报的表单文件');
      var lf2 = wrapLegacy(parsed.fields, parsed, raw);
      return { ok: true, plan: makePlan(lf2, [], source) };
    }
    return fail('不是队员填报的表单文件');
  };

  importer.parseFormText = function (text, source) {
    var raw = util.trim(text);
    if (!raw) return fail('内容为空，请先选择表单文件或粘贴 JSON 文本');
    var parsed;
    try {
      parsed = JSON.parse(raw);
    } catch (e) {
      return fail('JSON 解析失败：' + util.errMsg(e));
    }
    return importer.parseParsed(parsed, raw, source || 'code');
  };

  /* 解析单个表单包或云端 bundle（自动识别 kind） */
  importer.parseAnyText = function (text, source) {
    var raw = util.trim(text);
    if (!raw) return fail('内容为空，请先选择表单文件或粘贴 JSON 文本');
    var parsed;
    try {
      parsed = JSON.parse(raw);
    } catch (e) {
      return fail('JSON 解析失败：' + util.errMsg(e));
    }
    return importer.parseParsed(parsed, raw, source || 'code');
  };

  /* 与本地同 id 表单比较，给出导入结论 */
  importer.comparePlan = function (plan, local) {
    var v = Number(plan.form.version) || 1;
    if (!local) {
      return { kind: 'new', text: '新增', canImport: true, hint: '本机尚未有此表单，确认后将新增到本机。' };
    }
    var lv = Number(local.version) || 0;
    if (v > lv) {
      return { kind: 'update', text: '更新 v' + lv + ' → v' + v, canImport: true, hint: '本机已有 v' + lv + '，将更新到 v' + v + '；旧版本快照仍保留，用于旧草稿与待同步记录。' };
    }
    if (v === lv) {
      return {
        kind: 'latest',
        text: '已是最新，无需导入',
        canImport: false,
        hint: local.withdrawn ? '本机已是同一版本（当前为撤回状态），无需重复导入。' : '本机已是同一版本，无需重复导入。'
      };
    }
    return {
      kind: 'older',
      text: '本地已是更新版本 v' + lv + '，不导入',
      canImport: false,
      hint: '导入包版本低于本机版本，不会覆盖本机表单。'
    };
  };

  importer.snapshotOf = function (form) {
    return MF.store.snapshotOf(form);
  };

  MF.importer = importer;
})();

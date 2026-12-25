/* 队员填报 · 云端自动更新：外网时定时检查 GitHub 仓库 JSON（表单 + 管理员公告），单向接收主程序推送 */
(function () {
  'use strict';
  var MF = window.MF = window.MF || {};
  var util = MF.util, store = MF.store, api = MF.api;
  var POLL_MS = 60000;
  var started = false, timer = null, checking = false, lastTickTs = 0;

  function toGithubApiUrl(u) {
    try {
      var m = /^https?:\/\/raw\.githubusercontent\.com\/([^/]+)\/([^/]+)\/(.+)$/i.exec(u);
      if (!m) return u;
      var rest = m[3].split('/');
      var branchEnc = rest.shift() || 'main';
      var branch = branchEnc;
      try { branch = decodeURIComponent(branchEnc); } catch (e0) { branch = branchEnc; }
      return 'https://api.github.com/repos/' + m[1] + '/' + m[2] + '/contents/' + rest.join('/') + '?ref=' + encodeURIComponent(branch);
    } catch (e1) { return u; }
  }

  function cacheBust(u) {
    return u + (u.indexOf('?') >= 0 ? '&' : '?') + '_ts=' + Date.now();
  }

  async function getConfig() {
    var savedUrl = '', savedTok = '';
    try {
      savedUrl = String(localStorage.getItem('fill_import_url') || '').trim();
      savedTok = String(localStorage.getItem('fill_import_token') || '').trim();
    } catch (e) { savedUrl = ''; savedTok = ''; }
    var station = null;
    try { if (store.hasDb()) station = await store.kvGet('station', null); } catch (e2) { station = null; }
    var stUrl = (station && station.cloud_url) ? String(station.cloud_url).trim() : '';
    var defUrl = '', defTok = '';
    try { defUrl = String(window.XFDefaultCloudUrl || '').trim(); } catch (e3) { defUrl = ''; }
    try { defTok = String(window.XFDefaultCloudToken || '').trim(); } catch (e4) { defTok = ''; }
    return { url: savedUrl || stUrl || defUrl || '', token: savedTok || defTok || '' };
  }

  async function fetchCloudText(url, token) {
    var headers = {};
    var fetchUrl = cacheBust(url);
    if (token) {
      headers['Authorization'] = 'Bearer ' + token;
      if (/raw\.githubusercontent\.com/i.test(url)) fetchUrl = cacheBust(toGithubApiUrl(url));
    }
    if (fetchUrl.indexOf('api.github.com') >= 0) headers['Accept'] = 'application/vnd.github.raw';
    var resp = await fetch(fetchUrl, { headers: headers, cache: 'no-store' });
    if (!resp.ok) {
      throw new Error('HTTP ' + resp.status + (resp.status === 404 ? '（云端 JSON 尚未生成，或地址 / 只读令牌有误）' : ''));
    }
    return resp.text();
  }

  async function mergeUnitsPreserve(units) {
    if (!Array.isArray(units) || !units.length) return 0;
    var existing = {};
    try {
      var list = await store.getAll('units');
      for (var i = 0; i < (list || []).length; i++) {
        if (list[i] && list[i].name) existing[list[i].name] = list[i];
      }
    } catch (e) { /* 忽略 */ }
    var merged = [];
    for (var j = 0; j < units.length; j++) {
      var u = units[j];
      if (!u || !u.name) continue;
      var old = existing[u.name] || {};
      merged.push({
        name: String(u.name),
        id: (u.id !== undefined && u.id !== null) ? u.id : (old.id !== undefined ? old.id : null),
        address: u.address ? String(u.address) : (old.address || ''),
        contact: u.contact ? String(u.contact) : (old.contact || ''),
        phone: u.phone ? String(u.phone) : (old.phone || ''),
        updated_at: u.updated_at || old.updated_at || ''
      });
    }
    if (merged.length) await store.putMany('units', merged);
    try { await store.kvSet('units_hash', ''); } catch (e2) { /* 忽略：下次局域网同步刷新完整单位库 */ }
    return merged.length;
  }

  function bundleFingerprint(bundle) {
    var forms = (bundle.plans || []).map(function (p) {
      var f = p.form || {};
      return String(f.id) + '@' + (Number(f.version) || 1) + ':' + String(f.hash || '');
    }).sort().join('|');
    var ann = (bundle.announcement && typeof bundle.announcement === 'object')
      ? (String(bundle.announcement.updated_at || '') + '|' + String(bundle.announcement.text || '')) : '';
    return 'v2|' + String(bundle.exported_at || '') + '|' + forms + '|u' + ((bundle.units || []).length) + '|' + ann;
  }

  async function applyBundle(bundle) {
    var now = util.isoWithOffset(new Date());
    var imported = [], latest = 0;
    var plans = bundle.plans || [];
    for (var i = 0; i < plans.length; i++) {
      var plan = plans[i];
      if (!plan || !plan.form || !plan.form.id) continue;
      var local = null;
      try { local = await store.get('forms', plan.form.id); } catch (e) { local = null; }
      var info = MF.importer.comparePlan(plan, local);
      if (!info.canImport) { latest++; continue; }
      var isNew = !local;
      var rec = Object.assign({}, plan.form, { withdrawn: false, source: 'cloud', updated_at: now });
      await store.put('forms', rec);
      await store.put('form_versions', MF.importer.snapshotOf(plan.form));
      imported.push({ id: plan.form.id, name: plan.form.name || '未命名表单', version: Number(plan.form.version) || 1, isNew: isNew, notify: plan.form.notify_members !== false });
    }
    var unitCount = await mergeUnitsPreserve(bundle.units || []);
    var pushedMap = {};
    try { pushedMap = (await store.kvGet('pushed_forms', {})) || {}; } catch (eP) { pushedMap = {}; }
    if (!pushedMap || typeof pushedMap !== 'object') pushedMap = {};
    var notices = [];
    for (var k = 0; k < imported.length; k++) {
      var it = imported[k];
      if (!it.notify) continue; /* 管理员关闭了该表单的「推送提醒」：静默更新 */
      pushedMap[it.id] = { version: it.version, at: now, kind: it.isNew ? 'new' : 'update' };
      notices.push({
        type: 'form',
        key: 'cloudform:' + it.id + ':' + it.version,
        title: (it.isNew ? '管理员推送了新表单：' : '管理员更新了表单：') + it.name,
        body: '版本 v' + it.version + '，点击「首页」查看并填写',
        form_id: it.id,
        created_at: now
      });
    }
    if (imported.length) {
      try { await store.kvSet('pushed_forms', pushedMap); } catch (ePM) { /* 忽略 */ }
      /* 清空局域网表单签名：回到队站局域网后心跳会触发一次同步，与主程序表单状态对齐 */
      try { await store.kvSet('forms_ver', ''); } catch (eFv) { /* 忽略 */ }
    }
    var annNotice = false;
    var ann = (bundle.announcement && typeof bundle.announcement === 'object') ? bundle.announcement : null;
    var annText = ann ? String(ann.text || '').trim() : '';
    if (annText) {
      var lastAnn = null;
      try { lastAnn = await store.kvGet('cloud_announcement', null); } catch (eA) { lastAnn = null; }
      var annSig = String(ann.updated_at || '') + '|' + annText;
      var lastSig = lastAnn ? (String(lastAnn.updated_at || '') + '|' + String(lastAnn.text || '')) : '';
      if (annSig !== lastSig) {
        notices.push({
          type: 'announce',
          key: 'announce:' + (ann.updated_at || '') + ':' + util.djb2(annText),
          title: '管理员通知',
          body: annText.slice(0, 1500),
          created_at: ann.updated_at || now
        });
        try { await store.kvSet('cloud_announcement', { text: annText, updated_at: String(ann.updated_at || ''), seen_at: now }); } catch (eA2) { /* 忽略 */ }
        annNotice = true;
      }
    }
    if (notices.length && MF.notices) {
      try { await MF.notices.notify(notices, { popup: true, system: true }); } catch (eN) { /* 忽略 */ }
    }
    return { imported: imported, latest: latest, units: unitCount, announcement: annNotice, notices: notices.length };
  }

  async function check(manual) {
    if (checking) return { ok: false, busy: true, error: '正在检查云端更新，请稍候' };
    lastTickTs = Date.now();
    if (!store.hasDb()) return { ok: false, skipped: true, error: '本机数据未打开（请先配对）' };
    var ident = store.pairedIdentity() || store.currentIdentity();
    if (!ident) return { ok: false, skipped: true, error: '尚未配对，请先在设置中输入配对码' };
    var cfg = await getConfig();
    var meta = {};
    try { meta = (await store.kvGet('cloud_meta', {})) || {}; } catch (eM) { meta = {}; }
    if (!meta || typeof meta !== 'object') meta = {};
    if (!cfg.url) return { ok: false, skipped: true, error: '未配置云端地址（可在「导入表单」填写链接，或使用默认仓库）', meta: meta };
    checking = true;
    var now = util.isoWithOffset(new Date());
    try {
      var text = await fetchCloudText(cfg.url, cfg.token);
      var res = MF.importer.parseAnyText(text, 'link');
      if (!res.ok || !res.bundle) {
        throw new Error('云端 JSON 不是有效的表单包（' + ((res && res.message) || '缺少 xf-fill-bundle 结构') + '）');
      }
      var bundle = res.bundle;
      var fp = bundleFingerprint(bundle);
      if (meta.fp === fp) {
        meta.checked_at = now;
        meta.last_ok_at = now;
        meta.error = '';
        meta.url = cfg.url;
        try { await store.kvSet('cloud_meta', meta); } catch (eM2) { /* 忽略 */ }
        return { ok: true, changed: false, meta: meta };
      }
      var applied = await applyBundle(bundle);
      meta.fp = fp;
      meta.checked_at = now;
      meta.last_ok_at = now;
      meta.error = '';
      meta.url = cfg.url;
      meta.forms_imported = applied.imported.length;
      meta.last_changed_at = now;
      try { await store.kvSet('cloud_meta', meta); } catch (eM3) { /* 忽略 */ }
      try { MF.bus.emit('cloud:update', applied); } catch (eB) { /* 忽略 */ }
      return { ok: true, changed: true, applied: applied, meta: meta };
    } catch (e) {
      meta.checked_at = now;
      meta.error = util.errMsg(e);
      meta.url = cfg.url;
      try { await store.kvSet('cloud_meta', meta); } catch (eM4) { /* 忽略 */ }
      return { ok: false, error: util.errMsg(e), meta: meta };
    } finally {
      checking = false;
    }
  }

  async function tick() {
    try {
      if (checking) return;
      var settings = store.loadSettings();
      if (!settings.cloud_auto) return;
      if (!store.hasDb()) return;
      var ident = store.pairedIdentity();
      if (!ident) return;
      await check(false);
    } catch (e) { /* 静默：状态记录在 cloud_meta */ }
  }

  function start() {
    if (started) return;
    started = true;
    setTimeout(function () { tick(); }, 5000);
    timer = setInterval(function () { tick(); }, POLL_MS);
    try {
      document.addEventListener('visibilitychange', function () {
        if (document.hidden) return;
        if (Date.now() - lastTickTs < 30000) return;
        tick();
      });
    } catch (e) { /* 忽略 */ }
    if (MF.bus) {
      MF.bus.on('identity', function () { setTimeout(function () { tick(); }, 1800); });
    }
  }

  async function getStatus() {
    var cfg = await getConfig();
    var meta = {};
    try { meta = (await store.kvGet('cloud_meta', {})) || {}; } catch (e) { meta = {}; }
    return { config: cfg, meta: meta || {}, settings: store.loadSettings(), checking: checking };
  }

  MF.cloud = {
    start: start,
    check: check,
    getConfig: getConfig,
    getStatus: getStatus,
    mergeUnitsPreserve: mergeUnitsPreserve,
    isChecking: function () { return checking; }
  };
})();

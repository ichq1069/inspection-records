/* 队员填报 · 云端自动更新：外网时定时检查 GitHub 仓库 JSON（表单 + 管理员公告），单向接收主程序推送 */
(function () {
  'use strict';
  var MF = window.MF = window.MF || {};
  var util = MF.util, store = MF.store, api = MF.api;
  var POLL_MS = 30000; /* raw 直连 / 已配置令牌的 GitHub API：约 30 秒检查一次 */
  var API_POLL_MS = 180000; /* 回退到 api.github.com 匿名拉取时降低频率，避免触发每小时 60 次限流 */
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
      savedTok = util.decodeCloudToken(localStorage.getItem('fill_import_token') || '');
    } catch (e) { savedUrl = ''; savedTok = ''; }
    var station = null;
    try { if (store.hasDb()) station = await store.kvGet('station', null); } catch (e2) { station = null; }
    var stUrl = (station && station.cloud_url) ? String(station.cloud_url).trim() : '';
    var defUrl = '', defTok = '';
    try { defUrl = String(window.XFDefaultCloudUrl || '').trim(); } catch (e3) { defUrl = ''; }
    try { defTok = String(window.XFDefaultCloudToken || '').trim(); } catch (e4) { defTok = ''; }
    var targetUrl = savedUrl || stUrl || defUrl || '';
    var useTok = savedTok || defTok || '';
    if (defTok) {
      /* APK 内置默认令牌：团队默认仓库（含本机旧令牌保存的同一地址）优先使用内置令牌，避免误填的旧令牌继续生效 */
      var isTeamUrl = !targetUrl || (!!defUrl && util.sameCloudTarget(targetUrl, defUrl)) || (!!stUrl && util.sameCloudTarget(targetUrl, stUrl));
      if (isTeamUrl) useTok = defTok;
    }
    return { url: targetUrl, token: useTok };
  }

  async function fetchOnce(url, headers, timeoutMs) {
    var ctrl = null;
    try { if (typeof AbortController === 'function') ctrl = new AbortController(); } catch (e0) { ctrl = null; }
    var timer = null;
    var opts = { headers: headers, cache: 'no-store' };
    if (ctrl) opts.signal = ctrl.signal;
    var guard = new Promise(function (_, reject) {
      timer = setTimeout(function () {
        try { if (ctrl) ctrl.abort(); } catch (e1) { /* 忽略 */ }
        reject(new Error('请求超时'));
      }, timeoutMs);
    });
    try {
      var resp = await Promise.race([fetch(url, opts), guard]);
      if (!resp.ok) {
        var msg = 'HTTP ' + resp.status;
        if (resp.status === 404) msg += '（云端 JSON 尚未生成，或地址 / 只读令牌有误）';
        else if (resp.status === 403 && url.indexOf('api.github.com') >= 0) msg += '（GitHub API 访问受限或匿名限流，请稍后重试或配置只读令牌）';
        throw new Error(msg);
      }
      return await resp.text();
    } finally {
      clearTimeout(timer);
    }
  }

  /* 拉取云端 JSON：优先直连 raw；raw 地址请求失败（部分网络屏蔽 raw.githubusercontent.com）时
     自动回退到 GitHub API contents（Accept: application/vnd.github.raw），返回 {text, transport}。 */
  async function fetchCloudText(url, token, preferApi) {
    var attempts = [];
    var isRaw = /^https?:\/\/raw\.githubusercontent\.com\//i.test(url);
    var apiUrl = isRaw ? toGithubApiUrl(url) : '';
    if (isRaw) {
      if (token) {
        attempts.push({ url: apiUrl, token: token, api: true });
      } else if (preferApi) {
        attempts.push({ url: apiUrl, token: '', api: true });
        attempts.push({ url: url, token: '', api: false });
      } else {
        attempts.push({ url: url, token: '', api: false });
        attempts.push({ url: apiUrl, token: '', api: true });
      }
    } else {
      attempts.push({ url: url, token: token || '', api: url.indexOf('api.github.com') >= 0 });
    }
    var lastErr = null;
    for (var i = 0; i < attempts.length; i++) {
      var a = attempts[i];
      var headers = {};
      if (a.token) headers['Authorization'] = 'Bearer ' + a.token;
      if (a.api) headers['Accept'] = 'application/vnd.github.raw';
      try {
        var txt = await fetchOnce(cacheBust(a.url), headers, a.api ? 15000 : 12000);
        return { text: txt, transport: a.api ? 'api' : 'direct' };
      } catch (e) {
        lastErr = e;
      }
    }
    throw lastErr || new Error('云端请求失败');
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
        license_code: (u.license_code !== undefined && u.license_code !== null && String(u.license_code)) ? String(u.license_code) : (old.license_code || ''),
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
    var todos = Array.isArray(bundle.todos) ? bundle.todos : null;
    var todoSig = todos ? todos.map(function (t) { return String(t.id) + '@' + String(t.updated_at || ''); }).sort().join('|') : 'none';
    return 'v3|' + String(bundle.exported_at || '') + '|' + forms + '|u' + ((bundle.units || []).length) + '|' + ann + '|t' + todoSig;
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
    /* 云端待办通知：按队员身份过滤（全部 / 指定队员），保留本机已完成的 done 状态，并提醒新待办 / 更新 */
    var todoCount = 0;
    var todoNoticeCount = 0;
    if (Array.isArray(bundle.todos)) {
      var ident = null;
      try { ident = store.pairedIdentity() || store.currentIdentity(); } catch (eId) { ident = null; }
      var mid = (ident && ident.member && ident.member.id !== null && ident.member.id !== undefined) ? String(ident.member.id) : '';
      var localTodos = [];
      try { localTodos = (await store.kvGet('todos', [])) || []; } catch (eT0) { localTodos = []; }
      if (!Array.isArray(localTodos)) localTodos = [];
      var localById = {};
      for (var lt = 0; lt < localTodos.length; lt++) {
        if (localTodos[lt] && localTodos[lt].id !== null && localTodos[lt].id !== undefined) localById[String(localTodos[lt].id)] = localTodos[lt];
      }
      var mergedTodos = [];
      for (var ti = 0; ti < bundle.todos.length; ti++) {
        var bt = bundle.todos[ti];
        if (!bt || bt.id === null || bt.id === undefined) continue;
        var bIds = Array.isArray(bt.member_ids) ? bt.member_ids : [];
        var allM = (bt.all_members === undefined || bt.all_members === null) ? (bIds.length === 0) : !!bt.all_members;
        if (!allM) {
          if (!mid) continue;
          var hitM = false;
          for (var bi = 0; bi < bIds.length; bi++) {
            if (String(bIds[bi]) === mid) { hitM = true; break; }
          }
          if (!hitM) continue;
        }
        var prev = localById[String(bt.id)] || null;
        var rec = {
          id: bt.id,
          title: bt.title || '待办事项',
          content: bt.content || '',
          due_at: bt.due_at || '',
          member_ids: bIds,
          all_members: allM,
          enabled: true,
          created_at: (prev && prev.created_at) || bt.updated_at || now,
          updated_at: bt.updated_at || '',
          done: !!(prev && prev.done),
          done_at: (prev && prev.done_at) || '',
          done_pending: !!(prev && prev.done_pending)
        };
        mergedTodos.push(rec);
        var same = prev && String(prev.updated_at || '') === String(bt.updated_at || '') && String(prev.title || '') === String(rec.title) && String(prev.content || '') === String(rec.content) && String(prev.due_at || '') === String(rec.due_at);
        /* 已完成的待办不再生成新待办 / 更新通知，也不弹窗或发系统推送 */
        if (!same && !rec.done) {
          todoNoticeCount++;
          notices.push({
            type: 'todo',
            key: 'cloudtodo:' + bt.id + ':' + (bt.updated_at || ''),
            title: (prev ? '待办已更新：' : '新待办：') + rec.title,
            body: (rec.content || '') + (rec.due_at ? ((rec.content ? '\n' : '') + '截止日期：' + rec.due_at) : ''),
            todo_id: bt.id,
            created_at: bt.updated_at || now
          });
        }
      }
      /* 本机还有未发送的完成回执，但云端 bundle 暂未包含该待办（如主程序尚未重新推送）：保留本地记录，等待同步补发 */
      for (var lpi = 0; lpi < localTodos.length; lpi++) {
        var ltIt = localTodos[lpi];
        if (!ltIt || !ltIt.done_pending || ltIt.id === null || ltIt.id === undefined) continue;
        var lExist = false;
        for (var mm = 0; mm < mergedTodos.length; mm++) {
          if (mergedTodos[mm] && String(mergedTodos[mm].id) === String(ltIt.id)) { lExist = true; break; }
        }
        if (!lExist) mergedTodos.push(Object.assign({}, ltIt));
      }
      try {
        var beforeSig = localTodos.map(function (t) { return String(t && t.id) + '@' + String((t && t.updated_at) || '') + '@' + (t && t.done ? 1 : 0) + '@' + (t && t.done_pending ? 1 : 0); }).sort().join('|');
        var afterSig = mergedTodos.map(function (t) { return String(t.id) + '@' + String(t.updated_at || '') + '@' + (t.done ? 1 : 0) + '@' + (t.done_pending ? 1 : 0); }).sort().join('|');
        if (beforeSig !== afterSig) {
          await store.kvSet('todos', mergedTodos);
          try { MF.bus.emit('todos', mergedTodos); } catch (eTb) { /* 忽略 */ }
        }
      } catch (eTs) { /* 忽略 */ }
      try { if (MF.notices && MF.notices.markDoneTodoRead) await MF.notices.markDoneTodoRead(); } catch (eTmr) { /* 忽略 */ }
      todoCount = mergedTodos.length;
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
    return { imported: imported, latest: latest, units: unitCount, todos: todoCount, todo_notices: todoNoticeCount, announcement: annNotice, notices: notices.length };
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
      var fetched = await fetchCloudText(cfg.url, cfg.token, !!(meta && meta.transport === 'api'));
      meta.transport = fetched.transport;
      meta.auth = !!cfg.token;
      var res = MF.importer.parseAnyText(fetched.text, 'link');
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
      meta.todos = applied.todos || 0;
      meta.last_changed_at = now;
      try { await store.kvSet('cloud_meta', meta); } catch (eM3) { /* 忽略 */ }
      try { MF.bus.emit('cloud:update', applied); } catch (eB) { /* 忽略 */ }
      return { ok: true, changed: true, applied: applied, meta: meta };
    } catch (e) {
      meta.checked_at = now;
      meta.error = util.errMsg(e);
      meta.url = cfg.url;
      meta.auth = !!cfg.token;
      try { await store.kvSet('cloud_meta', meta); } catch (eM4) { /* 忽略 */ }
      return { ok: false, error: util.errMsg(e), meta: meta };
    } finally {
      checking = false;
    }
  }

  async function tick(force) {
    try {
      if (checking) return;
      var settings = store.loadSettings();
      if (!settings.cloud_auto) return;
      if (!store.hasDb()) return;
      var ident = store.pairedIdentity();
      if (!ident) return;
      var meta = {};
      try { meta = (await store.kvGet('cloud_meta', {})) || {}; } catch (eM) { meta = {}; }
      var cfg = await getConfig();
      /* 匿名 GitHub API 仍有每小时 60 次限制，保留较长间隔；raw 直连或带令牌 API 按 30 秒 */
      var interval = (meta && meta.transport === 'api' && !cfg.token) ? API_POLL_MS : POLL_MS;
      if (!force && lastTickTs && (Date.now() - lastTickTs) < interval - 2000) return;
      await check(false);
    } catch (e) { /* 静默：状态记录在 cloud_meta */ }
  }

  function start() {
    if (started) return;
    started = true;
    setTimeout(function () { tick(true); }, 5000);
    timer = setInterval(function () { tick(false); }, POLL_MS);
    try {
      document.addEventListener('visibilitychange', function () {
        if (document.hidden) return;
        if (Date.now() - lastTickTs < 15000) return;
        tick(true);
      });
    } catch (e) { /* 忽略 */ }
    if (MF.bus) {
      MF.bus.on('identity', function () { setTimeout(function () { tick(true); }, 1800); });
    }
  }

  /* 网络恢复（连上 WiFi）时由 presence 调用：立即检查一次云端更新 */
  function onNetwork() {
    try { tick(true); } catch (e) { /* 忽略 */ }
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
    onNetwork: onNetwork,
    isChecking: function () { return checking; }
  };
})();

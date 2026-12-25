/* 队员填报 · 在线心跳、主程序拉取请求（需同意）、队站连接信息缓存与 APK 更新提示 */
(function () {
  'use strict';
  var MF = window.MF = window.MF || {};
  var api = MF.api, store = MF.store, ui = MF.ui;
  var HEARTBEAT_MS = 10000;
  var started = false, timer = null, beating = false, beatQueued = false, prompting = false, lastPromptId = 0;

  function isApk() {
    try { return !!(window.XFNative && typeof window.XFNative.scanPair === 'function'); } catch (e) { return false; }
  }
  function hasNativeInstall() {
    try { return !!(window.XFNative && typeof window.XFNative.installUpdate === 'function'); } catch (e) { return false; }
  }
  function isApkFileUrl(u) {
    return /\.apk(\?|#|$)/i.test(String(u || ''));
  }
  function absoluteUpdateUrl(serverUrl, raw) {
    var s = String(raw || '/fill/app.apk');
    if (/^https?:\/\//i.test(s)) return s;
    var base = String(serverUrl || '').replace(/\/+$/, '');
    if (s.charAt(0) !== '/') s = '/' + s;
    return base + s;
  }
  /* APK 原生下载安装的进度 / 结果回调（由 MainActivity 通过 evaluateJavascript 调用） */
  window.XFUpdateEvent = function (ev) {
    try {
      var phase = ev && ev.phase ? String(ev.phase) : '';
      var msg = ev && ev.message ? String(ev.message) : '';
      if (phase === 'start') ui.toast('开始下载更新…', 'info');
      else if (phase === 'done') ui.toast('更新下载完成，正在打开安装…', 'ok');
      else if (phase === 'permission') ui.toast(msg || '请在系统设置中允许「队员填报」安装未知应用，返回后自动安装', 'info');
      else if (phase === 'error') {
        ui.toast('更新失败：' + (msg || '未知错误'), 'err');
        setTimeout(function () { updatePrompted = ''; }, 60000); /* 1 分钟后允许再次提示更新 */
      }
    } catch (e0) { /* 忽略 */ }
  };
  function platform() { return isApk() ? 'apk' : 'web'; }
  function deviceName() {
    try { return String(navigator.userAgent || 'Web').slice(0, 60); } catch (e) { return 'Web'; }
  }

  /* 当前设备是否已无网络：Web 用 navigator.onLine，APK 再问一次原生 ConnectivityManager */
  function isNetworkOffline() {
    try { if (navigator.onLine === false) return true; } catch (e0) { /* 忽略 */ }
    try {
      if (window.XFNative && typeof window.XFNative.isNetworkOnline === 'function') {
        if (window.XFNative.isNetworkOnline() === false) return true;
      }
    } catch (e1) { /* 忽略 */ }
    return false;
  }
  function setConn(conn) {
    try { if (MF.app && MF.app.setConn) MF.app.setConn(conn); } catch (e) { /* 忽略 */ }
  }

  /* 网络状态变化（浏览器 online/offline 事件、APK 原生 NetworkCallback 回调）：
     - 断网：立即显示离线；
     - 恢复联网：立即显示「检测中」并马上心跳检查；队站可达则在线并按需触发自动同步，不可达则回到离线。 */
  function onNetworkChange(online) {
    try {
      var ident = store.pairedIdentity ? store.pairedIdentity() : null;
      if (!ident) { setConn('unpaired'); return; }
      if (!online) { setConn('offline'); return; }
      setConn('checking');
      setTimeout(function () {
        beat(true);
        try {
          var settings = store.loadSettings();
          if (settings.auto_sync && MF.sync && !MF.sync.isRunning()) {
            MF.sync.run({ manual: false }).catch(function () { /* 忽略 */ });
          }
        } catch (e1) { /* 忽略 */ }
        try { if (MF.cloud && MF.cloud.onNetwork) MF.cloud.onNetwork(); } catch (e2) { /* 忽略 */ }
      }, 30);
    } catch (e) { /* 忽略 */ }
  }
  /* APK 原生网络回调：MainActivity 通过 evaluateJavascript 调用 window.XFNetEvent(true/false) */
  window.XFNetEvent = function (online) { onNetworkChange(!!online); };

  async function pendingCount() {
    try {
      if (!store.hasDb || !store.hasDb()) return 0;
      var list = await store.getAll('outbox');
      var n = 0;
      for (var i = 0; i < (list || []).length; i++) {
        var st = list[i] && list[i].status;
        if (st !== 'uploading' && st !== 'ignored') n++;
      }
      return n;
    } catch (e) { return 0; }
  }
  async function saveStation(st) {
    try {
      if (!st || !store.hasDb || !store.hasDb()) return;
      var info = {
        name: st.name ? String(st.name) : '',
        urls: Array.isArray(st.urls) ? st.urls.slice(0, 6).map(function (x) { return String(x); }) : [],
        port: Number(st.port) || 0,
        version: st.version ? String(st.version) : '',
        cloud_url: st.cloud_url ? String(st.cloud_url) : '',
        cloud_api_url: st.cloud_api_url ? String(st.cloud_api_url) : '',
        cloud_has_token: !!st.cloud_has_token,
        updated_at: new Date().toISOString()
      };
      await store.kvSet('station', info);
    } catch (e) { /* 忽略 */ }
  }
  var updatePrompted = '';
  async function maybePromptUpdate(up, ident) {
    if (!up || !ident) return;
    var cur = Number(window.XFNativeVersionCode || 0);
    if (!cur) return; /* 仅 APK 内提示（网页版无需安装更新） */
    var vc = Number(up.versionCode || 0);
    if (vc <= cur) return;
    if (updatePrompted === String(vc)) return;
    updatePrompted = String(vc);
    try {
      var url = absoluteUpdateUrl(ident.server_url, up.url || '/fill/app.apk');
      var apkDirect = isApkFileUrl(url);
      var nativeOk = apkDirect && hasNativeInstall();
      var how = nativeOk
        ? '将直接在应用内下载并打开安装（同签名覆盖安装，本地数据会保留）'
        : (apkDirect ? '将下载安装包并打开安装（使用同一签名，本地数据会保留）' : '将打开浏览器前往下载页获取新版本');
      var msg = '发现「队员填报」新版本 ' + (up.versionName || ('v' + vc)) + '（当前版本 ' + (window.XFAppVersion || ('v' + cur)) + '）。\n\n' +
        (up.notes ? up.notes + '\n\n' : '') + how + '\n\n是否立即更新？';
      var ok = window.confirm(msg);
      if (!ok) return;
      if (nativeOk) {
        try {
          window.XFNative.installUpdate(url);
          return;
        } catch (eNative) {
          /* 原生接口调用失败则回退到浏览器 */
        }
      }
      window.location.href = url;
    } catch (e2) { /* 忽略 */ }
  }
  async function beat(force) {
    if (beating) {
      if (force) beatQueued = true;
      return; /* 后台也继续心跳，便于及时收到退回 / 待办提醒与系统通知 */
    }
    var ident = null;
    try { ident = store.currentIdentity(); } catch (e) { ident = null; }
    if (!ident || !ident.token) {
      if (ident === null) setConn('unpaired');
      return;
    }
    if (!store.hasDb || !store.hasDb()) return;
    /* 已知无网络（WiFi 已关闭 / 飞行模式）：不再发请求，立即显示离线 */
    if (isNetworkOffline()) {
      setConn('offline');
      return;
    }
    beating = true;
    try {
      var pending = await pendingCount();
      var resp = await api.heartbeat(ident.server_url, ident.token, { pending: pending, platform: platform(), device_name: deviceName() });
      setConn('online');
      /* 本地已完成但尚未回执的待办：借心跳成功顺带发送回执 */
      if (MF.sync && MF.sync.flushTodoReceipts) {
        try { MF.sync.flushTodoReceipts(ident).catch(function () { /* 忽略 */ }); } catch (eFl) { /* 忽略 */ }
      }
      if (resp && resp.station) await saveStation(resp.station);
      if (resp && resp.update) await maybePromptUpdate(resp.update, ident);
      if (resp && resp.pull_request) await handlePull(resp.pull_request, pending);
      /* 管理员退回未送达：立即触发一次同步把退回记录拉入待同步并弹窗 / 系统通知 */
      if (resp && Number(resp.returns_unseen || 0) > 0 && MF.sync && !MF.sync.isRunning()) {
        setTimeout(function () { MF.sync.run({ manual: false }).catch(function () { /* 忽略 */ }); }, 30);
      }
      /* 表单有推送 / 更新 / 分配变化：立即触发同步拉取表单并弹窗 / 系统通知提醒 */
      if (resp && typeof resp.forms_ver === 'string' && resp.forms_ver) {
        var localFormsVer = '';
        try { localFormsVer = String(await store.kvGet('forms_ver', '') || ''); } catch (eFv) { localFormsVer = ''; }
        if (localFormsVer !== String(resp.forms_ver || '')) {
          setTimeout(function () {
            try {
              if (MF.sync && !MF.sync.isRunning()) MF.sync.run({ manual: false }).catch(function () { /* 忽略 */ });
            } catch (eFs) { /* 忽略 */ }
          }, 60);
        }
      }
      /* 待办事项有变化：拉取待办并提醒 */
      if (resp && typeof resp.todos_ver === 'string') {
        var localTodoVer = '';
        try { localTodoVer = String(await store.kvGet('todos_ver', '') || ''); } catch (eTv) { localTodoVer = ''; }
        if (localTodoVer !== String(resp.todos_ver || '')) {
          var tIdent = ident;
          setTimeout(function () {
            try {
              if (!MF.sync || !MF.sync.syncTodos || !tIdent || !tIdent.token) return;
              var tBase = tIdent.server_url ? String(tIdent.server_url).replace(/\/+$/, '') : String(MF.api.defaultServerUrl() || '').replace(/\/+$/, '');
              MF.sync.syncTodos(tIdent, tBase, tIdent.token, { popup: true, system: true }).catch(function () { /* 忽略 */ });
            } catch (eTs) { /* 忽略 */ }
          }, 30);
        }
      }
    } catch (e2) {
      var st = e2 && e2.status ? e2.status : 0;
      var code = e2 && e2.code ? String(e2.code) : '';
      if (st === 0 || code === 'NETWORK' || code === 'TIMEOUT' || code === 'ABORTED') {
        setConn('offline'); /* 请求失败 / 超时：立即显示离线，等待下次心跳或网络恢复 */
      }
    } finally {
      beating = false;
      if (beatQueued) {
        beatQueued = false;
        setTimeout(function () { beat(false); }, 30);
      }
    }
  }
  async function handlePull(req, pendingNow) {
    var rid = req && req.id;
    if (!rid || prompting || rid === lastPromptId) return;
    var ident = null;
    try { ident = store.currentIdentity(); } catch (e) { ident = null; }
    if (!ident || !ident.token) return;
    prompting = true;
    lastPromptId = rid;
    try {
      var pending = await pendingCount();
      var msg = '主程序请求拉取你本机的待同步数据。\n\n待同步记录：' + pending + ' 条\n\n同意后立即上传到主程序（只上传待同步记录，不读取草稿和已同步记录）。\n是否同意？';
      var ok = false;
      try { ok = window.confirm(msg); } catch (e2) { ok = false; }
      if (!ok) {
        try { await api.pullRespond(ident.server_url, ident.token, { id: rid, action: 'reject' }); } catch (e3) { /* 忽略 */ }
        ui.toast('已拒绝主程序的拉取请求', 'info');
        return;
      }
      try { await api.pullRespond(ident.server_url, ident.token, { id: rid, action: 'accept' }); } catch (e4) { /* 忽略 */ }
      var before = pending;
      try { await MF.sync.run({ manual: true }); } catch (e5) { /* 同步失败时按已上传数计算 */ }
      var after = await pendingCount();
      var uploaded = Math.max(0, before - after);
      try { await api.pullRespond(ident.server_url, ident.token, { id: rid, action: 'done', uploaded: uploaded }); } catch (e6) { /* 忽略 */ }
      ui.toast('已同意主程序拉取：上传 ' + uploaded + ' 条', 'ok');
    } finally {
      prompting = false;
    }
  }
  function start() {
    if (started) return;
    started = true;
    /* 浏览器 / WebView 网络状态事件 */
    try {
      window.addEventListener('online', function () { onNetworkChange(true); });
      window.addEventListener('offline', function () { onNetworkChange(false); });
    } catch (eNet) { /* 忽略 */ }
    if (isNetworkOffline()) {
      var ident0 = store.pairedIdentity ? store.pairedIdentity() : null;
      setConn(ident0 ? 'offline' : 'unpaired');
    }
    setTimeout(function () { beat(false); }, 60);
    timer = setInterval(function () { beat(false); }, HEARTBEAT_MS);
    document.addEventListener('visibilitychange', function () {
      if (document.hidden) return;
      if (isNetworkOffline()) {
        var ident1 = store.pairedIdentity ? store.pairedIdentity() : null;
        setConn(ident1 ? 'offline' : 'unpaired');
        return;
      }
      beat(true);
    });
    if (MF.bus) {
      MF.bus.on('sync:end', function () { setTimeout(function () { beat(false); }, 250); });
      MF.bus.on('identity', function () { lastPromptId = 0; setTimeout(function () { beat(false); }, 250); });
    }
  }
  MF.presence = { start: start, beat: beat, isNetworkOffline: isNetworkOffline, onNetworkChange: onNetworkChange };
})();

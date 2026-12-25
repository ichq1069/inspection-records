/* 队员填报 · 在线心跳、主程序拉取请求（需同意）、队站连接信息缓存与 APK 更新提示 */
(function () {
  'use strict';
  var MF = window.MF = window.MF || {};
  var api = MF.api, store = MF.store, ui = MF.ui;
  var HEARTBEAT_MS = 10000;
  var started = false, timer = null, beating = false, prompting = false, lastPromptId = 0;

  function isApk() {
    try { return !!(window.XFNative && typeof window.XFNative.scanPair === 'function'); } catch (e) { return false; }
  }
  function platform() { return isApk() ? 'apk' : 'web'; }
  function deviceName() {
    try { return String(navigator.userAgent || 'Web').slice(0, 60); } catch (e) { return 'Web'; }
  }
  async function pendingCount() {
    try {
      if (!store.hasDb || !store.hasDb()) return 0;
      var list = await store.getAll('outbox');
      var n = 0;
      for (var i = 0; i < (list || []).length; i++) {
        var st = list[i] && list[i].status;
        if (st !== 'uploading') n++;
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
      var msg = '发现「队员填报」新版本 ' + (up.versionName || ('v' + vc)) + '（当前版本 ' + (window.XFAppVersion || ('v' + cur)) + '）。\n\n' +
        (up.notes ? up.notes + '\n\n' : '') + '是否下载安装新版本？（下载完成后在浏览器里安装；使用同一签名，本地数据会保留）';
      var ok = window.confirm(msg);
      if (!ok) return;
      var url = String(ident.server_url || '').replace(/\/+$/, '') + (up.url || '/fill/app.apk');
      window.location.href = url;
    } catch (e2) { /* 忽略 */ }
  }
  async function beat() {
    if (document.hidden || beating) return;
    var ident = null;
    try { ident = store.currentIdentity(); } catch (e) { ident = null; }
    if (!ident || !ident.token) return;
    if (!store.hasDb || !store.hasDb()) return;
    beating = true;
    try {
      var pending = await pendingCount();
      var resp = await api.heartbeat(ident.server_url, ident.token, { pending: pending, platform: platform(), device_name: deviceName() });
      if (resp && resp.station) await saveStation(resp.station);
      if (resp && resp.update) await maybePromptUpdate(resp.update, ident);
      if (resp && resp.pull_request) await handlePull(resp.pull_request, pending);
    } catch (e2) {
      /* 离线 / 401 / 同步被关闭等静默，由同步流程处理错误提示 */
    } finally {
      beating = false;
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
    setTimeout(function () { beat(); }, 60);
    timer = setInterval(function () { beat(); }, HEARTBEAT_MS);
    document.addEventListener('visibilitychange', function () { if (!document.hidden) beat(); });
    if (MF.bus) {
      MF.bus.on('sync:end', function () { setTimeout(function () { beat(); }, 250); });
      MF.bus.on('identity', function () { lastPromptId = 0; setTimeout(function () { beat(); }, 250); });
    }
  }
  MF.presence = { start: start, beat: beat };
})();

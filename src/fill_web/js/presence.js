/* 队员填报 · 在线心跳与主程序拉取请求（必须队员在本机点击同意后才上传） */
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
      if (resp && resp.pull_request) await handlePull(resp.pull_request, pending);
    } catch (e2) {
      /* 离线 / 401 等静默，由同步流程处理错误提示 */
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

/* 队员填报 · 应用外壳：hash 路由、顶栏、底部导航、状态与初始化 */
(function () {
  'use strict';
  var MF = window.MF = window.MF || {};
  var util = MF.util;
  var store = MF.store;
  var ui = MF.ui;
  var h = util.el;

  var state = {
    route: { name: 'home', params: {} },
    conn: 'unpaired',
    syncing: false,
    syncProgress: null,
    renderSeq: 0,
    pendingShareImport: null,
    settingsInputs: { serverUrl: '', pairCode: '' }
  };
  MF.state = state;

  function $(id) { return document.getElementById(id); }

  function parseHash() {
    var raw = window.location.hash || '';
    if (raw.charAt(0) === '#') raw = raw.slice(1);
    if (raw.charAt(0) === '/') raw = raw.slice(1);
    var q = raw.indexOf('?');
    var path = q >= 0 ? raw.slice(0, q) : raw;
    var query = q >= 0 ? raw.slice(q + 1) : '';
    var params = {};
    if (query) {
      var parts = query.split('&');
      for (var i = 0; i < parts.length; i++) {
        if (!parts[i]) continue;
        var eq = parts[i].indexOf('=');
        var k = eq >= 0 ? parts[i].slice(0, eq) : parts[i];
        var v = eq >= 0 ? parts[i].slice(eq + 1) : '';
        try {
          params[decodeURIComponent(k.replace(/\+/g, ' '))] = decodeURIComponent(v.replace(/\+/g, ' '));
        } catch (e) {
          params[k] = v;
        }
      }
    }
    var name = path || 'home';
    if (['home', 'fill', 'outbox', 'synced', 'records', 'search', 'detail', 'import', 'settings', 'messages', 'units'].indexOf(name) < 0) name = 'home';
    return { name: name, params: params };
  }

  function paintTopbar() {
    var dot = $('connDot');
    var text = $('connText');
    var mem = $('memberChip');
    if (!dot || !text || !mem) return;
    var ident = store.pairedIdentity();
    var conn = state.conn;
    if (!ident) conn = 'unpaired';
    var map = {
      online: ['conn-ok', '已连接队站'],
      offline: ['conn-off', '离线'],
      checking: ['conn-wait', '检测中'],
      unpaired: ['conn-none', '未配对']
    };
    var item = map[conn] || map.unpaired;
    dot.className = 'conn-dot ' + item[0];
    text.textContent = item[1];
    mem.textContent = ident ? ((ident.member && ident.member.name) ? ident.member.name : '队员') : '未配对';
    mem.className = 'member-chip' + (ident ? '' : ' is-none');
  }

  var ROUTE_TITLES = {
    home: '队员填报', records: '我的记录', outbox: '我的记录', synced: '我的记录', search: '搜索',
    import: '导入表单', settings: '设置', units: '单位库', detail: '记录详情', fill: '填写表单', messages: '待办与消息'
  };

  function paintTitle(name) {
    var title = ROUTE_TITLES[name] || '队员填报';
    var el = $('tbTitle');
    if (el) el.textContent = title;
    try { document.title = (name === 'home' ? '队员填报' : (title + ' · 队员填报')); } catch (e) { /* 忽略 */ }
  }

  function paintNav(name) {
    var active = name;
    if (name === 'detail' || name === 'outbox' || name === 'synced') active = 'records';
    else if (name === 'fill' || name === 'messages' || name === 'import' || name === 'settings' || name === 'units') active = 'home';
    var tabs = document.querySelectorAll('#tabbar .tab');
    for (var i = 0; i < tabs.length; i++) {
      var n = tabs[i].getAttribute('data-nav');
      if (n === active) tabs[i].classList.add('on');
      else tabs[i].classList.remove('on');
    }
  }

  function setConn(conn) {
    state.conn = conn || 'unpaired';
    paintTopbar();
  }

  async function refreshBadge() {
    var badge = $('tabBadge');
    if (!badge) return;
    var n = 0;
    try {
      if (store.hasDb()) {
        var list = await store.getAll('outbox');
        for (var i = 0; i < (list || []).length; i++) {
          if (list[i] && list[i].status !== 'ignored') n++;
        }
      }
    } catch (e) {
      n = 0;
    }
    if (n > 0) {
      badge.textContent = n > 99 ? '99+' : String(n);
      badge.classList.remove('hidden');
    } else {
      badge.textContent = '0';
      badge.classList.add('hidden');
    }
  }

  async function refreshMsgBadge() {
    var badge = $('msgBadge');
    if (!badge) return;
    var n = 0;
    try {
      if (store.hasDb() && MF.notices) n = await MF.notices.badgeCount();
    } catch (e) {
      n = 0;
    }
    if (n > 0) {
      badge.textContent = n > 99 ? '99+' : String(n);
      badge.classList.remove('hidden');
    } else {
      badge.textContent = '0';
      badge.classList.add('hidden');
    }
  }

  function renderRoute() {
    var seq = ++state.renderSeq;
    var r = state.route;
    document.body.className = 'route-' + r.name;
    var back = $('btnBack');
    if (back) {
      if (r.name === 'fill' || r.name === 'detail' || r.name === 'messages' || r.name === 'import' || r.name === 'settings' || r.name === 'units') back.classList.remove('hidden');
      else back.classList.add('hidden');
    }
    var gear = $('btnSettings');
    if (gear) {
      if (r.name === 'settings' || r.name === 'fill' || r.name === 'detail') gear.classList.add('hidden');
      else gear.classList.remove('hidden');
    }
    paintTopbar();
    paintNav(r.name);
    paintTitle(r.name);
    var view = $('view');
    if (!view) return;
    view.textContent = '';
    try { window.scrollTo(0, 0); } catch (e) { /* 忽略 */ }
    function showError(err) {
      if (state.renderSeq !== seq) return;
      view.textContent = '';
      var p = h('div', 'page');
      p.appendChild(ui.errorBox('页面渲染失败：' + util.errMsg(err), '重试', function () { renderRoute(); }));
      view.appendChild(p);
    }
    try {
      var ret = null;
      if (r.name === 'fill') ret = MF.fill.render(view, r.params, seq);
      else if (typeof MF.views[r.name] === 'function') ret = MF.views[r.name](view, r.params, seq);
      else ret = MF.views.home(view, r.params, seq);
      if (ret && typeof ret.catch === 'function') ret.catch(showError);
    } catch (e2) {
      showError(e2);
    }
  }

  function navigate(hash) {
    if (!hash) return;
    if (window.location.hash === hash) {
      var go = function () {
        state.route = parseHash();
        renderRoute();
      };
      if (state.route.name === 'fill') {
        MF.fill.onLeave().catch(function () {}).then(go);
      } else {
        go();
      }
      return;
    }
    window.location.hash = hash;
  }

  function rerender() {
    renderRoute();
  }

  var navSeq = 0;
  async function handleRouteChange() {
    var my = ++navSeq;
    var next = parseHash();
    var prev = state.route;
    if (prev && prev.name === 'fill') {
      try { await MF.fill.onLeave(); } catch (e) { /* 忽略 */ }
      if (my !== navSeq) return;
    }
    state.route = next;
    renderRoute();
  }

  function onBack() {
    var r = state.route;
    if (r.name === 'detail') {
      navigate('#/records?tab=synced');
      return;
    }
    if (r.name === 'messages' || r.name === 'import' || r.name === 'settings' || r.name === 'units') {
      navigate('#/home');
      return;
    }
    if (r.name === 'fill') {
      var target = '#/home';
      try { if (MF.fill && MF.fill.backTarget) target = MF.fill.backTarget(); } catch (e) { /* 忽略 */ }
      navigate(target);
    }
  }

  async function openCurrentDb() {
    var ident = store.currentIdentity();
    if (!ident) {
      store.closeDb();
      return false;
    }
    try {
      await store.openDb(ident.server_url, ident.member.id);
      await store.resetUploading();
      var dev = '';
      try { dev = await store.kvGet('device_name', ''); } catch (e) { dev = ''; }
      if (!dev) {
        try { await store.kvSet('device_name', (navigator.userAgent || 'Web').slice(0, 60)); } catch (e2) { /* 忽略 */ }
      }
      return true;
    } catch (e3) {
      ui.toast('打开本地数据失败：' + util.errMsg(e3), 'err');
      return false;
    }
  }

  function startSync() {
    if (MF.sync.isRunning()) return;
    var cur = store.currentIdentity();
    if (!cur || !cur.token) {
      ui.toast(cur ? '配对已失效，请在设置中重新输入配对码' : '尚未配对，请先在设置中输入主程序地址和配对码', 'info');
      navigate('#/settings');
      return;
    }
    MF.sync.run({ manual: true }).catch(function () {});
  }

  /* ---------------- 分享 / 其他应用打开 JSON 文件 ---------------- */
  async function importSharedUnits(units, fileName) {
    var now = util.isoWithOffset(new Date());
    var n = 0;
    for (var i = 0; i < units.length; i++) {
      var u = units[i];
      if (!u || typeof u !== 'object') continue;
      var nm = util.trim(u.name != null ? String(u.name) : '');
      if (!nm || nm.length > 60) continue;
      var existing = null;
      try { existing = await store.get('units', nm); } catch (e0) { existing = null; }
      var rec = {
        name: nm,
        id: (existing && existing.id !== undefined && existing.id !== null) ? existing.id : ((u.id !== undefined && u.id !== null) ? u.id : null),
        address: (existing && existing.address) ? String(existing.address) : String(u.address || ''),
        contact: (existing && existing.contact) ? String(existing.contact) : String(u.contact || ''),
        phone: (existing && existing.phone) ? String(existing.phone) : String(u.phone || ''),
        license_code: (existing && existing.license_code) ? String(existing.license_code) : String(u.license_code || ''),
        note: (existing && existing.note) ? String(existing.note) : String(u.note || ''),
        local: existing ? !!existing.local : true,
        updated_at: now
      };
      await store.put('units', rec);
      n++;
    }
    if (n) {
      try {
        if (MF.sync && store.pairedIdentity && store.pairedIdentity()) {
          setTimeout(function () {
            try { if (!MF.sync.isRunning()) MF.sync.run({ manual: false }).catch(function () { /* 忽略 */ }); } catch (eS) { /* 忽略 */ }
          }, 150);
        }
      } catch (eS0) { /* 忽略 */ }
    }
    return n;
  }

  function handleSharedImport(rawText, fileName) {
    var text = String(rawText == null ? '' : rawText);
    var name = String(fileName || '分享的文件.json');
    if (!util.trim(text)) { ui.toast('分享的文件内容为空', 'err'); return false; }
    if (!store.hasDb()) { ui.toast('请先配对后再导入数据', 'info'); navigate('#/settings'); return false; }
    var parsed = null;
    try { parsed = JSON.parse(util.trim(text).replace(/^\ufeff/, '')); } catch (e1) { parsed = null; }
    if (parsed && typeof parsed === 'object' && parsed.format === 'xf-units' && Array.isArray(parsed.units)) {
      var cnt = parsed.units.length;
      var okU = false;
      try {
        okU = window.confirm('收到分享的单位名录「' + name + '」（' + cnt + ' 家单位）。\n\n是否导入到本机单位库？导入后会随同步提交到主程序单位库。');
      } catch (e2) { okU = false; }
      if (!okU) return false;
      (async function () {
        try {
          var added = await importSharedUnits(parsed.units, name);
          ui.toast('已导入 ' + added + ' 家单位到本机单位库', 'ok', 3200);
          if (state.route.name === 'units') renderRoute(); else navigate('#/units');
        } catch (e3) {
          ui.toast('导入单位名录失败：' + util.errMsg(e3), 'err');
        }
      })();
      return true;
    }
    var res = MF.importer.parseAnyText(text, 'file');
    if (!res || !res.ok) {
      ui.toast('分享的文件无法识别为可导入的表单数据' + (res && res.message ? ('：' + res.message) : ''), 'err', 3800);
      return false;
    }
    var desc = res.bundle
      ? ('云端表单包（' + ((res.bundle.plans || []).length) + ' 个表单）')
      : ('表单「' + (res.plan.form.name || '未命名表单') + '」v' + (res.plan.form.version || 1));
    var ok = false;
    try {
      ok = window.confirm('收到分享的文件「' + name + '」\n识别为：' + desc + '\n\n是否进入「导入表单」并导入数据？');
    } catch (e4) { ok = false; }
    if (!ok) return false;
    state.pendingShareImport = { text: text, name: name };
    if (state.route.name === 'import') renderRoute(); else navigate('#/import');
    return true;
  }

  function checkSharedJson() {
    try {
      if (!window.XFNative || typeof window.XFNative.consumeSharedJson !== 'function') return false;
      var raw = window.XFNative.consumeSharedJson();
      if (!raw) return false;
      var obj = null;
      try { obj = JSON.parse(String(raw)); } catch (e0) { return false; }
      if (!obj || !obj.text) return false;
      return handleSharedImport(obj.text, obj.name || '分享的文件.json');
    } catch (e) { return false; }
  }
  try {
    window.XFShareEvent = function () {
      try { checkSharedJson(); } catch (e1) { /* 忽略 */ }
    };
  } catch (e2) { /* 忽略 */ }

  function applyProgress(p) {
    if (!p) return;
    var nodes = document.querySelectorAll('.js-sync-progress');
    var txt = '同步中：第 ' + p.current + ' / ' + p.total + ' 条';
    for (var i = 0; i < nodes.length; i++) nodes[i].textContent = txt;
  }

  function bindEvents() {
    var back = $('btnBack');
    if (back) back.addEventListener('click', onBack);
    var msgBtn = $('btnMsg');
    if (msgBtn) msgBtn.addEventListener('click', function () { navigate('#/messages'); });
    var gearBtn = $('btnSettings');
    if (gearBtn) gearBtn.addEventListener('click', function () { navigate('#/settings'); });
    var tabs = document.querySelectorAll('#tabbar .tab');
    for (var i = 0; i < tabs.length; i++) {
      (function (tab) {
        tab.addEventListener('click', function () {
          var n = tab.getAttribute('data-nav');
          if (n) navigate('#/' + n);
        });
      })(tabs[i]);
    }
    window.addEventListener('hashchange', function () { handleRouteChange(); });

    MF.bus.on('sync:start', function () {
      state.syncing = true;
      state.syncProgress = null;
      if (state.route.name === 'home' || state.route.name === 'outbox' || state.route.name === 'synced' || state.route.name === 'records') {
        renderRoute();
      }
    });
    MF.bus.on('sync:progress', function (p) {
      state.syncProgress = p;
      if (state.route.name === 'outbox' || state.route.name === 'records') applyProgress(p);
    });
    MF.bus.on('sync:end', function () {
      state.syncing = false;
      state.syncProgress = null;
      if (state.route.name === 'home' || state.route.name === 'outbox' || state.route.name === 'synced' || state.route.name === 'records' || state.route.name === 'search' || state.route.name === 'units') {
        renderRoute();
      }
      refreshBadge();
      refreshMsgBadge();
    });
    MF.bus.on('notices', function () { refreshMsgBadge(); });
    MF.bus.on('todos', function () { refreshMsgBadge(); });
    MF.bus.on('cloud:update', function () {
      try { refreshBadge(); refreshMsgBadge(); } catch (eCb) { /* 忽略 */ }
      if (['home', 'records', 'messages', 'import', 'search', 'units'].indexOf(state.route.name) >= 0) renderRoute();
    });
    MF.bus.on('identity', function () { paintTopbar(); refreshMsgBadge(); });
  }

  async function init() {
    if (!window.location.hash || window.location.hash === '#' || window.location.hash === '#/') {
      try { window.history.replaceState(null, '', '#/home'); } catch (e) { /* 忽略 */ }
    }
    state.route = parseHash();
    var ident = store.currentIdentity();
    state.settingsInputs.serverUrl = ident ? (ident.server_url || '') : MF.api.defaultServerUrl();
    state.settingsInputs.pairCode = '';
    var dbOk = false;
    if (ident) dbOk = await openCurrentDb();
    state.conn = (ident && ident.token) ? 'checking' : 'unpaired';
    bindEvents();
    renderRoute();
    refreshBadge();
    refreshMsgBadge();
    setTimeout(function () { try { checkSharedJson(); } catch (eSh0) { /* 忽略 */ } }, 260);
    if (dbOk && ident && ident.token && MF.presence) {
      try { MF.presence.start(); } catch (ePr) { /* 忽略 */ }
    }
    if (dbOk && ident && ident.token && MF.cloud) {
      try { MF.cloud.start(); } catch (eCl) { /* 忽略 */ }
    }
    try {
      if (navigator.storage && typeof navigator.storage.persist === 'function') {
        var pr = navigator.storage.persist();
        if (pr && typeof pr.catch === 'function') pr.catch(function () {});
      }
    } catch (e2) { /* 忽略 */ }
    var settings = store.loadSettings();
    if (settings.auto_sync && ident && ident.token && dbOk) {
      setTimeout(function () {
        MF.sync.run({ manual: false }).catch(function () {});
      }, 40);
    }
  }

  function parsePairQr(text) {
    var s = String(text == null ? '' : text).trim();
    var m = /^xf-fill:\/\/pair\?(.*)$/i.exec(s);
    if (!m) return null;
    var out = {};
    var parts = m[1].split('&');
    for (var i = 0; i < parts.length; i++) {
      if (!parts[i]) continue;
      var eq = parts[i].indexOf('=');
      var k = eq >= 0 ? parts[i].slice(0, eq) : parts[i];
      var v = eq >= 0 ? parts[i].slice(eq + 1) : '';
      try { out[decodeURIComponent(k)] = decodeURIComponent(v); } catch (e) { out[k] = v; }
    }
    if (!out.u || !/^\d{6}$/.test(String(out.c || ''))) return null;
    return out;
  }

  /* APK 原生扫码完成后回调：解析 xf-fill://pair?u=地址&c=配对码，填入设置页并自动点「配对」 */
  function onQrScanned(text) {
    var p = parsePairQr(text);
    if (!p) {
      ui.toast('不是「队员填报」的配对二维码，请扫描主程序的「配对二维码」', 'err');
      return false;
    }
    state.settingsInputs.serverUrl = p.u;
    state.settingsInputs.pairCode = p.c;
    if (state.route.name !== 'settings') {
      navigate('#/settings');
    } else {
      renderRoute();
    }
    setTimeout(function () {
      try {
        var btns = document.querySelectorAll('#view button');
        for (var i = 0; i < btns.length; i++) {
          if (String(btns[i].textContent || '').trim() === '配对') { btns[i].click(); break; }
        }
      } catch (e) { /* 忽略 */ }
    }, 200);
    return true;
  }

  MF.app = {
    navigate: navigate,
    rerender: rerender,
    refreshBadge: refreshBadge,
    refreshMsgBadge: refreshMsgBadge,
    setConn: setConn,
    startSync: startSync,
    openCurrentDb: openCurrentDb,
    onQrScanned: onQrScanned,
    checkSharedJson: checkSharedJson,
    handleSharedImport: handleSharedImport,
    isCurrent: function (seq) { return state.renderSeq === seq; }
  };
  try {
    Object.defineProperty(MF.app, 'renderSeq', {
      get: function () { return state.renderSeq; }
    });
  } catch (e) {
    MF.app.renderSeq = 0;
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { init(); });
  } else {
    init();
  }
})();

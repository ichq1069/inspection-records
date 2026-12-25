/* 队员填报 · 设置 / 配对页 */
(function () {
  'use strict';
  var MF = window.MF = window.MF || {};
  var util = MF.util;
  var store = MF.store;
  var ui = MF.ui;
  var api = MF.api;
  var h = util.el;

  function setResult(el, cls, text) {
    el.className = 'set-result' + (cls ? ' ' + cls : '');
    el.textContent = text || '';
  }

  MF.views.settings = async function (container, params, seq) {
    var app = MF.app;
    var state = MF.state;
    container.textContent = '';
    var page = h('div', 'page set-page');

    var ident = store.currentIdentity();
    var allIdents = store.loadIdentities();
    var itemsKeys = Object.keys(allIdents.items || {});

    /* ---------- 连接主程序与配对 ---------- */
    var cardPair = h('div', 'card');
    cardPair.appendChild(h('div', 'card-title', '连接主程序与配对'));

    var curBox = h('div', 'set-current');
    if (ident) {
      curBox.appendChild(h('div', 'set-name', (ident.member && ident.member.name) ? ident.member.name : '队员'));
      curBox.appendChild(h('div', 'set-sub', '当前队员 · ' + (ident.server_url || '—')));
      curBox.appendChild(h('div', 'set-sub', ident.token ? '已配对。重新输入配对码可覆盖本机令牌。' : '配对已失效（令牌已清空），请重新输入配对码。'));
    } else {
      curBox.appendChild(h('div', 'set-name', '未配对'));
      curBox.appendChild(h('div', 'set-sub', '输入主程序地址和 6 位配对码后，即可同步表单与上传记录。'));
    }
    cardPair.appendChild(curBox);

    if (window.XFNative && typeof window.XFNative.scanPair === 'function') {
      var scanBtn = h('button', 'btn btn-primary btn-block', '扫码配对（扫描主程序二维码）');
      scanBtn.type = 'button';
      scanBtn.addEventListener('click', function () {
        try { window.XFNative.scanPair(); } catch (e) { /* 忽略 */ }
      });
      cardPair.appendChild(scanBtn);
      cardPair.appendChild(h('div', 'set-hint', '点击后对准主程序「队员填报 → 队员与配对 → 配对二维码」，扫完自动填入地址与配对码并配对。'));
    }

    var fUrl = h('div', 'set-field');
    var lUrl = h('label', 'set-label', '主程序地址');
    lUrl.setAttribute('for', 'setUrl');
    fUrl.appendChild(lUrl);
    var urlInput = h('input', 'inp');
    urlInput.id = 'setUrl';
    urlInput.type = 'url';
    urlInput.setAttribute('inputmode', 'url');
    urlInput.setAttribute('autocapitalize', 'off');
    urlInput.autocomplete = 'off';
    urlInput.placeholder = '如 192.168.1.10:8765';
    urlInput.value = state.settingsInputs.serverUrl || api.defaultServerUrl() || '';
    urlInput.addEventListener('input', function () { state.settingsInputs.serverUrl = urlInput.value; });
    fUrl.appendChild(urlInput);
    fUrl.appendChild(h('div', 'set-hint', '只填 IP:端口 会自动补全 http 协议前缀；直接粘贴 /fill/ 页面地址也能识别。'));
    cardPair.appendChild(fUrl);

    var testRow = h('div', 'set-row');
    var testBtn = h('button', 'btn btn-ghost', '测试连接');
    testBtn.type = 'button';
    testRow.appendChild(testBtn);
    cardPair.appendChild(testRow);
    var pingResult = h('div', 'set-result');
    pingResult.id = 'pingResult';
    cardPair.appendChild(pingResult);

    var fCode = h('div', 'set-field set-field-gap');
    var lCode = h('label', 'set-label', '配对码');
    lCode.setAttribute('for', 'setCode');
    fCode.appendChild(lCode);
    var codeInput = h('input', 'inp');
    codeInput.id = 'setCode';
    codeInput.type = 'tel';
    codeInput.setAttribute('inputmode', 'numeric');
    codeInput.maxLength = 6;
    codeInput.autocomplete = 'off';
    codeInput.placeholder = '6 位数字配对码';
    codeInput.value = state.settingsInputs.pairCode || '';
    codeInput.addEventListener('input', function () {
      var v = codeInput.value.replace(/\D+/g, '').slice(0, 6);
      if (v !== codeInput.value) codeInput.value = v;
      state.settingsInputs.pairCode = codeInput.value;
    });
    fCode.appendChild(codeInput);
    fCode.appendChild(h('div', 'set-hint', '配对码由管理员在主程序「队员填报 → 队员与配对」中生成，10 分钟内有效，仅可使用一次。'));
    cardPair.appendChild(fCode);

    var pairBtn = h('button', 'btn btn-primary btn-block', '配对');
    pairBtn.type = 'button';
    cardPair.appendChild(pairBtn);
    var pairResult = h('div', 'set-result');
    pairResult.id = 'pairResult';
    cardPair.appendChild(pairResult);
    page.appendChild(cardPair);

    async function onTest() {
      if (testBtn.disabled) return;
      var base = util.normalizeServerUrl(urlInput.value) || util.normalizeServerUrl(api.defaultServerUrl());
      state.settingsInputs.serverUrl = urlInput.value;
      setResult(pingResult, '', '');
      if (!base) {
        setResult(pingResult, 'err', '请先填写主程序地址');
        try { urlInput.focus(); } catch (e) { /* 忽略 */ }
        return;
      }
      urlInput.value = base;
      state.settingsInputs.serverUrl = base;
      testBtn.disabled = true;
      testBtn.textContent = '测试中…';
      try {
        var r = await api.ping(base);
        setResult(pingResult, 'ok', '连接成功：' + (r.app || '主程序') + ' v' + (r.version || '?') + (r.server_time ? '（服务器时间 ' + util.formatTime(r.server_time) + '）' : ''));
      } catch (e2) {
        setResult(pingResult, 'err', '连接失败：' + util.errText(e2));
      } finally {
        testBtn.disabled = false;
        testBtn.textContent = '测试连接';
      }
    }

    async function onPair() {
      if (pairBtn.disabled) return;
      var base = util.normalizeServerUrl(urlInput.value) || util.normalizeServerUrl(api.defaultServerUrl());
      var code = util.trim(codeInput.value);
      state.settingsInputs.serverUrl = urlInput.value;
      state.settingsInputs.pairCode = code;
      setResult(pairResult, '', '');
      if (!base) {
        setResult(pairResult, 'err', '请先填写主程序地址');
        try { urlInput.focus(); } catch (e) { /* 忽略 */ }
        return;
      }
      if (!/^\d{6}$/.test(code)) {
        setResult(pairResult, 'err', '请输入 6 位数字配对码');
        try { codeInput.focus(); } catch (e2) { /* 忽略 */ }
        return;
      }
      urlInput.value = base;
      state.settingsInputs.serverUrl = base;
      pairBtn.disabled = true;
      pairBtn.textContent = '配对中…';
      testBtn.disabled = true;
      var deviceName = (navigator.userAgent || 'Web').slice(0, 60);
      try {
        var pairPlatform = (window.XFNative && typeof window.XFNative.scanPair === 'function') ? 'apk' : 'web';
        var r = await api.pair(base, { code: code, device_name: deviceName, platform: pairPlatform, app_version: util.APP_VERSION });
        if (r.member.id === null || r.member.id === undefined) throw new Error('配对响应缺少队员信息');
        var member = { id: r.member.id, name: r.member.name == null ? '' : String(r.member.name) };
        store.upsertIdentity(base, r.token, member);
        state.settingsInputs.serverUrl = base;
        state.settingsInputs.pairCode = '';
        codeInput.value = '';
        MF.bus.emit('identity');
        var okDb = await app.openCurrentDb();
        if (!okDb) {
          pairBtn.disabled = false;
          pairBtn.textContent = '配对';
          testBtn.disabled = false;
          setResult(pairResult, 'err', '配对成功但打开本机数据失败，请检查浏览器是否允许本地存储');
          return;
        }
        app.setConn('checking');
        if (MF.presence) { try { MF.presence.start(); } catch (eS) { /* 忽略 */ } }
        ui.toast('配对成功：' + (member.name || '队员') + '，正在同步…', 'ok');
        app.navigate('#/home');
        MF.sync.run({ manual: true }).catch(function () {});
        setTimeout(function () {
          try {
            if (MF.cloud) { MF.cloud.start(); MF.cloud.check(false); }
          } catch (eCl) { /* 忽略 */ }
        }, 2000);
      } catch (e3) {
        var msg = api.pairErrorText(e3);
        setResult(pairResult, 'err', msg);
        ui.toast(msg, 'err');
        pairBtn.disabled = false;
        pairBtn.textContent = '配对';
        testBtn.disabled = false;
      }
    }

    testBtn.addEventListener('click', function () { onTest(); });
    pairBtn.addEventListener('click', function () { onPair(); });

    /* ---------- 当前队员与本机数据 ---------- */
    var cardMember = h('div', 'card');
    cardMember.appendChild(h('div', 'card-title', '本机队员与数据'));
    cardMember.appendChild(h('div', 'set-hint', '同一台设备可配对多名队员，数据按队员分开保存；切换队员直接切换本机数据，无需重新配对码。'));
    var btnCol = h('div', 'btn-col');

    var switchBtn = h('button', 'btn btn-ghost', '切换队员' + (itemsKeys.length ? '（' + itemsKeys.length + ' 人）' : ''));
    switchBtn.type = 'button';
    switchBtn.addEventListener('click', openSwitchSheet);
    btnCol.appendChild(switchBtn);

    if (ident) {
      var unpairBtn = h('button', 'btn btn-ghost', '解除配对');
      unpairBtn.type = 'button';
      unpairBtn.addEventListener('click', function () {
        var cur = store.currentIdentity();
        if (!cur) return;
        var ok = window.confirm('解除配对后，本机仍保留该队员的表单、草稿与待同步数据，但需要重新输入配对码才能同步。\n\n确定解除配对吗？');
        if (!ok) return;
        try {
          store.removeIdentity(cur.key);
          store.closeDb();
          state.settingsInputs.serverUrl = cur.server_url || api.defaultServerUrl();
          state.settingsInputs.pairCode = '';
          MF.bus.emit('identity');
          app.setConn('unpaired');
          app.refreshBadge();
          ui.toast('已解除配对，本地数据已保留', 'ok');
          app.rerender();
        } catch (e) {
          ui.toast('解除配对失败：' + util.errMsg(e), 'err');
        }
      });
      btnCol.appendChild(unpairBtn);

      var delBtn = h('button', 'btn btn-danger-ghost', '删除本机该队员数据');
      delBtn.type = 'button';
      delBtn.addEventListener('click', function () {
        var cur = store.currentIdentity();
        if (!cur) return;
        (async function () {
          var pending = 0;
          try {
            if (store.hasDb()) {
              var list = await store.getAll('outbox');
              pending = (list || []).length;
            }
          } catch (e) { pending = 0; }
          var name = (cur.member && cur.member.name) ? cur.member.name : '该队员';
          var msg = '确定删除本机该队员（' + name + '）的全部数据吗？\n包括表单快照、草稿、待同步记录、照片附件、已同步记录和单位库，删除后无法恢复！';
          if (pending > 0) msg += '\n\n注意：当前还有 ' + pending + ' 条待同步记录尚未上传，删除后将丢失！';
          if (!window.confirm(msg)) return;
          try {
            await store.deleteDb(cur.server_url, cur.member.id);
            store.removeIdentity(cur.key);
            state.settingsInputs.serverUrl = cur.server_url || api.defaultServerUrl();
            state.settingsInputs.pairCode = '';
            MF.bus.emit('identity');
            app.setConn('unpaired');
            app.refreshBadge();
            ui.toast('已删除该队员的本机数据', 'ok');
            app.rerender();
          } catch (e2) {
            ui.toast('删除失败：' + util.errMsg(e2), 'err');
          }
        })();
      });
      btnCol.appendChild(delBtn);
    } else {
      cardMember.appendChild(h('div', 'set-hint', '尚未配对，暂无可管理的本机队员数据。'));
    }
    cardMember.appendChild(btnCol);
    page.appendChild(cardMember);

    function openSwitchSheet() {
      var all = store.loadIdentities();
      var keys = Object.keys(all.items || {});
      var sheet = ui.openSheet('切换队员');
      if (!keys.length) {
        sheet.body.appendChild(h('div', 'unit-empty', '本机还没有配对过的队员'));
        return;
      }
      keys.sort(function (a, b) {
        var x = String((all.items[a] && all.items[a].last_used_at) || '');
        var y = String((all.items[b] && all.items[b].last_used_at) || '');
        return x < y ? 1 : (x > y ? -1 : 0);
      });
      keys.forEach(function (key) {
        var it = all.items[key] || {};
        var member = it.member || {};
        var b = h('button', 'switch-item');
        b.type = 'button';
        b.appendChild(h('div', 'sw-name', member.name ? String(member.name) : '未知队员'));
        b.appendChild(h('div', 'sw-url', (it.server_url || '—') + (it.token ? '' : ' · 需重新配对')));
        if (key === all.current) b.appendChild(h('span', 'sw-cur', '当前'));
        b.addEventListener('click', function () {
          if (key === all.current) {
            sheet.close();
            return;
          }
          try {
            all.current = key;
            store.saveIdentities(all);
          } catch (e) {
            ui.toast('切换失败：' + util.errMsg(e), 'err');
            return;
          }
          sheet.close();
          ui.toast('正在切换队员…', 'info');
          window.location.reload();
        });
        sheet.body.appendChild(b);
      });
    }

    /* ---------- 同步设置 ---------- */
    var cardSync = h('div', 'card');
    cardSync.appendChild(h('div', 'card-title', '同步'));
    var switchRow = h('div', 'switch-row');
    var swInfo = h('div', 'switch-info');
    swInfo.appendChild(h('div', 'set-label', '自动同步'));
    swInfo.appendChild(h('div', 'set-desc', '打开应用且已配对时，自动拉取最新表单并上传待同步记录（静默执行，失败只更新连接状态点）。'));
    switchRow.appendChild(swInfo);
    var settings = store.loadSettings();
    var swLabel = h('label', 'switch');
    var swInput = h('input');
    swInput.type = 'checkbox';
    swInput.checked = !!settings.auto_sync;
    swInput.setAttribute('aria-label', '自动同步');
    swInput.addEventListener('change', function () {
      try {
        store.saveSettings({ auto_sync: !!swInput.checked });
        ui.toast(swInput.checked ? '已开启自动同步' : '已关闭自动同步', 'ok');
      } catch (e) {
        ui.toast('保存设置失败：' + util.errMsg(e), 'err');
      }
    });
    swLabel.appendChild(swInput);
    swLabel.appendChild(h('span', 'switch-track'));
    switchRow.appendChild(swLabel);
    cardSync.appendChild(switchRow);

    var lastAt = '', lastSummary = '';
    if (store.hasDb()) {
      try {
        lastAt = await store.kvGet('last_sync_at', '');
        lastSummary = await store.kvGet('last_sync_summary', '');
      } catch (e3) { /* 忽略 */ }
    }
    if (!app.isCurrent(seq)) return;
    var lastLine = h('div', 'set-hint set-last-sync', lastAt ? ('上次同步：' + util.formatTime(lastAt) + (lastSummary ? ' · ' + lastSummary : '')) : '本机尚未成功同步过。');
    cardSync.appendChild(lastLine);
    page.appendChild(cardSync);

    /* ---------- 单位库入口 ---------- */
    var cardUnits = h('div', 'card');
    cardUnits.appendChild(h('div', 'card-title', '单位库'));
    var unitCountTxt = h('div', 'set-desc', '正在读取单位库…');
    cardUnits.appendChild(unitCountTxt);
    cardUnits.appendChild(h('div', 'set-hint', '查看本机单位库（含手动新增的单位）并手动新增单位名录；手动新增的单位在同步时保留，填写单位字段时可直接选择。'));
    var unitsBtn = h('button', 'btn btn-ghost btn-block', '查看 / 新增单位');
    unitsBtn.type = 'button';
    unitsBtn.style.marginTop = '10px';
    unitsBtn.addEventListener('click', function () { app.navigate('#/units'); });
    cardUnits.appendChild(unitsBtn);
    page.appendChild(cardUnits);
    (async function () {
      try {
        var us = store.hasDb() ? await store.getAll('units') : [];
        var localN = 0;
        for (var ui = 0; ui < (us || []).length; ui++) if (us[ui] && us[ui].local) localN++;
        if (!app.isCurrent(seq)) return;
        unitCountTxt.textContent = '本机共 ' + ((us || []).length) + ' 家单位' + (localN ? ('（其中手动新增 ' + localN + ' 家）') : '');
      } catch (eU) {
        if (app.isCurrent(seq)) unitCountTxt.textContent = '读取单位库失败：' + util.errMsg(eU);
      }
    })();

    /* ---------- 云端自动更新（外网 → GitHub JSON） ---------- */
    var cardCloud = h('div', 'card');
    cardCloud.appendChild(h('div', 'card-title', '云端自动更新（离开局域网时）'));
    var cRow = h('div', 'switch-row');
    var cInfo = h('div', 'switch-info');
    cInfo.appendChild(h('div', 'set-label', '自动检查云端表单与通知'));
    cInfo.appendChild(h('div', 'set-desc', '约每 30 秒检查 GitHub 仓库中的表单 JSON（地址/令牌取自首页「导入表单」上次填写的链接与令牌，或使用默认仓库）；若 raw.githubusercontent.com 无法访问会自动改走 GitHub API（未配置只读令牌时匿名限流，约 3 分钟/次；配置了令牌仍约 30 秒/次）：有更新自动拉取新表单、待办通知与云端公告；新表单 / 待办 / 公告会弹窗、写入消息并发送系统通知。'));
    cRow.appendChild(cInfo);
    var cLabel = h('label', 'switch');
    var cInput = h('input');
    cInput.type = 'checkbox';
    cInput.checked = !!settings.cloud_auto;
    cInput.setAttribute('aria-label', '自动检查云端表单与通知');
    cInput.addEventListener('change', function () {
      try {
        store.saveSettings({ cloud_auto: !!cInput.checked });
        ui.toast(cInput.checked ? '已开启云端自动更新' : '已关闭云端自动更新', 'ok');
        if (cInput.checked && MF.cloud) {
          MF.cloud.start();
          MF.cloud.check(false);
        }
      } catch (eC) {
        ui.toast('保存设置失败：' + util.errMsg(eC), 'err');
      }
    });
    cLabel.appendChild(cInput);
    cLabel.appendChild(h('span', 'switch-track'));
    cRow.appendChild(cLabel);
    cardCloud.appendChild(cRow);
    var cloudStatus = h('div', 'set-hint', '正在读取云端状态…');
    cardCloud.appendChild(cloudStatus);
    var cloudBtn = h('button', 'btn btn-ghost btn-mini cloud-check-btn', '立即检查云端更新');
    cloudBtn.type = 'button';
    cardCloud.appendChild(cloudBtn);

    async function paintCloudStatus() {
      try {
        if (!MF.cloud) { cloudStatus.textContent = '云端模块不可用'; return; }
        var st = await MF.cloud.getStatus();
        var parts = [];
        var url = (st.config && st.config.url) ? st.config.url : '';
        parts.push(url ? ('云端地址：' + url) : '云端地址：未配置（可在首页「导入表单」填写链接，或使用 APK 内置默认仓库）');
        if (st.config && st.config.token) parts.push('已配置访问令牌');
        if (st.meta && st.meta.transport === 'api') parts.push((st.config && st.config.token) ? '拉取方式：GitHub API（已配置令牌，约 30 秒/次）' : '拉取方式：GitHub API 回退（匿名，约 3 分钟/次）');
        else if (st.meta && st.meta.transport === 'direct') parts.push('拉取方式：raw 直连（约 30 秒/次）');
        if (st.meta && st.meta.last_ok_at) parts.push('上次成功：' + util.formatTime(st.meta.last_ok_at));
        if (st.meta && st.meta.checked_at) parts.push('上次检查：' + util.formatTime(st.meta.checked_at));
        if (st.meta && st.meta.error) parts.push('最近错误：' + st.meta.error);
        if (st.meta && st.meta.last_changed_at) parts.push('最近拉取更新：' + util.formatTime(st.meta.last_changed_at));
        if (!(st.settings && st.settings.cloud_auto)) parts.push('自动检查已关闭');
        if (st.checking) parts.push('正在检查…');
        if (!app.isCurrent(seq)) return;
        cloudStatus.textContent = parts.join('；');
      } catch (eCS) {
        cloudStatus.textContent = '读取云端状态失败：' + util.errMsg(eCS);
      }
    }
    paintCloudStatus();
    cloudBtn.addEventListener('click', async function () {
      if (!MF.cloud) return;
      if (cloudBtn.disabled) return;
      var oldText = cloudBtn.textContent;
      cloudBtn.disabled = true;
      cloudBtn.textContent = '检查中…';
      var res = await MF.cloud.check(true).catch(function (e) { return { ok: false, error: util.errMsg(e) }; });
      cloudBtn.disabled = false;
      cloudBtn.textContent = oldText;
      if (res && res.busy) {
        ui.toast('正在检查云端更新，请稍候', 'info');
      } else if (!res || !res.ok) {
        ui.toast('云端检查失败：' + ((res && res.error) || '未知错误'), 'err');
      } else if (res.changed) {
        var ap = res.applied || {};
        ui.toast('云端已更新：表单 ' + ((ap.imported || []).length) + ' 个' + (ap.todos ? ('，待办 ' + ap.todos + ' 条') : '') + (ap.announcement ? '，含管理员通知' : ''), 'ok');
      } else {
        ui.toast('云端已是最新，没有新内容', 'ok');
      }
      paintCloudStatus();
    });
    page.appendChild(cardCloud);

    /* ---------- 存储占用 ---------- */
    var cardStore = h('div', 'card');
    cardStore.appendChild(h('div', 'card-title', '存储占用'));
    var storageText = h('div', 'set-desc', '正在统计…');
    cardStore.appendChild(storageText);
    cardStore.appendChild(h('div', 'set-hint', '离线数据保存在本机浏览器/应用内；首页、草稿、待同步与照片附件均按当前队员分开保存。'));
    page.appendChild(cardStore);

    (async function () {
      var parts = [];
      try {
        if (navigator.storage && typeof navigator.storage.estimate === 'function') {
          var est = await navigator.storage.estimate();
          var usage = Number(est && est.usage) || 0;
          var quota = Number(est && est.quota) || 0;
          parts.push('已用约 ' + (usage / 1048576).toFixed(2) + ' MB' + (quota ? '（配额约 ' + (quota / 1048576).toFixed(1) + ' MB）' : ''));
        } else {
          parts.push('当前环境不支持查询存储占用');
        }
      } catch (e4) {
        parts.push('当前环境不支持查询存储占用');
      }
      if (store.hasDb()) {
        try {
          var rs = await Promise.all([store.getAll('forms'), store.getAll('drafts'), store.getAll('outbox'), store.getAll('synced')]);
          parts.push('表单 ' + rs[0].length + ' 个 · 草稿 ' + rs[1].length + ' 份 · 待同步 ' + rs[2].length + ' 条 · 已同步 ' + rs[3].length + ' 条');
        } catch (e5) { /* 忽略 */ }
      }
      if (!MF.app.isCurrent(seq)) return;
      storageText.textContent = parts.join('；');
    })();

    /* ---------- 关于 ---------- */
    var cardAbout = h('div', 'card');
    cardAbout.appendChild(h('div', 'card-title', '关于'));
    var _isNativeApp = false;
    try { _isNativeApp = !!(window.XFNative && typeof window.XFNative.scanPair === 'function') || !!window.XFAppVersion; } catch (eVer) { _isNativeApp = false; }
    cardAbout.appendChild(h('div', 'about-title', '队员填报 v' + util.APP_VERSION + (_isNativeApp ? '（安卓客户端）' : '（网页版）')));
    cardAbout.appendChild(h('div', 'about-p', '离线数据保存在本机（IndexedDB）。Web 版离开队站局域网后无法重新加载页面，长时间外出离线请使用安卓客户端。'));
    cardAbout.appendChild(h('div', 'about-p', '卸载应用、清除浏览器站点数据或更换手机会丢失本机尚未同步的内容，请先回到队站网络完成同步。'));
    cardAbout.appendChild(h('div', 'about-p', '公共设备使用后请清理已同步与草稿，或删除本机该队员数据。'));
    page.appendChild(cardAbout);

    container.appendChild(page);
  };
})();

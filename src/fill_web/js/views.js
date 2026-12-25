/* 队员填报 · 视图：首页 / 待同步 / 已同步 / 记录详情 / 导入表单 */
(function () {
  'use strict';
  var MF = window.MF = window.MF || {};
  var util = MF.util;
  var store = MF.store;
  var ui = MF.ui;
  var h = util.el;
  MF.views = MF.views || {};

  var FIELD_TYPES = ['text', 'textarea', 'number', 'date', 'select', 'radio', 'checkbox', 'multiselect', 'unit', 'image', 'file'];
  /* 记录页按表单筛选（每个标签页独立记忆：outbox / synced） */
  var recFormFilter = { outbox: 'all', synced: 'all' };

  function ftypeOf(t) {
    var s = String(t == null ? '' : t).toLowerCase();
    return FIELD_TYPES.indexOf(s) >= 0 ? s : 'text';
  }

  function formFieldsStats(f) {
    var fields = (f && Array.isArray(f.fields)) ? f.fields : [];
    var hasImg = false, hasFile = false;
    for (var i = 0; i < fields.length; i++) {
      if (!fields[i]) continue;
      var t = String(fields[i].type || '').toLowerCase();
      if (t === 'image') hasImg = true;
      else if (t === 'file') hasFile = true;
    }
    return { count: fields.length, hasImage: hasImg, hasFile: hasFile };
  }

  /* 表单显示名：优先该版本快照，其次 forms 里的最新表单 */
  async function resolveFormName(formsById, formId, version) {
    if (!formId) return '未知表单';
    if (version !== undefined && version !== null) {
      try {
        var s = await store.get('form_versions', String(formId) + '@' + String(version));
        if (s && s.name) return String(s.name);
      } catch (e) { /* 忽略 */ }
    }
    var f = formsById ? formsById[formId] : null;
    if (f && f.name) return String(f.name);
    return '未知表单';
  }

  /* 记录标题：单位名称 > 表单「指定标题字段」(title_field) > 表单第一个有内容的字段 */
  function fieldValueText(field, value) {
    if (!field || value === null || value === undefined) return '';
    var t = ftypeOf(field.type);
    if (t === 'image' || t === 'file') return '';
    if (t === 'unit') {
      if (value && typeof value === 'object') return util.trim(value.name != null ? String(value.name) : '');
      return util.trim(String(value));
    }
    if (Array.isArray(value)) {
      return value.map(function (x) { return (x === null || x === undefined) ? '' : String(x); }).filter(function (x) { return !!util.trim(x); }).join('、').trim();
    }
    if (typeof value === 'object') {
      if (value.name) return util.trim(String(value.name));
      return '';
    }
    return util.trim(String(value)).replace(/\s+/g, ' ');
  }

  function clipTitle(s) {
    var t = util.trim(String(s == null ? '' : s)).replace(/\s+/g, ' ');
    if (t.length > 64) t = t.slice(0, 64) + '…';
    return t;
  }

  function recordTitleFromFields(rec, fields) {
    if (!rec || !Array.isArray(fields) || !fields.length) return '';
    var data = (rec.data && typeof rec.data === 'object') ? rec.data : {};
    var i, f, v;
    for (i = 0; i < fields.length; i++) {
      f = fields[i];
      if (!f || f.type !== 'unit') continue;
      v = fieldValueText(f, data[f.id]);
      if (v) return clipTitle(v);
    }
    for (i = 0; i < fields.length; i++) {
      f = fields[i];
      if (!f || !f.title_field) continue;
      v = fieldValueText(f, data[f.id]);
      if (v) return clipTitle(v);
    }
    for (i = 0; i < fields.length; i++) {
      f = fields[i];
      if (!f || f.type === 'image' || f.type === 'file') continue;
      v = fieldValueText(f, data[f.id]);
      if (v) return clipTitle(v);
    }
    return '';
  }

  async function recordTitleOf(rec, formsById, cache) {
    if (!rec || !rec.form_id) return '';
    var ver = Number(rec.form_version) || 1;
    var key = rec.form_id + '@' + ver;
    var fields = null;
    if (cache && cache[key]) fields = cache[key];
    if (!fields) {
      var snap = null;
      try { snap = await store.getSnapshot(rec.form_id, ver); } catch (e) { snap = null; }
      if (snap && Array.isArray(snap.fields)) fields = snap.fields;
      else if (formsById && formsById[rec.form_id] && Array.isArray(formsById[rec.form_id].fields)) fields = formsById[rec.form_id].fields;
      if (!fields) fields = [];
      if (cache) cache[key] = fields;
    }
    return recordTitleFromFields(rec, fields);
  }

  function emptyCard(iconText, title, desc, buttons) {
    var card = h('div', 'card empty-card');
    if (iconText === 'svg') card.appendChild(ui.emptyIcon());
    else card.appendChild(h('div', 'empty-icon', iconText || '!'));
    card.appendChild(h('div', 'empty-title', title || ''));
    if (desc) card.appendChild(h('div', 'empty-desc', desc));
    if (buttons && buttons.length) {
      var acts = h('div', 'empty-actions');
      for (var i = 0; i < buttons.length; i++) {
        (function (b) {
          var btn = h('button', 'btn ' + (b.cls || 'btn-primary') + ' btn-block', b.text);
          btn.type = 'button';
          btn.addEventListener('click', b.onClick);
          acts.appendChild(btn);
        })(buttons[i]);
      }
      card.appendChild(acts);
    }
    return card;
  }

  MF.views._resolveFormName = resolveFormName;
  MF.views._emptyCard = emptyCard;
  MF.views._ftypeOf = ftypeOf;

  /* ================= 首页 ================= */

  MF.views.home = async function (container, params, seq) {
    var app = MF.app;
    container.textContent = '';
    container.appendChild(ui.loading('加载中…'));
    var forms = [], drafts = [], outbox = [], units = [], lastAt = '', lastSummary = '', homeView = 'list', pushedMap = {};
    if (store.hasDb()) {
      try {
        var res = await Promise.all([
          store.getAll('forms'),
          store.getAll('drafts'),
          store.getAll('outbox'),
          store.kvGet('last_sync_at', ''),
          store.kvGet('last_sync_summary', ''),
          store.getAll('units'),
          store.kvGet('home_view', 'list'),
          store.kvGet('pushed_forms', {})
        ]);
        forms = res[0] || [];
        drafts = res[1] || [];
        outbox = res[2] || [];
        lastAt = res[3] || '';
        lastSummary = res[4] || '';
        units = res[5] || [];
        homeView = (res[6] === 'grid') ? 'grid' : 'list';
        pushedMap = (res[7] && typeof res[7] === 'object') ? res[7] : {};
      } catch (e) {
        if (!app.isCurrent(seq)) return;
        container.textContent = '';
        var perr = h('div', 'page');
        perr.appendChild(ui.errorBox('读取本地数据失败：' + util.errMsg(e), '重试', function () { app.rerender(); }));
        container.appendChild(perr);
        return;
      }
    }
    if (!app.isCurrent(seq)) return;

    var formsById = {};
    for (var fi = 0; fi < forms.length; fi++) {
      if (forms[fi] && forms[fi].id) formsById[forms[fi].id] = forms[fi];
    }
    var draftNames = {};
    for (var di = 0; di < drafts.length; di++) {
      draftNames[drafts[di].draft_id] = await resolveFormName(formsById, drafts[di].form_id, drafts[di].form_version);
    }
    if (!app.isCurrent(seq)) return;
    drafts.sort(function (a, b) {
      var x = String(a.updated_at || ''), y = String(b.updated_at || '');
      return x < y ? 1 : (x > y ? -1 : 0);
    });
    var localUnitNames = [];
    for (var lui = 0; lui < units.length; lui++) {
      var lun = util.trim(units[lui] && units[lui].name != null ? String(units[lui].name) : '');
      if (lun && localUnitNames.indexOf(lun) < 0) localUnitNames.push(lun);
    }
    var draftCountByForm = {};
    for (var dc = 0; dc < drafts.length; dc++) {
      var fid = drafts[dc].form_id || '';
      draftCountByForm[fid] = (draftCountByForm[fid] || 0) + 1;
    }
    var outboxCount = 0;
    for (var obc = 0; obc < outbox.length; obc++) {
      if (outbox[obc] && outbox[obc].status !== 'ignored') outboxCount++;
    }
    var syncing = !!(MF.state && MF.state.syncing);

    container.textContent = '';
    var page = h('div', 'page');

    /* 待同步横幅 */
    if (outboxCount > 0) {
      var banner = h('button', 'pending-banner');
      banner.type = 'button';
      banner.appendChild(h('span', 'pb-icon', '!'));
      banner.appendChild(h('span', 'pb-text', syncing ? ('正在同步 ' + outboxCount + ' 条待同步记录…') : ('待同步 ' + outboxCount + ' 条 · 点击同步')));
      banner.appendChild(h('span', 'pb-arrow', '›'));
      banner.addEventListener('click', function () {
        app.navigate('#/records?tab=outbox');
        if (!MF.sync.isRunning()) app.startSync();
      });
      page.appendChild(banner);
    }

    /* 操作按钮 */
    var actions = h('div', 'home-actions');
    var syncBtn = h('button', 'btn btn-primary', syncing ? '同步中…' : '同步');
    syncBtn.type = 'button';
    syncBtn.disabled = syncing;
    syncBtn.addEventListener('click', function () { app.startSync(); });
    var impBtn = h('button', 'btn btn-ghost', '导入表单');
    impBtn.type = 'button';
    impBtn.addEventListener('click', function () { app.navigate('#/import'); });
    var unitsBtn = h('button', 'btn btn-ghost', '单位库');
    unitsBtn.type = 'button';
    unitsBtn.addEventListener('click', function () { app.navigate('#/units'); });
    actions.appendChild(syncBtn);
    actions.appendChild(impBtn);
    actions.appendChild(unitsBtn);
    page.appendChild(actions);

    /* 草稿列表（含已撤回表单的草稿，仍可进入） */
    if (drafts.length) {
      var dsec = h('div', 'sec');
      dsec.appendChild(h('div', 'sec-title', '草稿（' + drafts.length + '）'));
      for (var d2 = 0; d2 < drafts.length; d2++) {
        (function (d) {
          var b = h('button', 'card draft-card');
          b.type = 'button';
          var top = h('div', 'fc-top');
          top.appendChild(h('span', 'fc-name', draftNames[d.draft_id] || '未知表单'));
          top.appendChild(h('span', 'fc-ver', 'v' + (Number(d.form_version) || 1)));
          b.appendChild(top);
          var isWithdrawn = formsById[d.form_id] && formsById[d.form_id].withdrawn;
          b.appendChild(h('div', 'dc-sub', '最近保存：' + (util.formatTime(d.updated_at || d.created_at) || '—') + (isWithdrawn ? ' · 表单已撤回，仍可继续填写并提交' : '')));
          b.appendChild(h('div', 'fc-foot', '继续填写 ›'));
          b.addEventListener('click', function () {
            app.navigate('#/fill?draft=' + encodeURIComponent(d.draft_id));
          });
          dsec.appendChild(b);
        })(drafts[d2]);
      }
      page.appendChild(dsec);
    }

    /* 可填报表单（不显示已撤回表单的新填入口） */
    var activeForms = [];
    for (var af = 0; af < forms.length; af++) {
      if (forms[af] && !forms[af].withdrawn) activeForms.push(forms[af]);
    }
    if (activeForms.length) {
      var fsec = h('div', 'sec');
      var fhead = h('div', 'sec-head-row');
      fhead.appendChild(h('div', 'sec-title', '可填报表单（' + activeForms.length + '）'));
      var vtog = h('div', 'view-toggle');
      function viewBtn(key, label) {
        var vb = h('button', 'view-btn' + (homeView === key ? ' on' : ''), label);
        vb.type = 'button';
        vb.addEventListener('click', function () {
          if (homeView === key) return;
          try { store.kvSet('home_view', key); } catch (eV) { /* 忽略 */ }
          app.rerender();
        });
        return vb;
      }
      vtog.appendChild(viewBtn('list', '列表'));
      vtog.appendChild(viewBtn('grid', '网格'));
      fhead.appendChild(vtog);
      fsec.appendChild(fhead);
      var formWrap = h('div', homeView === 'grid' ? 'form-grid' : 'form-list');
      fsec.appendChild(formWrap);
      for (var fx = 0; fx < activeForms.length; fx++) {
        (function (f) {
          var card = h('button', 'card form-card' + (homeView === 'grid' ? ' grid-card' : ''));
          card.type = 'button';
          var pushInfo = pushedMap[f.id];
          var isPushed = !!(pushInfo && Number(pushInfo.version) === Number(f.version));
          var pushKind = isPushed ? (pushInfo.kind || 'new') : '';
          var top = h('div', 'fc-top');
          top.appendChild(h('span', 'fc-name', f.name || '未命名表单'));
          top.appendChild(h('span', 'fc-ver', 'v' + (Number(f.version) || 1)));
          card.appendChild(top);
          if (f.description) card.appendChild(h('div', 'fc-desc', String(f.description)));
          var stats = formFieldsStats(f);
          var tags = h('div', 'fc-tags');
          if (isPushed) tags.appendChild(h('span', 'chip chip-pushed', pushKind === 'update' ? '管理员更新' : '管理员推送'));
          if (stats.hasImage) tags.appendChild(h('span', 'chip chip-img', '含图片'));
          if (stats.hasFile) tags.appendChild(h('span', 'chip chip-file', '含附件'));
          tags.appendChild(h('span', 'chip', stats.count + ' 个字段'));
          if (f.auto_sync === false) tags.appendChild(h('span', 'chip', '需手动同步'));
          var qLimit = Number(f.quota_limit) || 0;
          var qUsed = Number(f.quota_used) || 0;
          var quotaFull = qLimit > 0 && qUsed >= qLimit;
          if (qLimit > 0) tags.appendChild(h('span', 'chip' + (quotaFull ? ' chip-draft' : ''), '已填报 ' + qUsed + '/' + qLimit + (quotaFull ? '（已满）' : '')));
          var uq = f.unit_quota || null;
          var uqOn = !!(uq && uq.enabled);
          var uqPer = Math.max(1, Math.floor(Number(uq && uq.per_unit) || 1));
          var uqList = [];
          if (uqOn) {
            if (Array.isArray(uq.units) && uq.units.length) uqList = uq.units.map(function (x) { return String(x); });
            else uqList = localUnitNames.slice();
          }
          var uqUsedMap = (uqOn && uq.used && typeof uq.used === 'object') ? uq.used : {};
          var uqFilled = 0, uqFullCount = 0, uqAnyUsed = 0;
          Object.keys(uqUsedMap).forEach(function (k) { if ((Number(uqUsedMap[k]) || 0) > 0) uqAnyUsed++; });
          if (uqOn) {
            for (var uqi = 0; uqi < uqList.length; uqi++) {
              var nu = Number(uqUsedMap[uqList[uqi]]) || 0;
              if (nu > 0) uqFilled++;
              if (nu >= uqPer) uqFullCount++;
            }
            if (uqList.length) {
              var uqAllFull = uqFullCount >= uqList.length;
              tags.appendChild(h('span', 'chip' + (uqAllFull ? ' chip-draft' : ''), '单位 ' + uqFilled + '/' + uqList.length + (uqAllFull ? '（已填满）' : '')));
            } else {
              tags.appendChild(h('span', 'chip', '单位配额 · 已填 ' + uqAnyUsed + ' 家'));
            }
          }
          var unitFull = uqOn && uqList.length > 0 && uqFullCount >= uqList.length;
          var blocked = quotaFull || unitFull;
          if (draftCountByForm[f.id]) tags.appendChild(h('span', 'chip chip-draft', '有草稿 ' + draftCountByForm[f.id]));
          card.appendChild(tags);
          var foot = h('div', 'fc-foot-row');
          if (quotaFull) {
            foot.appendChild(h('span', 'fc-foot-hint', '名额已满（每人限 ' + qLimit + ' 份）'));
            card.disabled = true;
            card.style.opacity = '0.62';
          } else if (unitFull) {
            foot.appendChild(h('span', 'fc-foot-hint', '所有单位均已填满（每单位限 ' + uqPer + ' 份）'));
            card.disabled = true;
            card.style.opacity = '0.62';
          } else {
            foot.appendChild(h('span', 'fc-foot-hint', '点击填写'));
          }
          foot.appendChild(h('span', 'fc-foot-arrow', '›'));
          card.appendChild(foot);
          if (!blocked) {
            card.addEventListener('click', function () {
              if (isPushed) {
                try {
                  delete pushedMap[f.id];
                  store.kvSet('pushed_forms', pushedMap);
                } catch (eP) { /* 忽略 */ }
              }
              if (MF.notices && MF.notices.markFormRead) {
                try { MF.notices.markFormRead(f.id); } catch (eMR) { /* 忽略 */ }
              }
              app.navigate('#/fill?form=' + encodeURIComponent(f.id));
            });
          }
          formWrap.appendChild(card);
        })(activeForms[fx]);
      }
      page.appendChild(fsec);
    }

    /* 空态引导 */
    if (!activeForms.length) {
      page.appendChild(emptyCard(
        'svg',
        drafts.length ? '没有可新建的表单' : '还没有可填写的表单',
        drafts.length
          ? '当前表单可能已被撤回或尚未同步；已有草稿仍可在上方继续填写并提交。也可以重新同步或导入新表单。'
          : '请连接队站主程序同步表单，或导入管理员发来的表单文件 / JSON 文本（导入前需先配对）。',
        [
          { text: '连接主程序同步', cls: 'btn-primary', onClick: function () { app.startSync(); } },
          { text: '导入表单', cls: 'btn-ghost', onClick: function () { app.navigate('#/import'); } }
        ]
      ));
    }

    if (lastAt) {
      page.appendChild(h('div', 'last-sync', '上次同步：' + util.formatTime(lastAt) + (lastSummary ? ' · ' + lastSummary : '')));
    }
    if (store.hasDb()) {
      var stLine = h('div', 'last-sync', '');
      stLine.style.display = 'none';
      page.appendChild(stLine);
      try {
        store.kvGet('station', null).then(function (st) {
          if (!st) return;
          var parts = [];
          if (st.name) parts.push('队站：' + st.name);
          if (st.urls && st.urls.length) parts.push('连接地址：' + st.urls.join(' / '));
          if (st.updated_at) parts.push('更新于 ' + util.formatTime(st.updated_at));
          if (!parts.length) return;
          stLine.textContent = parts.join(' · ');
          stLine.style.display = '';
        }, function () {});
      } catch (eSt) { /* 忽略 */ }
    }
    if (!store.hasDb()) {
      page.appendChild(h('div', 'last-sync', '尚未配对：配对后即可从主程序同步表单并上传记录。'));
    }
    container.appendChild(page);
  };

  /* ================= 待同步 ================= */

  /* ================= 我的记录（待同步 / 已同步合并，支持从主程序拉回） ================= */

  MF.views.records = async function (container, params, seq) {
    var app = MF.app;
    var tab = (params && params.tab === 'synced') ? 'synced' : 'outbox';
    container.textContent = '';
    container.appendChild(ui.loading('加载中…'));
    if (!store.hasDb()) {
      if (!app.isCurrent(seq)) return;
      container.textContent = '';
      var np = h('div', 'page');
      np.appendChild(emptyCard('!', '本机数据未打开', '请先在「设置」中配对，打开本机数据空间。', [
        { text: '去设置', cls: 'btn-primary', onClick: function () { app.navigate('#/settings'); } }
      ]));
      container.appendChild(np);
      return;
    }
    var outbox = [], synced = [], forms = [], lastMinePullAt = '';
    try {
      var res = await Promise.all([
        store.getAll('outbox'),
        store.getAll('synced'),
        store.getAll('forms'),
        store.kvGet('last_mine_pull_at', '')
      ]);
      outbox = res[0] || [];
      synced = res[1] || [];
      forms = res[2] || [];
      lastMinePullAt = res[3] || '';
    } catch (e) {
      if (!app.isCurrent(seq)) return;
      container.textContent = '';
      var ep = h('div', 'page');
      ep.appendChild(ui.errorBox('读取记录失败：' + util.errMsg(e), '重试', function () { app.rerender(); }));
      container.appendChild(ep);
      return;
    }
    if (!app.isCurrent(seq)) return;
    outbox.sort(function (a, b) {
      var x = String(a.created_at || ''), y = String(b.created_at || '');
      if (x < y) return -1;
      if (x > y) return 1;
      var ax = String(a.record_uid || ''), bx = String(b.record_uid || '');
      return ax < bx ? -1 : (ax > bx ? 1 : 0);
    });
    synced.sort(function (a, b) {
      var x = String(a.revised_at || a.synced_at || a.filled_at || ''), y = String(b.revised_at || b.synced_at || b.filled_at || '');
      return x < y ? 1 : (x > y ? -1 : 0);
    });
    var formsById = {};
    for (var fi = 0; fi < forms.length; fi++) {
      if (forms[fi] && forms[fi].id) formsById[forms[fi].id] = forms[fi];
    }
    var names = {};
    for (var ni = 0; ni < outbox.length; ni++) {
      names[outbox[ni].record_uid] = await resolveFormName(formsById, outbox[ni].form_id, outbox[ni].form_version);
    }
    /* 每条记录显示标题：单位名称 > 指定标题字段 > 表单第一个有内容字段 */
    var recTitles = {};
    var titleFieldCache = {};
    for (var oTi = 0; oTi < outbox.length; oTi++) {
      var oTitle = await recordTitleOf(outbox[oTi], formsById, titleFieldCache);
      if (oTitle) recTitles['o:' + outbox[oTi].record_uid] = oTitle;
    }
    for (var sTi = 0; sTi < synced.length; sTi++) {
      var sTitle = await recordTitleOf(synced[sTi], formsById, titleFieldCache);
      if (sTitle) recTitles['s:' + synced[sTi].record_uid] = sTitle;
    }
    if (!app.isCurrent(seq)) return;
    var syncing = !!(MF.state && MF.state.syncing) || MF.sync.isRunning();
    var paired = !!store.pairedIdentity();
    var activeOutboxCount = 0, ignoredOutboxCount = 0;
    for (var oac = 0; oac < outbox.length; oac++) {
      if (outbox[oac] && outbox[oac].status === 'ignored') ignoredOutboxCount++;
      else activeOutboxCount++;
    }

    function doPullMine(btn) {
      if (MF.sync.isRunning()) { ui.toast('正在同步，请稍候再操作', 'info'); return; }
      if (!store.pairedIdentity()) {
        ui.toast('尚未配对，请先到「设置」输入主程序地址和配对码', 'info');
        app.navigate('#/settings');
        return;
      }
      var oldText = btn ? btn.textContent : '';
      if (btn) { btn.disabled = true; btn.textContent = '拉取中…'; }
      MF.sync.pullMine().then(function (n) {
        ui.toast(n ? ('已从主程序拉取我的提交 ' + n + ' 条') : '已是最新，没有需要拉回的记录', n ? 'ok' : 'info');
        app.rerender();
      }).catch(function (e) {
        ui.toast('拉取失败：' + util.errMsg(e), 'err');
        if (btn) { btn.disabled = false; btn.textContent = oldText; }
      });
    }

    container.textContent = '';
    var page = h('div', 'page');
    var head = h('div', 'page-head');
    var hl = h('div', 'ph-left');
    hl.appendChild(h('div', 'ph-title', '我的记录'));
    hl.appendChild(h('div', 'ph-sub', tab === 'outbox'
      ? ('待同步 ' + activeOutboxCount + ' 条' + (ignoredOutboxCount ? ('（已忽略 ' + ignoredOutboxCount + ' 条）') : '') + ' · 按提交时间从早到晚上传，每批最多 10 条且附件 ≤ 40MB')
      : ('已同步 ' + synced.length + ' 条 · 卸载重装 / 换机后配对同步即可从主程序拉回')));
    head.appendChild(hl);
    var syncBtn = h('button', 'btn btn-primary ph-btn', syncing ? '同步中…' : '同步');
    syncBtn.type = 'button';
    syncBtn.disabled = syncing;
    syncBtn.addEventListener('click', function () {
      if (MF.sync.isRunning()) return;
      app.startSync();
    });
    head.appendChild(syncBtn);
    page.appendChild(head);

    var seg = h('div', 'seg-tabs');
    function segBtn(key, label, count) {
      var b = h('button', 'seg-tab' + (tab === key ? ' on' : ''), label + ' ' + count);
      b.type = 'button';
      b.addEventListener('click', function () {
        if (tab === key) return;
        app.navigate('#/records?tab=' + key);
      });
      return b;
    }
    seg.appendChild(segBtn('outbox', '待同步', activeOutboxCount));
    seg.appendChild(segBtn('synced', '已同步', synced.length));
    page.appendChild(seg);

    /* 按表单分组：同一表单的记录归到一组，并可按表单筛选 */
    var filterKey = (params && params.form) ? String(params.form) : (recFormFilter[tab] || 'all');
    var recItems = [];
    if (tab === 'outbox') {
      for (var oi = 0; oi < outbox.length; oi++) {
        var orec = outbox[oi];
        recItems.push({ rec: orec, gid: orec.form_id || '__unknown__', name: names[orec.record_uid] || '未知表单' });
      }
    } else {
      for (var yi = 0; yi < synced.length; yi++) {
        var yrec = synced[yi];
        recItems.push({ rec: yrec, gid: yrec.form_id || '__unknown__', name: yrec.form_name || '未知表单' });
      }
    }
    var groupMap = {}, groupOrder = [];
    for (var gi = 0; gi < recItems.length; gi++) {
      var gIt = recItems[gi];
      var gObj = groupMap[gIt.gid];
      if (!gObj) {
        var gName = (formsById[gIt.gid] && formsById[gIt.gid].name) || gIt.name || '未知表单';
        gObj = { id: gIt.gid, name: String(gName), items: [] };
        groupMap[gIt.gid] = gObj;
        groupOrder.push(gObj);
      }
      gObj.items.push(gIt.rec);
    }
    if (filterKey !== 'all' && !groupMap[filterKey]) filterKey = 'all';
    recFormFilter[tab] = filterKey;
    var visibleGroups = [];
    if (filterKey === 'all') visibleGroups = groupOrder;
    else if (groupMap[filterKey]) visibleGroups.push(groupMap[filterKey]);
    function makeGroupHead(g) {
      var gh = h('div', 'rec-group-head');
      gh.appendChild(h('span', 'rec-group-title', g.name));
      gh.appendChild(h('span', 'rec-group-count', g.items.length + ' 条'));
      return gh;
    }
    if (groupOrder.length > 1) {
      var frow = h('div', 'form-filter-row');
      var filterChip = function (key, label, count) {
        var fb = h('button', 'form-filter-chip' + (filterKey === key ? ' on' : ''), label + ' ' + count);
        fb.type = 'button';
        fb.addEventListener('click', function () {
          if (filterKey === key) return;
          recFormFilter[tab] = key;
          app.navigate('#/records?tab=' + tab + (key === 'all' ? '' : '&form=' + encodeURIComponent(key)));
        });
        return fb;
      };
      frow.appendChild(filterChip('all', '全部', recItems.length));
      for (var fgi = 0; fgi < groupOrder.length; fgi++) {
        frow.appendChild(filterChip(groupOrder[fgi].id, groupOrder[fgi].name, groupOrder[fgi].items.length));
      }
      page.appendChild(frow);
    }

    if (tab === 'outbox') {
      if (syncing) {
        var p = MF.state ? MF.state.syncProgress : null;
        page.appendChild(h('div', 'sync-progress js-sync-progress', p ? ('同步中：第 ' + p.current + ' / ' + p.total + ' 条') : '同步中…'));
      }
      if (!outbox.length) {
        page.appendChild(emptyCard('svg', '没有待同步的记录', '离线填写的表单提交后会先保存在这里；回到队站网络后点击右上角「同步」，或在首页点击待同步横幅即可上传。', [
          { text: '去填写表单', cls: 'btn-primary', onClick: function () { app.navigate('#/home'); } }
        ]));
      } else {
        for (var vg = 0; vg < visibleGroups.length; vg++) {
          var oGroup = visibleGroups[vg];
          var oWrap = h('div', 'rec-group');
          oWrap.appendChild(makeGroupHead(oGroup));
          page.appendChild(oWrap);
          for (var oi2 = 0; oi2 < oGroup.items.length; oi2++) {
            (function (rec) {
            var name = (formsById[rec.form_id] && formsById[rec.form_id].name) || names[rec.record_uid] || '未知表单';
            var card = h('div', 'card ob-item');
            var top = h('div', 'ob-top');
            var tt = h('div', 'ob-title');
            tt.appendChild(h('span', 'ob-name', name));
            tt.appendChild(h('span', 'ver', 'v' + (Number(rec.form_version) || 1)));
            top.appendChild(tt);
            /* 状态配色：蓝=待同步（含同步中 / 修改待同步 / 强制推送），黄=管理员退回或拒收后待编辑，灰=已忽略 */
            var bText = rec.revise ? '修改待同步' : (rec.force_quota ? '待同步 · 强制推送' : '待同步');
            var bCls = 'badge-blue';
            var stCls = 'st-blue';
            if (rec.status === 'ignored') { bText = '已忽略'; bCls = 'badge-muted'; stCls = 'st-gray'; }
            else if (rec.status === 'uploading') { bText = '同步中'; bCls = 'badge-blue'; stCls = 'st-blue'; }
            else if (rec.status === 'returned') { bText = '已退回 · 待编辑'; bCls = 'badge-yellow'; stCls = 'st-yellow'; }
            else if (rec.status === 'rejected') { bText = '被拒绝 · 待修改'; bCls = 'badge-yellow'; stCls = 'st-yellow'; }
            card.className = 'card ob-item ' + stCls;
            top.appendChild(h('span', 'badge ' + bCls, bText));
            card.appendChild(top);
            var oRecTitle = recTitles['o:' + rec.record_uid] || '';
            if (oRecTitle) {
              var oTitleBox = h('div', 'rec-title');
              oTitleBox.appendChild(h('span', '', oRecTitle));
              card.appendChild(oTitleBox);
            }
            card.appendChild(h('div', 'ob-meta', '填报时间：' + (util.formatTime(rec.filled_at) || '—') +
              (rec.revise ? ' · 修改已入库记录（同步后原记录内容更新）' : '') +
              (rec.force_quota && rec.status !== 'ignored' ? ' · 强制推送（管理员将对比前期数据后合并或删除）' : '')));
            if (rec.status === 'ignored') {
              card.appendChild(h('div', 'ob-ignored', '已忽略：不会自动上传，也不计入待同步数量；可点「恢复」重新加入待同步。'));
            } else if (rec.status === 'rejected' || rec.status === 'returned') {
              card.appendChild(h('div', 'ob-reason', (rec.status === 'returned' ? '退回原因：' : '原因：') + (rec.last_error || (rec.revise ? '请编辑后重新同步' : '请编辑后重新同步'))));
            }
            var acts = h('div', 'ob-actions');
            if (rec.status === 'ignored') {
              var restoreBtn = h('button', 'btn btn-ghost', '恢复');
              restoreBtn.type = 'button';
              restoreBtn.disabled = syncing;
              restoreBtn.addEventListener('click', function () {
                if (MF.sync.isRunning()) { ui.toast('正在同步，请稍候再操作', 'info'); return; }
                store.get('outbox', rec.record_uid).then(function (cur) {
                  if (!cur) throw new Error('记录不存在');
                  cur.status = cur.prev_status || 'pending';
                  cur.ignored_at = '';
                  cur.updated_at = util.isoWithOffset(new Date());
                  return store.put('outbox', cur);
                }).then(function () {
                  ui.toast('已恢复为' + (rec.revise ? '修改待同步' : '待同步'), 'ok');
                  app.refreshBadge();
                  app.rerender();
                }).catch(function (e) {
                  ui.toast('恢复失败：' + util.errMsg(e), 'err');
                });
              });
              acts.appendChild(restoreBtn);
            } else {
              var editBtn = h('button', 'btn btn-ghost', '编辑');
              editBtn.type = 'button';
              editBtn.disabled = syncing;
              editBtn.addEventListener('click', function () {
                if (MF.sync.isRunning()) { ui.toast('正在同步，请稍候再操作', 'info'); return; }
                if (MF.notices && MF.notices.markReturnRead) {
                  try { MF.notices.markReturnRead(rec.record_uid); } catch (eMR1) { /* 忽略 */ }
                }
                app.navigate('#/fill?record=' + encodeURIComponent(rec.record_uid));
              });
              var ignoreBtn = h('button', 'btn btn-ghost', '忽略问题');
              ignoreBtn.type = 'button';
              ignoreBtn.disabled = syncing;
              ignoreBtn.addEventListener('click', function () {
                if (MF.sync.isRunning()) { ui.toast('正在同步，请稍候再操作', 'info'); return; }
                var okIg = window.confirm('忽略这条记录的问题吗？\n\n忽略后该记录不再自动上传，也不计入待同步数量，可随时在列表中点「恢复」重新加入待同步。\n表单：' + name);
                if (!okIg) return;
                store.get('outbox', rec.record_uid).then(function (cur) {
                  if (!cur) throw new Error('记录不存在');
                  cur.prev_status = cur.status || 'pending';
                  cur.status = 'ignored';
                  cur.ignored_at = util.isoWithOffset(new Date());
                  cur.updated_at = util.isoWithOffset(new Date());
                  return store.put('outbox', cur);
                }).then(function () {
                  ui.toast('已忽略该记录（可点「恢复」重新加入待同步）', 'ok');
                  app.refreshBadge();
                  app.rerender();
                }).catch(function (e) {
                  ui.toast('忽略失败：' + util.errMsg(e), 'err');
                });
              });
              acts.appendChild(editBtn);
              acts.appendChild(ignoreBtn);
            }
            var delBtn = h('button', 'btn btn-danger-ghost', '删除');
            delBtn.type = 'button';
            delBtn.disabled = syncing;
            delBtn.addEventListener('click', function () {
              if (MF.sync.isRunning()) { ui.toast('正在同步，请稍候再操作', 'info'); return; }
              var extra = rec.revise ? '\n这是对已同步记录的修改，删除后主程序中的原记录保持上次同步内容。' : '';
              var ok = window.confirm('确定删除这条' + (rec.revise ? '修改（待同步）' : '待同步记录') + '吗？\n表单：' + name + '\n填报时间：' + (util.formatTime(rec.filled_at) || '—') + extra + '\n删除后无法恢复。');
              if (!ok) return;
              store.del('outbox', rec.record_uid).then(function () {
                return store.cleanupUnreferenced(store.collectUidsFromData(rec.data));
              }).then(function () {
                ui.toast('已删除', 'ok');
                app.refreshBadge();
                app.rerender();
              }).catch(function (e) {
                ui.toast('删除失败：' + util.errMsg(e), 'err');
              });
            });
            acts.appendChild(delBtn);
            card.appendChild(acts);
            oWrap.appendChild(card);
            })(oGroup.items[oi2]);
          }
        }
      }
    } else {
      var sact = h('div', 'rec-actions');
      var pullBtn = h('button', 'btn btn-ghost', '从主程序拉取我的提交');
      pullBtn.type = 'button';
      pullBtn.disabled = syncing;
      pullBtn.addEventListener('click', function () { doPullMine(pullBtn); });
      sact.appendChild(pullBtn);
      var clearBtn = h('button', 'btn btn-danger-ghost', '清理已同步');
      clearBtn.type = 'button';
      clearBtn.disabled = !synced.length || syncing;
      clearBtn.addEventListener('click', function () {
        if (MF.sync.isRunning()) { ui.toast('正在同步，请稍候再操作', 'info'); return; }
        var ok = window.confirm('确定清理本机所有已同步记录吗？\n只清除本机查看用的记录，不影响主程序已入库的数据；之后可随时重新配对并从主程序拉回。');
        if (!ok) return;
        store.clear('synced').then(function () {
          ui.toast('已清理已同步记录', 'ok');
          app.rerender();
        }).catch(function (e) {
          ui.toast('清理失败：' + util.errMsg(e), 'err');
        });
      });
      sact.appendChild(clearBtn);
      page.appendChild(sact);
      if (lastMinePullAt) page.appendChild(h('div', 'last-sync', '上次从主程序拉取：' + util.formatTime(lastMinePullAt)));
      if (!paired) page.appendChild(h('div', 'last-sync', '尚未配对：完成配对并同步后，可拉回自己在主程序已入库的提交记录。'));

      if (!synced.length) {
        page.appendChild(emptyCard('svg', '还没有已同步的记录', '提交上传成功后会出现在这里；卸载重装或换到新手机后，完成配对并同步（或点上方「从主程序拉取我的提交」）即可经局域网把已提交记录拉回来。', [
          { text: '从主程序拉取', cls: 'btn-primary', onClick: function () { doPullMine(null); } },
          { text: '去填写表单', cls: 'btn-ghost', onClick: function () { app.navigate('#/home'); } }
        ]));
      } else {
        for (var vs = 0; vs < visibleGroups.length; vs++) {
          var sGroup = visibleGroups[vs];
          var sWrap = h('div', 'rec-group');
          sWrap.appendChild(makeGroupHead(sGroup));
          page.appendChild(sWrap);
          for (var si = 0; si < sGroup.items.length; si++) {
            (function (rec) {
            var card = h('button', 'card sy-item st-green');
            card.type = 'button';
            var top = h('div', 'sy-top');
            var tt = h('div', 'ob-title');
            tt.appendChild(h('span', 'ob-name', rec.form_name || '未知表单'));
            tt.appendChild(h('span', 'ver', 'v' + (Number(rec.form_version) || 1)));
            top.appendChild(tt);
            var sRight = h('span', 'sy-right');
            if (Number(rec.conflict) === 1 || Number(rec.quota_conflict) === 1) {
              sRight.appendChild(h('span', 'badge badge-yellow', '配额冲突'));
            } else if (Number(rec.pending) === 1 && rec.flags !== 'deleted') {
              sRight.appendChild(h('span', 'badge badge-yellow', '待处理'));
            }
            sRight.appendChild(h('span', 'badge badge-green', '已同步'));
            sRight.appendChild(h('span', 'sy-no', rec.record_id !== null && rec.record_id !== undefined ? ('#' + rec.record_id) : '#—'));
            top.appendChild(sRight);
            card.appendChild(top);
            var sRecTitle = recTitles['s:' + rec.record_uid] || '';
            if (sRecTitle) {
              var sTitleBox = h('div', 'rec-title');
              sTitleBox.appendChild(h('span', '', sRecTitle));
              card.appendChild(sTitleBox);
            }
            card.appendChild(h('div', 'sy-meta', '填报时间：' + (util.formatTime(rec.filled_at) || '—') +
              (rec.revised_at ? (' · 修改时间：' + (util.formatTime(rec.revised_at) || '—')) : '')));
            card.appendChild(h('div', 'sy-meta', '接收时间：' + (util.formatTime(rec.synced_at) || '—') +
              (rec.from_server ? ' · 来自主程序' : '')));
            var latest = formsById[rec.form_id];
            if (latest && (Number(latest.version) || 0) > (Number(rec.form_version) || 0) && !latest.withdrawn) {
              card.appendChild(h('div', 'sy-meta', '表单已更新到 v' + latest.version + '，点开可查看版本对比并编辑'));
            }
            if (Number(rec.conflict) === 1 || Number(rec.quota_conflict) === 1) {
              card.appendChild(h('div', 'sy-flag', '强制推送：同一单位已有前期数据，等待管理员对比前期数据后合并或删除（处理结果会在下次同步更新）'));
            } else if (Number(rec.pending) === 1 && rec.flags !== 'deleted') {
              card.appendChild(h('div', 'sy-flag', '等待管理员确认入库（确认后计入正式记录）'));
            }
            if (rec.flags === 'deleted') {
              card.appendChild(h('div', 'sy-flag', '主程序记录已移入回收站或删除（此处保留最后一次接收内容）'));
            } else if (rec.flags === 'conflict') {
              card.appendChild(h('div', 'sy-flag', '内容冲突：服务端已有相同编号但内容不同的记录，已保留主程序内容'));
            }
            if (rec.snapshot_fallback) {
              card.appendChild(h('div', 'sy-flag', '缺少原版本表单快照，查看或编辑时可能不完整'));
            }
            card.addEventListener('click', function () {
              if (MF.notices && MF.notices.markReturnRead) {
                try { MF.notices.markReturnRead(rec.record_uid); } catch (eMR2) { /* 忽略 */ }
              }
              app.navigate('#/detail?uid=' + encodeURIComponent(rec.record_uid));
            });
            sWrap.appendChild(card);
            })(sGroup.items[si]);
          }
        }
      }
    }
    container.appendChild(page);
  };

  /* 兼容旧路由：待同步 / 已同步都进入合并后的「我的记录」 */
  MF.views.outbox = function (container, params, seq) {
    return MF.views.records(container, Object.assign({}, params || {}, { tab: 'outbox' }), seq);
  };
  MF.views.synced = function (container, params, seq) {
    return MF.views.records(container, Object.assign({}, params || {}, { tab: 'synced' }), seq);
  };

  /* ================= 记录详情（只读） ================= */

  function renderReadonlyValue(field, value) {
    var box = h('div', 'dt-value');
    var t = field ? ftypeOf(field.type) : 'text';
    if (t === 'image' || t === 'file') {
      var list = Array.isArray(value) ? value : [];
      var word = t === 'image' ? '张图片' : '个附件';
      box.appendChild(h('div', 'dt-att-count', '共 ' + list.length + ' ' + word));
      if (list.length) {
        var names = h('div', 'att-names');
        for (var i = 0; i < list.length; i++) {
          var m = list[i];
          var nm = (m && typeof m === 'object' && m.name) ? String(m.name) : ('附件 ' + (i + 1));
          var sz = (m && typeof m === 'object' && m.size) ? '（' + util.formatSize(m.size) + '）' : '';
          names.appendChild(h('div', 'att-name', '· ' + nm + sz));
        }
        box.appendChild(names);
      }
      return box;
    }
    if (t === 'unit') {
      var u = (value && typeof value === 'object') ? value : {};
      var lines = [];
      if (u.name) lines.push({ k: '', v: String(u.name), cls: 'dt-unit-name' });
      if (u.address) lines.push({ k: '地址：', v: String(u.address) });
      if (u.contact) lines.push({ k: '联系人：', v: String(u.contact) });
      if (u.phone) lines.push({ k: '电话：', v: String(u.phone) });
      if (!lines.length) {
        box.appendChild(h('span', 'dt-empty', '（空）'));
        return box;
      }
      for (var j = 0; j < lines.length; j++) {
        var ln = h('div', 'dt-line' + (lines[j].cls ? ' ' + lines[j].cls : ''));
        if (lines[j].k) ln.appendChild(h('span', 'dt-line-k', lines[j].k));
        ln.appendChild(h('span', '', lines[j].v));
        box.appendChild(ln);
      }
      return box;
    }
    if (t === 'checkbox' || t === 'multiselect') {
      var arr = Array.isArray(value) ? value : [];
      if (!arr.length) {
        box.appendChild(h('span', 'dt-empty', '（空）'));
        return box;
      }
      box.appendChild(h('span', '', arr.map(function (x) { return String(x); }).join('、')));
      return box;
    }
    if (value === null || value === undefined || value === '') {
      box.appendChild(h('span', 'dt-empty', '（空）'));
      return box;
    }
    if (typeof value === 'object') {
      box.appendChild(h('span', '', JSON.stringify(value)));
      return box;
    }
    box.appendChild(h('span', '', String(value)));
    return box;
  }

  MF.views.detail = async function (container, params, seq) {
    var app = MF.app;
    container.textContent = '';
    container.appendChild(ui.loading('加载中…'));
    var uid = params && params.uid ? String(params.uid) : '';
    var rec = null;
    var snap = null;
    var latestForm = null;
    if (uid && store.hasDb()) {
      try {
        rec = await store.get('synced', uid);
        if (rec) {
          snap = await store.getSnapshot(rec.form_id, rec.form_version);
          try { latestForm = await store.get('forms', rec.form_id); } catch (eL) { latestForm = null; }
        }
      } catch (e) { rec = null; }
    }
    if (!app.isCurrent(seq)) return;
    container.textContent = '';
    var page = h('div', 'page');
    if (!rec) {
      page.appendChild(emptyCard('svg', '记录不存在', '这条已同步记录可能已被清理，或链接已失效。可到「我的记录 → 已同步」从主程序重新拉取。', [
        { text: '返回我的记录', cls: 'btn-primary', onClick: function () { app.navigate('#/records?tab=synced'); } }
      ]));
      container.appendChild(page);
      return;
    }
    if (MF.notices && MF.notices.markReturnRead) {
      try { MF.notices.markReturnRead(rec.record_uid); } catch (eMRd) { /* 忽略 */ }
    }
    var headCard = h('div', 'card dt-head');
    var htop = h('div', 'sy-top');
    var htitle = h('div', 'ob-title');
    htitle.appendChild(h('span', 'dt-name', rec.form_name || (snap && snap.name) || '未知表单'));
    htitle.appendChild(h('span', 'ver', 'v' + (Number(rec.form_version) || (snap && snap.version) || 1)));
    htop.appendChild(htitle);
    htop.appendChild(h('span', 'sy-no', rec.record_id !== null && rec.record_id !== undefined ? ('#' + rec.record_id) : '#—'));
    headCard.appendChild(htop);
    var dtFieldsForTitle = (snap && Array.isArray(snap.fields)) ? snap.fields : ((latestForm && Array.isArray(latestForm.fields)) ? latestForm.fields : []);
    var dtRecTitle = recordTitleFromFields(rec, dtFieldsForTitle);
    if (dtRecTitle) {
      var dtTitleBox = h('div', 'dt-rec-title');
      dtTitleBox.appendChild(h('span', '', dtRecTitle));
      headCard.appendChild(dtTitleBox);
    }
    headCard.appendChild(h('div', 'sy-meta', '填报时间：' + (util.formatTime(rec.filled_at) || '—')));
    headCard.appendChild(h('div', 'sy-meta', '接收时间：' + (util.formatTime(rec.synced_at) || '—')));
    if (rec.revised_at) headCard.appendChild(h('div', 'sy-meta', '最近修改：' + (util.formatTime(rec.revised_at) || '—')));
    if (rec.flags === 'deleted') {
      headCard.appendChild(h('div', 'sy-flag', '该记录已被管理员移入回收站或删除，仍可查看最后接收的内容，不能继续编辑。'));
    } else if (rec.flags === 'conflict') {
      headCard.appendChild(h('div', 'sy-flag', '内容冲突：主程序已有相同编号但内容不同的记录，已保留主程序内容。'));
    }
    if (rec.snapshot_fallback) {
      headCard.appendChild(h('div', 'sy-flag', '缺少原版本表单快照，字段显示或编辑对比可能不完整。'));
    }
    if (rec.pending) {
      headCard.appendChild(h('div', 'sy-flag', '主程序已收件，等待管理员确认入库（待确认状态仍可编辑修改）。'));
    }
    var newer = latestForm && (Number(latestForm.version) || 0) > (Number(rec.form_version) || 0) && !latestForm.withdrawn;
    if (newer) {
      headCard.appendChild(h('div', 'sy-flag sy-flag-info', '表单已更新到 v' + latestForm.version + '（该记录基于 v' + rec.form_version + '）；编辑时可查看版本对比并按最新表单修改。'));
    }
    page.appendChild(headCard);

    var data = (rec.data && typeof rec.data === 'object') ? rec.data : {};
    var fields = (snap && Array.isArray(snap.fields)) ? snap.fields : [];
    var seen = {};
    var detailCard = h('div', 'card dt-card');
    for (var i = 0; i < fields.length; i++) {
      var field = fields[i];
      if (!field || !field.id) continue;
      seen[field.id] = true;
      var row = h('div', 'dt-row');
      row.appendChild(h('div', 'dt-label', field.label || field.id));
      row.appendChild(renderReadonlyValue(field, data[field.id]));
      detailCard.appendChild(row);
    }
    var extraKeys = Object.keys(data);
    for (var k = 0; k < extraKeys.length; k++) {
      var key = extraKeys[k];
      if (seen[key]) continue;
      var row2 = h('div', 'dt-row');
      row2.appendChild(h('div', 'dt-label', key));
      row2.appendChild(renderReadonlyValue(null, data[key]));
      detailCard.appendChild(row2);
    }
    if (!fields.length && !extraKeys.length) {
      detailCard.appendChild(h('div', 'dt-empty', '该记录没有保存字段内容。'));
    }
    page.appendChild(detailCard);

    if (!snap) {
      page.appendChild(h('div', 'last-sync', '提示：本机未找到该记录对应的表单快照，以上按提交数据原样显示。'));
    }
    var acts = h('div', 'dt-actions');
    if (rec.flags !== 'deleted') {
      var editBtn = h('button', 'btn btn-primary btn-block', newer ? '编辑记录（查看版本对比）' : '编辑记录');
      editBtn.type = 'button';
      editBtn.addEventListener('click', function () {
        if (MF.sync.isRunning()) { ui.toast('正在同步，请稍候再编辑', 'info'); return; }
        app.navigate('#/fill?synced=' + encodeURIComponent(rec.record_uid));
      });
      acts.appendChild(editBtn);
    }
    var back = h('button', 'btn btn-ghost btn-block', '返回我的记录');
    back.type = 'button';
    back.addEventListener('click', function () { app.navigate('#/records?tab=synced'); });
    acts.appendChild(back);
    page.appendChild(acts);
    container.appendChild(page);
  };

  /* ================= 待办与消息（主程序待办同步 / 退回与提醒消息） ================= */

  async function mergeImportedUnits(units) {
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
    /* 导入 JSON 的单位库已脱敏（仅 id+名称）：清空 units_hash，下次局域网同步时从主程序刷新完整单位库详情 */
    try { await store.kvSet('units_hash', ''); } catch (e2) { /* 忽略 */ }
    return merged.length;
  }

  MF.views.messages = async function (container, params, seq) {
    var app = MF.app;
    container.textContent = '';
    container.appendChild(ui.loading('加载中…'));
    if (!store.hasDb()) {
      if (!app.isCurrent(seq)) return;
      container.textContent = '';
      var np = h('div', 'page');
      np.appendChild(emptyCard('!', '本机数据未打开', '请先在「设置」中配对，打开本机数据空间。', [
        { text: '去设置', cls: 'btn-primary', onClick: function () { app.navigate('#/settings'); } }
      ]));
      container.appendChild(np);
      return;
    }
    try { if (MF.notices && MF.notices.markDoneTodoRead) await MF.notices.markDoneTodoRead(); } catch (eMdr) { /* 忽略 */ }
    var todos = [], notices = [];
    try {
      var res = await Promise.all([store.kvGet('todos', []), MF.notices.load()]);
      todos = Array.isArray(res[0]) ? res[0] : [];
      notices = Array.isArray(res[1]) ? res[1] : [];
    } catch (e) {
      if (!app.isCurrent(seq)) return;
      container.textContent = '';
      var ep = h('div', 'page');
      ep.appendChild(ui.errorBox('读取待办与消息失败：' + util.errMsg(e), '重试', function () { app.rerender(); }));
      container.appendChild(ep);
      return;
    }
    if (!app.isCurrent(seq)) return;
    todos.sort(function (a, b) {
      if (!!a.done !== !!b.done) return a.done ? 1 : -1;
      var da = a.due_at || '9999-12-31', db = b.due_at || '9999-12-31';
      if (da !== db) return da < db ? -1 : 1;
      return (Number(b.id) || 0) - (Number(a.id) || 0);
    });
    var undone = 0;
    for (var ti = 0; ti < todos.length; ti++) if (!todos[ti].done) undone++;
    var unread = 0;
    for (var ni = 0; ni < notices.length; ni++) if (!notices[ni].read) unread++;
    var today = util.todayStr();
    var paired = !!store.pairedIdentity();
    var doneCount = todos.length - undone;
    var savedTab = (MF.state && (MF.state.messagesTodoTab === 'done' || MF.state.messagesTodoTab === 'undone')) ? MF.state.messagesTodoTab : '';
    var todoTab = savedTab || ((undone > 0 || doneCount === 0) ? 'undone' : 'done');
    if (todoTab === 'undone' && undone === 0 && doneCount > 0) todoTab = 'done';
    else if (todoTab === 'done' && doneCount === 0 && undone > 0) todoTab = 'undone';
    if (MF.state) MF.state.messagesTodoTab = todoTab;

    function syncTodosNow(btn) {
      if (MF.sync.isRunning()) { ui.toast('正在同步，请稍候再操作', 'info'); return; }
      var ident = store.pairedIdentity();
      if (!ident) { ui.toast('尚未配对，请先在设置中输入配对码', 'info'); app.navigate('#/settings'); return; }
      var oldText = btn ? btn.textContent : '';
      if (btn) { btn.disabled = true; btn.textContent = '同步中…'; }
      var base = ident.server_url ? String(ident.server_url).replace(/\/+$/, '') : String(MF.api.defaultServerUrl() || '').replace(/\/+$/, '');
      MF.sync.syncTodos(ident, base, ident.token, { popup: true, system: true }).then(function (items) {
        ui.toast('待办已同步' + (items ? ('（' + items.length + ' 条）') : ''), 'ok');
        app.rerender();
      }).catch(function (e) {
        ui.toast('同步待办失败：' + util.errMsg(e), 'err');
        if (btn) { btn.disabled = false; btn.textContent = oldText; }
      });
    }

    function toggleTodo(td, btn) {
      if (!td || btn.disabled) return;
      var target = !td.done;
      btn.disabled = true;
      btn.textContent = '保存中…';
      MF.sync.setTodoDone(td.id, target).then(function (r) {
        try { if (MF.notices && MF.notices.markTodoRead) MF.notices.markTodoRead(td.id); } catch (eTm) { /* 忽略 */ }
        if (r && r.synced) {
          ui.toast(target ? '已完成待办：' + (td.title || '') : '已取消完成，待办恢复为未完成', 'ok');
        } else {
          ui.toast((target ? '已完成待办：' : '已取消完成：') + (td.title || '') + '，已保存在本地，将在同步时自动发送', 'ok', 3200);
        }
        app.rerender();
      }).catch(function (e) {
        ui.toast('更新待办失败：' + util.errMsg(e), 'err');
        btn.disabled = false;
        btn.textContent = target ? '标记完成' : '取消完成';
      });
    }

    container.textContent = '';
    var page = h('div', 'page');
    var head = h('div', 'page-head');
    var hl = h('div', 'ph-left');
    hl.appendChild(h('div', 'ph-title', '待办与消息'));
    hl.appendChild(h('div', 'ph-sub', '待办 ' + undone + ' 条未完成 · 消息 ' + unread + ' 条未读'));
    head.appendChild(hl);
    var syncBtn = h('button', 'btn btn-primary ph-btn', '同步待办');
    syncBtn.type = 'button';
    syncBtn.disabled = !paired;
    syncBtn.addEventListener('click', function () { syncTodosNow(syncBtn); });
    head.appendChild(syncBtn);
    page.appendChild(head);
    if (!paired) {
      page.appendChild(h('div', 'last-sync', '尚未配对：完成配对并同步后即可接收主程序待办事项与退回通知。'));
    }

    var secT = h('div', 'sec');
    secT.appendChild(h('div', 'sec-title', '待办事项（未完成 ' + undone + ' / 已完成 ' + doneCount + ' / 共 ' + todos.length + '）'));
    if (!todos.length) {
      secT.appendChild(h('div', 'card empty-search', '暂无待办事项。管理员在主程序「队员填报 → 待办事项」发布后会同步到这里，并弹窗 / 系统通知提醒。'));
    } else {
      var tabBar = h('div', 'seg-tabs todo-tabs');
      var tabDefs = [['undone', '未完成（' + undone + '）'], ['done', '已完成（' + doneCount + '）']];
      for (var tbi = 0; tbi < tabDefs.length; tbi++) {
        (function (def) {
          var tb = h('button', 'seg-tab' + (todoTab === def[0] ? ' on' : ''), def[1]);
          tb.type = 'button';
          tb.setAttribute('data-todo-tab', def[0]);
          tb.addEventListener('click', function () {
            if (MF.state) MF.state.messagesTodoTab = def[0];
            app.rerender();
          });
          tabBar.appendChild(tb);
        })(tabDefs[tbi]);
      }
      secT.appendChild(tabBar);
      var shownTodos = [];
      for (var ti2 = 0; ti2 < todos.length; ti2++) {
        if (todoTab === 'done' ? !!todos[ti2].done : !todos[ti2].done) shownTodos.push(todos[ti2]);
      }
      if (!shownTodos.length) {
        secT.appendChild(h('div', 'card empty-search', todoTab === 'done' ? '还没有已完成的待办事项。' : '没有未完成的待办事项。'));
      }
      for (var i = 0; i < shownTodos.length; i++) {
        (function (td) {
          var card = h('div', 'card todo-item' + (td.done ? ' is-done' : ''));
          card.addEventListener('click', function (ev) {
            var tg = ev && ev.target;
            if (tg && tg.closest && tg.closest('button')) return;
            if (MF.notices && MF.notices.markTodoRead) {
              MF.notices.markTodoRead(td.id).then(function (n) { if (n) app.rerender(); }).catch(function () { /* 忽略 */ });
            }
          });
          var top = h('div', 'todo-top');
          top.appendChild(h('div', 'todo-title', td.title || '待办事项'));
          var badgeTxt = td.done ? (td.done_pending ? '已完成 · 待同步' : '已完成') : (td.due_at && td.due_at < today ? '已逾期' : (td.due_at === today ? '今天截止' : '待办'));
          var badgeCls = td.done ? (td.done_pending ? 'badge-yellow' : 'badge-ok') : (td.due_at && td.due_at <= today ? 'badge-rejected' : 'badge-pending');
          top.appendChild(h('span', 'badge ' + badgeCls, badgeTxt));
          card.appendChild(top);
          if (td.content) card.appendChild(h('div', 'todo-content', String(td.content)));
          var metas = [];
          if (td.due_at) metas.push('截止日期：' + td.due_at + (td.due_at && td.due_at < today && !td.done ? '（已逾期）' : ''));
          if (td.done && td.done_at) metas.push('完成时间：' + (util.formatTime(td.done_at) || '—'));
          if (!metas.length) metas.push(td.done ? '已完成' : '未设置截止日期');
          card.appendChild(h('div', 'todo-meta', metas.join(' · ')));
          if (td.done && td.done_pending) {
            card.appendChild(h('div', 'todo-meta todo-meta-pending', '完成状态已保存在本机，回到队站网络同步时自动发送回执'));
          }
          var btn = h('button', 'btn ' + (td.done ? 'btn-ghost' : 'btn-primary') + ' todo-btn', td.done ? '取消完成' : '标记完成');
          btn.type = 'button';
          btn.disabled = false;
          btn.addEventListener('click', function () { toggleTodo(td, btn); });
          card.appendChild(btn);
          secT.appendChild(card);
        })(shownTodos[i]);
      }
    }
    page.appendChild(secT);

    var secN = h('div', 'sec');
    var nhead = h('div', 'sec-head-row');
    nhead.appendChild(h('div', 'sec-title', '消息通知（未读 ' + unread + ' / 共 ' + notices.length + '）'));
    if (unread > 0) {
      var markAll = h('button', 'btn btn-ghost btn-mini', '全部已读');
      markAll.type = 'button';
      markAll.addEventListener('click', function () {
        MF.notices.markAllRead().then(function () {
          ui.toast('已全部标记为已读', 'ok');
          app.rerender();
        }).catch(function (e) { ui.toast('操作失败：' + util.errMsg(e), 'err'); });
      });
      nhead.appendChild(markAll);
    }
    secN.appendChild(nhead);
    if (!notices.length) {
      secN.appendChild(h('div', 'card empty-search', '暂无消息。管理员退回记录、推送或更新表单、发布云端公告、发布新待办时，会在这里留下记录并弹窗提醒。'));
    } else {
      for (var j = 0; j < notices.length; j++) {
        (function (nt) {
          var card = h('button', 'card notice-item' + (nt.read ? ' is-read' : ''));
          card.type = 'button';
          var top = h('div', 'notice-top');
          var tLabel = '提醒', tCls = 'badge-muted';
          if (nt.type === 'return') { tLabel = '退回'; tCls = 'badge-rejected'; }
          else if (nt.type === 'todo') { tLabel = '待办'; tCls = 'badge-info'; }
          else if (nt.type === 'form') { tLabel = '表单'; tCls = 'badge-form'; }
          else if (nt.type === 'announce') { tLabel = '公告'; tCls = 'badge-announce'; }
          top.appendChild(h('span', 'badge ' + tCls, tLabel));
          top.appendChild(h('span', 'notice-title', nt.title || '提醒'));
          if (!nt.read) top.appendChild(h('span', 'notice-dot', '●'));
          card.appendChild(top);
          if (nt.body) card.appendChild(h('div', 'notice-body', String(nt.body)));
          card.appendChild(h('div', 'notice-time', util.formatTime(nt.created_at) || ''));
          card.addEventListener('click', function () {
            var p = (MF.notices.markNoticeRead ? MF.notices.markNoticeRead(nt) : MF.notices.markRead(nt.id));
            p.then(function () {
              if (nt.type === 'return' && nt.record_uid) {
                app.navigate('#/records?tab=outbox');
              } else if (nt.type === 'form') {
                app.navigate('#/home');
              } else {
                app.rerender();
              }
            }).catch(function () { app.rerender(); });
          });
          secN.appendChild(card);
        })(notices[j]);
      }
    }
    page.appendChild(secN);
    container.appendChild(page);
  };

  /* ================= 搜索（已同步 / 待同步 / 草稿 / 表单） ================= */

  function flattenSearchData(data) {
    var parts = [];
    function walk(v) {
      if (v === null || v === undefined) return;
      if (Array.isArray(v)) {
        for (var i = 0; i < v.length; i++) walk(v[i]);
        return;
      }
      if (typeof v === 'object') {
        var hit = false;
        if (v.name) { parts.push(String(v.name)); hit = true; }
        if (v.address) { parts.push(String(v.address)); hit = true; }
        if (v.contact) { parts.push(String(v.contact)); hit = true; }
        if (v.phone) { parts.push(String(v.phone)); hit = true; }
        if (!hit) {
          Object.keys(v).forEach(function (k) { walk(v[k]); });
        }
        return;
      }
      var s = util.trim(String(v));
      if (s) parts.push(s);
    }
    walk(data);
    return parts.join(' ');
  }

  function searchSnippet(entry, tokens) {
    var src = entry.dataText || entry.meta || '';
    if (!src) return '';
    var lower = src.toLowerCase();
    var idx = -1;
    for (var i = 0; i < tokens.length; i++) {
      var p = lower.indexOf(tokens[i]);
      if (p >= 0) { idx = p; break; }
    }
    if (idx < 0) {
      if (src.length <= 90) return src;
      return src.slice(0, 90) + '…';
    }
    var start = Math.max(0, idx - 28);
    var end = Math.min(src.length, idx + 70);
    return (start > 0 ? '…' : '') + src.slice(start, end) + (end < src.length ? '…' : '');
  }

  MF.views.search = async function (container, params, seq) {
    var app = MF.app;
    container.textContent = '';
    container.appendChild(ui.loading('加载中…'));
    if (!store.hasDb()) {
      if (!app.isCurrent(seq)) return;
      container.textContent = '';
      var np = h('div', 'page');
      np.appendChild(emptyCard('!', '本机数据未打开', '请先在「设置」中配对，打开本机数据空间后再搜索记录。', [
        { text: '去设置', cls: 'btn-primary', onClick: function () { app.navigate('#/settings'); } }
      ]));
      container.appendChild(np);
      return;
    }
    var synced = [], outbox = [], drafts = [], forms = [];
    try {
      var res = await Promise.all([
        store.getAll('synced'),
        store.getAll('outbox'),
        store.getAll('drafts'),
        store.getAll('forms')
      ]);
      synced = res[0] || [];
      outbox = res[1] || [];
      drafts = res[2] || [];
      forms = res[3] || [];
    } catch (e) {
      if (!app.isCurrent(seq)) return;
      container.textContent = '';
      var ep = h('div', 'page');
      ep.appendChild(ui.errorBox('读取本地数据失败：' + util.errMsg(e), '重试', function () { app.rerender(); }));
      container.appendChild(ep);
      return;
    }
    if (!app.isCurrent(seq)) return;
    var formsById = {};
    for (var fi = 0; fi < forms.length; fi++) {
      if (forms[fi] && forms[fi].id) formsById[forms[fi].id] = forms[fi];
    }
    var entries = [];
    for (var si = 0; si < synced.length; si++) {
      var sr = synced[si];
      if (!sr || !sr.record_uid) continue;
      var sdata = flattenSearchData(sr.data || {});
      entries.push({
        group: 'synced', groupLabel: '已同步', badgeCls: 'badge-ok',
        title: sr.form_name || '未知表单',
        meta: (sr.record_id !== null && sr.record_id !== undefined ? ('#' + sr.record_id + ' · ') : '') +
          'v' + (Number(sr.form_version) || 1) + ' · 填报 ' + (util.formatTime(sr.filled_at) || '—') +
          (sr.revised_at ? ' · 修改 ' + (util.formatTime(sr.revised_at) || '—') : ''),
        dataText: sdata,
        hay: [sr.form_name || '', sr.record_id == null ? '' : sr.record_id, sr.record_uid || '', sdata,
          sr.filled_at || '', sr.revised_at || ''].join(' ').toLowerCase(),
        date: String(sr.revised_at || sr.synced_at || sr.filled_at || ''),
        target: '#/detail?uid=' + encodeURIComponent(sr.record_uid)
      });
    }
    for (var oi = 0; oi < outbox.length; oi++) {
      var or = outbox[oi];
      if (!or || !or.record_uid) continue;
      var oname = await resolveFormName(formsById, or.form_id, or.form_version);
      var odata = flattenSearchData(or.data || {});
      var ost = or.status === 'ignored' ? '已忽略' : (or.status === 'returned' ? '管理员退回' : (or.status === 'rejected' ? '被拒绝' : (or.revise ? '修改已同步（待同步）' : (or.force_quota ? '待同步（强制推送）' : '待同步'))));
      entries.push({
        group: 'outbox', groupLabel: (or.status === 'ignored' ? '已忽略' : '待同步'), badgeCls: (or.status === 'ignored' ? 'badge-muted' : 'badge-blue'),
        title: oname || '未知表单',
        meta: 'v' + (Number(or.form_version) || 1) + ' · ' + ost + ' · 填报 ' + (util.formatTime(or.filled_at) || '—'),
        dataText: odata,
        hay: [oname || '', or.record_uid || '', odata, or.last_error || '', or.filled_at || ''].join(' ').toLowerCase(),
        date: String(or.updated_at || or.created_at || or.filled_at || ''),
        target: '#/fill?record=' + encodeURIComponent(or.record_uid)
      });
    }
    for (var di = 0; di < drafts.length; di++) {
      var dr = drafts[di];
      if (!dr || !dr.draft_id) continue;
      var dname = await resolveFormName(formsById, dr.form_id, dr.form_version);
      var ddata = flattenSearchData(dr.data || {});
      entries.push({
        group: 'drafts', groupLabel: '草稿', badgeCls: 'badge-muted',
        title: dname || '未知表单',
        meta: 'v' + (Number(dr.form_version) || 1) + ' · 最近保存 ' + (util.formatTime(dr.updated_at || dr.created_at) || '—'),
        dataText: ddata,
        hay: [dname || '', ddata, dr.updated_at || ''].join(' ').toLowerCase(),
        date: String(dr.updated_at || dr.created_at || ''),
        target: '#/fill?draft=' + encodeURIComponent(dr.draft_id)
      });
    }
    for (var ti = 0; ti < forms.length; ti++) {
      var tfm = forms[ti];
      if (!tfm || !tfm.id) continue;
      var flabels = [];
      var flds = Array.isArray(tfm.fields) ? tfm.fields : [];
      for (var fj = 0; fj < flds.length; fj++) {
        var fd = flds[fj];
        if (!fd) continue;
        flabels.push(fd.label || fd.id || '');
        if (fd.help) flabels.push(fd.help);
        if (Array.isArray(fd.options)) flabels = flabels.concat(fd.options.map(String));
      }
      var fdesc = flabels.join(' ');
      entries.push({
        group: 'forms', groupLabel: '表单', badgeCls: 'badge-info',
        title: tfm.name || '未命名表单',
        meta: 'v' + (Number(tfm.version) || 1) + ' · ' + flds.length + ' 个字段' + (tfm.withdrawn ? ' · 已撤回' : ' · 点击填写'),
        dataText: [tfm.description || '', fdesc].filter(function (x) { return !!x; }).join(' · '),
        hay: [tfm.name || '', tfm.description || '', fdesc].join(' ').toLowerCase(),
        date: String(tfm.updated_at || tfm.published_at || ''),
        target: tfm.withdrawn ? '#/records?tab=outbox' : ('#/fill?form=' + encodeURIComponent(tfm.id))
      });
    }
    var groupOrder = { synced: 0, outbox: 1, drafts: 2, forms: 3 };
    entries.sort(function (a, b) {
      if (groupOrder[a.group] !== groupOrder[b.group]) return groupOrder[a.group] - groupOrder[b.group];
      var x = a.date || '', y = b.date || '';
      return x < y ? 1 : (x > y ? -1 : 0);
    });

    var activeFilter = (params && params.f && groupOrder[params.f] !== undefined) ? params.f : 'all';
    var query = params && params.q ? String(params.q) : '';

    container.textContent = '';
    var page = h('div', 'page');
    page.appendChild(h('div', 'ph-title', '搜索'));
    page.appendChild(h('div', 'ph-sub', '搜索已同步、待同步、草稿记录和表单（单位名称、检查内容、表单名、记录编号等）'));

    var sbox = h('div', 'search-box');
    var inp = h('input', 'inp search-inp');
    inp.type = 'search';
    inp.placeholder = '输入关键词，如单位名称 / 检查内容 / 表单名 / 记录编号';
    inp.value = query;
    inp.setAttribute('enterkeyhint', 'search');
    var clearX = h('button', 'search-clear', '×');
    clearX.type = 'button';
    clearX.setAttribute('aria-label', '清空');
    clearX.style.display = query ? '' : 'none';
    sbox.appendChild(inp);
    sbox.appendChild(clearX);
    page.appendChild(sbox);

    var filters = [
      { key: 'all', label: '全部' },
      { key: 'synced', label: '已同步' },
      { key: 'outbox', label: '待同步' },
      { key: 'drafts', label: '草稿' },
      { key: 'forms', label: '表单' }
    ];
    var fwrap = h('div', 'search-filters');
    var chipEls = {};
    var counts = { all: entries.length, synced: 0, outbox: 0, drafts: 0, forms: 0 };
    entries.forEach(function (e) { if (counts[e.group] !== undefined) counts[e.group]++; });
    filters.forEach(function (ft) {
      var c = h('button', 'search-chip' + (activeFilter === ft.key ? ' on' : ''), ft.label + ' ' + counts[ft.key]);
      c.type = 'button';
      c.addEventListener('click', function () {
        activeFilter = ft.key;
        Object.keys(chipEls).forEach(function (k) { chipEls[k].classList.toggle('on', k === ft.key); });
        runSearch();
      });
      chipEls[ft.key] = c;
      fwrap.appendChild(c);
    });
    page.appendChild(fwrap);

    var summary = h('div', 'search-summary', '');
    page.appendChild(summary);
    var resultBox = h('div', 'search-results');
    page.appendChild(resultBox);
    container.appendChild(page);

    var searchTimer = null;
    function runSearch() {
      var raw = util.trim(inp.value);
      var tokens = raw.toLowerCase().split(/\s+/).filter(function (x) { return !!x; });
      clearX.style.display = raw ? '' : 'none';
      resultBox.textContent = '';
      var matched = [];
      for (var i = 0; i < entries.length; i++) {
        var e = entries[i];
        if (activeFilter !== 'all' && e.group !== activeFilter) continue;
        var ok = true;
        for (var j = 0; j < tokens.length; j++) {
          if (e.hay.indexOf(tokens[j]) < 0) { ok = false; break; }
        }
        if (ok) matched.push(e);
      }
      summary.textContent = raw
        ? ('匹配 ' + matched.length + ' 条' + (activeFilter !== 'all' ? (' · ' + filters.filter(function (x) { return x.key === activeFilter; })[0].label) : ''))
        : ('共 ' + matched.length + ' 条本地数据' + (activeFilter !== 'all' ? (' · ' + filters.filter(function (x) { return x.key === activeFilter; })[0].label) : '') + '（输入关键词筛选）');
      if (!matched.length) {
        resultBox.appendChild(h('div', 'card empty-search', raw ? ('没有找到与「' + raw + '」匹配的记录') : '暂无可搜索的数据'));
        return;
      }
      var maxShow = 120;
      var shown = matched.slice(0, maxShow);
      for (var k = 0; k < shown.length; k++) {
        (function (entry) {
          var card = h('button', 'card sr-item');
          card.type = 'button';
          var top = h('div', 'sr-top');
          top.appendChild(h('span', 'badge ' + entry.badgeCls, entry.groupLabel));
          top.appendChild(h('span', 'sr-title', entry.title));
          top.appendChild(h('span', 'sr-arrow', '›'));
          card.appendChild(top);
          card.appendChild(h('div', 'sr-meta', entry.meta));
          var snip = searchSnippet(entry, tokens);
          if (snip) card.appendChild(h('div', 'sr-snippet', snip));
          card.addEventListener('click', function () {
            if (MF.notices && MF.notices.markForTarget) {
              try { MF.notices.markForTarget(entry.target); } catch (eNS) { /* 忽略 */ }
            }
            app.navigate(entry.target);
          });
          resultBox.appendChild(card);
        })(shown[k]);
      }
      if (matched.length > maxShow) {
        resultBox.appendChild(h('div', 'last-sync', '仅显示前 ' + maxShow + ' 条，请输入更精确的关键词'));
      }
    }
    inp.addEventListener('input', function () {
      if (searchTimer) clearTimeout(searchTimer);
      searchTimer = setTimeout(function () { searchTimer = null; runSearch(); }, 120);
    });
    inp.addEventListener('search', function () { runSearch(); });
    clearX.addEventListener('click', function () {
      inp.value = '';
      runSearch();
      try { inp.focus(); } catch (e) {}
    });
    runSearch();
  };

  /* ================= 单位库（查看 / 搜索 / 手动新增本机单位） ================= */

  var unitFilter = '';

  function unitMatches(u, q) {
    if (!q) return true;
    var s = [u.name, u.address, u.contact, u.phone, u.license_code, u.note].map(function (x) { return String(x == null ? '' : x); }).join('\n').toLowerCase();
    return s.indexOf(q) >= 0;
  }

  MF.views.units = async function (container, params, seq) {
    var app = MF.app;
    container.textContent = '';
    container.appendChild(ui.loading('加载中…'));
    if (!store.hasDb()) {
      if (!app.isCurrent(seq)) return;
      container.textContent = '';
      var np = h('div', 'page');
      np.appendChild(emptyCard('!', '本机数据未打开', '请先在「设置」中配对，打开本机数据空间后再查看与维护单位库。', [
        { text: '去设置', cls: 'btn-primary', onClick: function () { app.navigate('#/settings'); } }
      ]));
      container.appendChild(np);
      return;
    }
    var units = [];
    try {
      units = (await store.getAll('units')) || [];
    } catch (e) {
      if (!app.isCurrent(seq)) return;
      container.textContent = '';
      var ep = h('div', 'page');
      ep.appendChild(ui.errorBox('读取单位库失败：' + util.errMsg(e), '重试', function () { app.rerender(); }));
      container.appendChild(ep);
      return;
    }
    if (!app.isCurrent(seq)) return;
    units = units.filter(function (u) { return !!(u && u.name); });
    units.sort(function (a, b) {
      var x = String(a.name || ''), y = String(b.name || '');
      try { return x.localeCompare(y, 'zh-Hans-CN'); } catch (e0) { return x < y ? -1 : (x > y ? 1 : 0); }
    });
    var localCount = 0;
    for (var i = 0; i < units.length; i++) if (units[i].local) localCount++;

    container.textContent = '';
    var page = h('div', 'page');
    var head = h('div', 'page-head units-head');
    var hl = h('div', 'ph-left');
    hl.appendChild(h('div', 'ph-title', '单位库'));
    var licCount = 0;
    for (var li = 0; li < units.length; li++) if (units[li].license_code) licCount++;
    hl.appendChild(h('div', 'ph-sub', '共 ' + units.length + ' 家' + (localCount ? (' · 手动 ' + localCount + ' 家') : '') + (licCount ? (' · 含执照代码 ' + licCount + ' 家') : '') + ' · 手动新增会自动同步到主程序'));
    head.appendChild(hl);
    var hbtns = h('div', 'head-btns');
    var ocrBtn = h('button', 'btn btn-ghost ph-btn', '识别营业执照');
    ocrBtn.type = 'button';
    ocrBtn.addEventListener('click', function () { startOcr(null); });
    hbtns.appendChild(ocrBtn);
    var addBtn = h('button', 'btn btn-primary ph-btn', '新增单位');
    addBtn.type = 'button';
    addBtn.addEventListener('click', function () { openUnitForm(null); });
    hbtns.appendChild(addBtn);
    head.appendChild(hbtns);
    page.appendChild(head);

    var searchWrap = h('div', 'units-search');
    var searchInp = h('input', 'inp');
    searchInp.type = 'search';
    searchInp.placeholder = '搜索单位名称 / 执照代码 / 地址 / 联系人';
    searchInp.value = unitFilter;
    searchWrap.appendChild(searchInp);
    page.appendChild(searchWrap);

    var listBox = h('div', 'unit-list-box');
    page.appendChild(listBox);

    /* 营业执照 OCR：选择/拍摄图片 → 原生离线识别 → 解析名称、营业执照代码、地址 */
    var ocrInput = h('input', 'file-hidden');
    ocrInput.type = 'file';
    ocrInput.accept = 'image/*';
    page.appendChild(ocrInput);
    var ocrTarget = null;
    function ocrAvailable() {
      return !!(MF.licenseOcr && MF.licenseOcr.isAvailable && MF.licenseOcr.isAvailable());
    }
    function startOcr(target) {
      if (!ocrAvailable()) {
        ui.toast('营业执照识别仅支持安卓客户端（App）；网页版请手动填写单位信息', 'info', 3200);
        return;
      }
      ocrTarget = target || null;
      try { ocrInput.click(); } catch (eOc) { ui.toast('无法打开图片选择：' + util.errMsg(eOc), 'err'); }
    }
    function triggerUnitsSync() {
      try {
        if (!store.pairedIdentity || !store.pairedIdentity()) return;
        if (!MF.sync || MF.sync.isRunning()) return;
        setTimeout(function () {
          try { MF.sync.run({ manual: false }).catch(function () { /* 忽略 */ }); } catch (eS) { /* 忽略 */ }
        }, 90);
      } catch (eS0) { /* 忽略 */ }
    }
    async function doLicenseOcr(file, target) {
      var osheet = null;
      var statusEl = target && target.statusEl ? target.statusEl : null;
      if (!statusEl) {
        osheet = ui.openSheet('识别营业执照');
        statusEl = h('div', 'ocr-status', '正在识别营业执照，请稍候…');
        osheet.body.appendChild(statusEl);
        osheet.body.appendChild(h('div', 'ocr-tip', '通过拍摄或从相册选择营业执照图片，自动提取单位名称、营业执照代码（统一社会信用代码）和地址；识别完成后请核对再保存。'));
      } else {
        statusEl.textContent = '正在识别营业执照，请稍候…';
      }
      try {
        var res = await MF.licenseOcr.recognizeImage(file);
        var pr = (res && res.parsed) || {};
        if (osheet) osheet.close();
        if (!pr.name && !pr.code) {
          if (statusEl) statusEl.textContent = '';
          ui.toast('未能从图片中识别出单位名称或营业执照代码，请重试或手动填写', 'err', 3600);
          return;
        }
        if (target && target.apply) {
          target.apply(pr);
        } else {
          openUnitForm(null, { prefill: pr, ocr: true });
        }
      } catch (e) {
        if (osheet) osheet.close();
        if (statusEl) statusEl.textContent = '识别失败：' + util.errMsg(e);
        ui.toast('识别失败：' + util.errMsg(e), 'err', 3600);
      }
    }
    ocrInput.addEventListener('change', function () {
      var file = ocrInput.files && ocrInput.files[0];
      ocrInput.value = '';
      if (!file) return;
      var target = ocrTarget;
      ocrTarget = null;
      doLicenseOcr(file, target);
    });

    function openUnitForm(existing, opts) {
      opts = opts || {};
      var prefill = opts.prefill || null;
      var sheet = ui.openSheet(existing ? '编辑单位' : '新增单位');
      var body = sheet.body;
      body.appendChild(h('div', 'set-hint', '手动新增的单位保存在本机（标记「手动」），保存后会自动同步提交到主程序单位库；同步和云端更新不会覆盖它，填写表单时可直接选择。'));
      if (opts.ocr) {
        body.appendChild(h('div', 'ocr-note', '已从营业执照识别并填入，请核对（识别可能有误，可直接修改）后保存。'));
      }
      var ocrRow = h('div', 'ocr-row');
      var ocrBtn2 = h('button', 'btn btn-ghost btn-mini', '营业执照识别（拍摄 / 相册）');
      ocrBtn2.type = 'button';
      var ocrStat = h('span', 'ocr-inline-status', '');
      ocrRow.appendChild(ocrBtn2);
      ocrRow.appendChild(ocrStat);
      body.appendChild(ocrRow);
      function field(label, id, value, placeholder, required) {
        var wrap = h('div', 'unit-form-field set-field');
        var lb = h('label', 'set-label', label + (required ? ' *' : ''));
        lb.setAttribute('for', id);
        wrap.appendChild(lb);
        var inp = h('input', 'inp');
        inp.id = id;
        inp.type = 'text';
        inp.placeholder = placeholder || '';
        inp.value = value || '';
        wrap.appendChild(inp);
        body.appendChild(wrap);
        return inp;
      }
      var nameInp = field('单位名称', 'unitName', existing ? existing.name : ((prefill && prefill.name) || ''), '请输入单位名称（必填）', true);
      var licenseInp = field('营业执照代码（统一社会信用代码）', 'unitLicense', existing ? (existing.license_code || '') : ((prefill && prefill.code) || ''), '选填，可由营业执照识别自动填入');
      var contactInp = field('联系人', 'unitContact', existing ? (existing.contact || '') : '', '选填');
      var phoneInp = field('联系电话', 'unitPhone', existing ? (existing.phone || '') : '', '选填');
      var addrInp = field('地址', 'unitAddress', existing ? (existing.address || '') : ((prefill && prefill.address) || ''), '选填');
      ocrBtn2.addEventListener('click', function () {
        startOcr({
          statusEl: ocrStat,
          apply: function (pr) {
            if (pr && pr.name) nameInp.value = pr.name;
            if (pr && pr.code) licenseInp.value = pr.code;
            if (pr && pr.address && !util.trim(addrInp.value)) addrInp.value = pr.address;
            ocrStat.textContent = '已识别填入，请核对';
            ui.toast('已识别并填入，请核对后保存', 'ok');
          }
        });
      });
      var errBox = h('div', 'set-result err');
      body.appendChild(errBox);
      var saveBtn = h('button', 'btn btn-primary btn-block', existing ? '保存修改' : '保存单位');
      saveBtn.type = 'button';
      body.appendChild(saveBtn);
      saveBtn.addEventListener('click', async function () {
        if (saveBtn.disabled) return;
        var name = util.trim(nameInp.value);
        if (!name) { errBox.textContent = '请输入单位名称'; try { nameInp.focus(); } catch (e0) { /* 忽略 */ } return; }
        if (name.length > 60) { errBox.textContent = '单位名称不能超过 60 个字'; return; }
        var oldName = existing ? String(existing.name || '') : '';
        for (var x = 0; x < units.length; x++) {
          var other = units[x];
          if (!other || !other.name) continue;
          if (other.name === name && other.name !== oldName) {
            errBox.textContent = '单位库中已存在同名单位：' + name;
            return;
          }
        }
        var licenseCode = util.trim(licenseInp.value).replace(/\s+/g, '').toUpperCase().slice(0, 40);
        var rec = {
          name: name,
          id: existing && existing.id !== undefined ? existing.id : null,
          address: util.trim(addrInp.value),
          contact: util.trim(contactInp.value),
          phone: util.trim(phoneInp.value),
          license_code: licenseCode,
          note: existing && existing.note ? String(existing.note) : '',
          local: true,
          updated_at: util.isoWithOffset(new Date())
        };
        saveBtn.disabled = true;
        try {
          if (existing && oldName && oldName !== name) await store.del('units', oldName);
          await store.put('units', rec);
          sheet.close();
          ui.toast(existing ? '已保存单位「' + name + '」（正在同步到主程序…）' : '已新增单位「' + name + '」（正在同步到主程序…）', 'ok');
          triggerUnitsSync();
          app.rerender();
        } catch (e) {
          saveBtn.disabled = false;
          errBox.textContent = '保存失败：' + util.errMsg(e);
        }
      });
    }

    function paintList() {
      listBox.textContent = '';
      var q = util.trim(unitFilter).toLowerCase();
      var shown = [];
      for (var k = 0; k < units.length; k++) {
        if (unitMatches(units[k], q)) shown.push(units[k]);
      }
      if (!shown.length) {
        listBox.appendChild(h('div', 'card empty-search', q ? ('没有找到与「' + util.trim(unitFilter) + '」匹配的单位') : '单位库为空：可点「新增单位」手动添加，或回到队站网络同步主程序单位库。'));
        return;
      }
      for (var j = 0; j < shown.length; j++) {
        (function (u) {
          var card = h('div', 'card unit-item-card');
          var hd = h('div', 'u-head');
          hd.appendChild(h('div', 'u-name', u.name));
          var chips = h('span', 'u-chips');
          if (u.local) chips.appendChild(h('span', 'badge badge-blue', '手动'));
          hd.appendChild(chips);
          card.appendChild(hd);
          var subs = [];
          if (u.license_code) subs.push('营业执照代码：' + u.license_code);
          if (u.address) subs.push('地址：' + u.address);
          var l2 = [];
          if (u.contact) l2.push('联系人：' + u.contact);
          if (u.phone) l2.push('电话：' + u.phone);
          if (l2.length) subs.push(l2.join(' · '));
          if (u.note) subs.push('备注：' + u.note);
          if (subs.length) card.appendChild(h('div', 'u-sub', subs.join('\n')));
          if (u.local) {
            var acts = h('div', 'u-acts');
            var editBtn = h('button', 'btn btn-ghost', '编辑');
            editBtn.type = 'button';
            editBtn.addEventListener('click', function () { openUnitForm(u); });
            acts.appendChild(editBtn);
            var delBtn = h('button', 'btn btn-danger-ghost', '删除');
            delBtn.type = 'button';
            delBtn.addEventListener('click', function () {
              if (!window.confirm('确定删除手动新增的单位「' + u.name + '」吗？\n已填写保存的记录不受影响。')) return;
              store.del('units', u.name).then(function () {
                ui.toast('已删除单位「' + u.name + '」', 'ok');
                app.rerender();
              }).catch(function (e) {
                ui.toast('删除失败：' + util.errMsg(e), 'err');
              });
            });
            acts.appendChild(delBtn);
            card.appendChild(acts);
          }
          listBox.appendChild(card);
        })(shown[j]);
      }
    }
    searchInp.addEventListener('input', function () {
      unitFilter = searchInp.value || '';
      paintList();
    });
    paintList();
    container.appendChild(page);
  };

  /* ================= 导入表单 ================= */

  function readTextFromFile(file) {
    if (file && typeof file.text === 'function') {
      return file.text().catch(function () { return readByReader(file); });
    }
    return readByReader(file);
  }

  function readByReader(file) {
    return new Promise(function (resolve, reject) {
      try {
        var reader = new FileReader();
        reader.onload = function () { resolve(String(reader.result || '')); };
        reader.onerror = function () { reject(new Error('文件读取失败')); };
        reader.readAsText(file, 'utf-8');
      } catch (e) {
        reject(new Error('文件读取失败：' + util.errMsg(e)));
      }
    });
  }

  MF.views['import'] = async function (container, params, seq) {
    var app = MF.app;
    container.textContent = '';
    var page = h('div', 'page');

    if (!store.hasDb()) {
      page.appendChild(emptyCard('!', '导入前需要先配对', '导入的表单要保存在当前队员的本机数据空间里，请先到「设置」输入主程序地址和配对码完成配对（导入本身不需要联网）。', [
        { text: '去设置配对', cls: 'btn-primary', onClick: function () { app.navigate('#/settings'); } }
      ]));
      container.appendChild(page);
      return;
    }

    var current = null; /* { plan, source } */
    var fileName = '';

    /* 选择文件 */
    var card1 = h('div', 'card');
    card1.appendChild(h('div', 'card-title', '选择表单文件'));
    var fileInput = h('input', 'file-hidden');
    fileInput.type = 'file';
    fileInput.accept = '.json,.xform.json,application/json';
    var pickBtn = h('button', 'btn btn-ghost btn-block', '选择文件');
    pickBtn.type = 'button';
    pickBtn.addEventListener('click', function () { fileInput.click(); });
    card1.appendChild(pickBtn);
    card1.appendChild(fileInput);
    card1.appendChild(h('div', 'set-hint', '支持主程序导出的 .xform.json 表单包，或旧式模板 JSON（.json）。'));
    page.appendChild(card1);

    /* 粘贴 JSON */
    var card2 = h('div', 'card');
    card2.appendChild(h('div', 'card-title', '或粘贴 JSON 文本'));
    var textarea = h('textarea', 'inp ta imp-textarea');
    textarea.rows = 6;
    textarea.placeholder = '把管理员发来的表单 JSON 粘贴到这里…';
    textarea.setAttribute('spellcheck', 'false');
    card2.appendChild(textarea);
    /* 从链接拉取：支持单个表单 JSON 与云端 bundle（GitHub 公开 raw / 私库 API / 发布链接等） */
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
    var urlInp = h('input', 'inp');
    urlInp.type = 'url';
    urlInp.placeholder = '或粘贴表单 JSON / 云端 bundle 链接（GitHub raw / API / 默认云端地址）';
    card2.appendChild(urlInp);
    var urlTok = h('input', 'inp');
    urlTok.type = 'password';
    urlTok.placeholder = '访问令牌（可选；私库填只读 PAT，仅保存在本机）';
    card2.appendChild(urlTok);
    var urlHint = h('div', 'set-hint', '默认地址来自上次使用 / 队站主程序 / APK 内置；团队默认仓库优先使用 APK 内置访问令牌，自定义私库可填只读令牌（令牌加密保存在本机，填了令牌会自动改用 GitHub API 拉取）。');
    card2.appendChild(urlHint);
    var urlBtn = h('button', 'btn btn-ghost btn-block', '从链接拉取');
    urlBtn.type = 'button';
    urlBtn.addEventListener('click', function () {
      var u = util.trim(urlInp.value);
      if (!u) { MF.ui.toast('请先填写表单 JSON 链接', 'info'); return; }
      if (!/^https?:\/\//i.test(u)) { MF.ui.toast('链接需以 http:// 或 https:// 开头', 'err'); return; }
      urlBtn.disabled = true;
      urlBtn.textContent = '拉取中…';
      var tok = util.trim(urlTok.value);
      try {
        localStorage.setItem('fill_import_url', u);
        localStorage.setItem('fill_import_token', util.encodeCloudToken(tok));
      } catch (e0) { /* 忽略本机存储失败 */ }
      var headers = {};
      var fetchUrl = u;
      if (tok) {
        headers['Authorization'] = 'Bearer ' + tok;
        if (/raw\.githubusercontent\.com/i.test(u)) fetchUrl = toGithubApiUrl(u);
      }
      if (fetchUrl.indexOf('api.github.com') >= 0) headers['Accept'] = 'application/vnd.github.raw';
      fetch(fetchUrl, { headers: headers }).then(function (resp) {
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        return resp.text();
      }).then(function (txt) {
        textarea.value = txt;
        hidePreview();
        fileName = '';
        return doPreview(txt, 'link');
      }).catch(function (e) {
        MF.ui.toast('拉取失败：' + util.errMsg(e), 'err');
      }).then(function () {
        urlBtn.disabled = false;
        urlBtn.textContent = '从链接拉取';
      });
    });
    card2.appendChild(urlBtn);
    /* 默认云端地址 / 令牌预填：上次使用 → 队站主程序云端设置 → APK 内置（window.XFDefaultCloudUrl / Token） */
    var savedImportUrl = '';
    var savedImportTok = '';
    try {
      savedImportUrl = String(localStorage.getItem('fill_import_url') || '').trim();
      savedImportTok = util.decodeCloudToken(localStorage.getItem('fill_import_token') || '');
    } catch (e2) { savedImportUrl = ''; savedImportTok = ''; }
    function applyImportDefaults(st) {
      var defUrl = '';
      var defTok = '';
      try { defUrl = String(window.XFDefaultCloudUrl || '').trim(); } catch (e0) { defUrl = ''; }
      try { defTok = String(window.XFDefaultCloudToken || '').trim(); } catch (e1) { defTok = ''; }
      var stUrl = (st && st.cloud_url) ? String(st.cloud_url).trim() : '';
      var curUrl = urlInp.value || savedImportUrl || stUrl || defUrl || '';
      if (!urlInp.value) urlInp.value = curUrl;
      if (!urlTok.value) {
        var useDef = defTok && (!curUrl || (!!defUrl && util.sameCloudTarget(curUrl, defUrl)) || (!!stUrl && util.sameCloudTarget(curUrl, stUrl)));
        urlTok.value = useDef ? defTok : (savedImportTok || defTok || '');
      }
    }
    if (store.hasDb()) {
      applyImportDefaults(null);
      try {
        store.kvGet('station', null).then(function (st) {
          if (!app.isCurrent(seq)) return;
          if (!savedImportUrl && st && st.cloud_url) urlInp.value = String(st.cloud_url);
        }, function () {});
      } catch (eSt) { /* 忽略 */ }
    }
    var parseBtn = h('button', 'btn btn-primary btn-block', '解析预览');
    parseBtn.type = 'button';
    card2.appendChild(parseBtn);
    page.appendChild(card2);

    var previewBox = h('div', 'imp-preview-box');
    page.appendChild(previewBox);
    container.appendChild(page);

    function hidePreview() {
      current = null;
      previewBox.textContent = '';
      previewBox.className = 'imp-preview-box';
    }

    function sourceLabel(source) {
      if (source === 'file') return '文件' + (fileName ? '（' + fileName + '）' : '');
      if (source === 'link') return '链接拉取';
      return '粘贴';
    }

    function paintPreview(plan, source, info) {
      previewBox.textContent = '';
      previewBox.className = 'imp-preview-box has-content';
      var card = h('div', 'card imp-preview');
      var head = h('div', 'imp-head');
      head.appendChild(h('div', 'imp-name', plan.form.name || '未命名表单'));
      var badgeCls = info.kind === 'new' ? 'badge-ok' : (info.kind === 'update' ? 'badge-info' : 'badge-muted');
      head.appendChild(h('span', 'badge ' + badgeCls, info.text));
      card.appendChild(head);

      var grid = h('div', 'imp-grid');
      function addRow(label, value) {
        grid.appendChild(h('div', 'imp-grid-label', label));
        grid.appendChild(h('div', 'imp-grid-val', value));
      }
      addRow('版本', 'v' + plan.form.version);
      addRow('字段数', plan.fieldCount + ' 个');
      var atts = [];
      if (plan.hasImage) atts.push('含图片');
      if (plan.hasFile) atts.push('含附件');
      addRow('图片/附件', atts.length ? atts.join('、') : '无');
      addRow('单位数', plan.unitCount + ' 个');
      addRow('来源', sourceLabel(source));
      addRow('表单 ID', plan.form.id);
      card.appendChild(grid);

      card.appendChild(h('div', 'imp-note ' + (info.canImport ? 'imp-note-ok' : 'imp-note-warn'), info.text + '。' + (info.hint || '')));
      if (plan.form.description) card.appendChild(h('div', 'imp-desc', String(plan.form.description)));

      var doBtn = h('button', 'btn btn-primary btn-block', info.canImport ? '确认导入' : '无需导入');
      doBtn.type = 'button';
      doBtn.disabled = !info.canImport;
      doBtn.addEventListener('click', function () {
        if (!current) return;
        doImport(current.plan, current.source, doBtn);
      });
      card.appendChild(doBtn);
      previewBox.appendChild(card);
    }

    function paintBundlePreview(cur) {
      previewBox.textContent = '';
      previewBox.className = 'imp-preview-box has-content';
      var b = cur.bundle;
      var card = h('div', 'card imp-preview');
      var head = h('div', 'imp-head');
      head.appendChild(h('div', 'imp-name', '云端表单包' + (b.station ? '（' + b.station + '）' : '')));
      var canN = 0;
      for (var ci = 0; ci < cur.plans.length; ci++) {
        if (cur.plans[ci].info.canImport) canN++;
      }
      head.appendChild(h('span', 'badge ' + (canN ? 'badge-ok' : 'badge-muted'), canN ? ('可导入 ' + canN + ' 个') : '已是最新'));
      card.appendChild(head);

      var grid = h('div', 'imp-grid');
      function addRow(label, value) {
        grid.appendChild(h('div', 'imp-grid-label', label));
        grid.appendChild(h('div', 'imp-grid-val', value));
      }
      addRow('表单数', cur.plans.length + ' 个');
      addRow('单位数', ((b.units || []).length) + ' 个');
      if (b.exported_at) addRow('导出时间', util.formatTime ? util.formatTime(b.exported_at) : String(b.exported_at));
      addRow('来源', sourceLabel(cur.source));
      for (var i = 0; i < cur.plans.length; i++) {
        var item = cur.plans[i];
        var label = '表单 ' + (i + 1);
        var val = (item.plan.form.name || '未命名表单') + ' v' + item.plan.form.version + ' · ' + item.info.text;
        if (item.plan.form.unit_quota && item.plan.form.unit_quota.enabled) {
          val += ' · 每单位限 ' + (Number(item.plan.form.unit_quota.per_unit) || 1) + ' 份';
        }
        addRow(label, val);
      }
      card.appendChild(grid);
      card.appendChild(h('div', 'imp-note ' + (canN ? 'imp-note-ok' : 'imp-note-warn'),
        canN ? '确认后按版本导入可更新的表单，并合并单位库快照（仅保存在本机）；旧版本快照仍保留。' : '本机已是最新版本，无需重复导入。'));

      var doBtn = h('button', 'btn btn-primary btn-block', canN ? ('确认导入 ' + canN + ' 个表单') : '无需导入');
      doBtn.type = 'button';
      doBtn.disabled = !canN;
      doBtn.addEventListener('click', function () {
        if (!current) return;
        doImportBundle(current, doBtn);
      });
      card.appendChild(doBtn);
      previewBox.appendChild(card);
    }

    async function doPreview(text, source) {
      var res = MF.importer.parseAnyText(text, source);
      if (!res.ok) {
        hidePreview();
        var eb = h('div', 'card imp-err');
        eb.appendChild(h('div', 'imp-err-title', '无法导入'));
        eb.appendChild(h('div', 'imp-err-msg', res.message));
        previewBox.appendChild(eb);
        ui.toast(res.message, 'err');
        return;
      }
      if (res.bundle) {
        var plans = [];
        for (var bi = 0; bi < res.bundle.plans.length; bi++) {
          var bplan = res.bundle.plans[bi];
          var blocal = null;
          try { blocal = await store.get('forms', bplan.form.id); } catch (eB) { blocal = null; }
          plans.push({ plan: bplan, info: MF.importer.comparePlan(bplan, blocal) });
        }
        if (!app.isCurrent(seq)) return;
        current = { kind: 'bundle', bundle: res.bundle, plans: plans, source: source };
        paintBundlePreview(current);
        return;
      }
      var local = null;
      try { local = await store.get('forms', res.plan.form.id); } catch (e) { local = null; }
      if (!app.isCurrent(seq)) return;
      var info = MF.importer.comparePlan(res.plan, local);
      current = { kind: 'single', plan: res.plan, source: source };
      paintPreview(res.plan, source, info);
    }

    async function doImport(plan, source, btn) {
      btn.disabled = true;
      var oldText = btn.textContent;
      btn.textContent = '导入中…';
      try {
        var local = null;
        try { local = await store.get('forms', plan.form.id); } catch (e) { local = null; }
        var info = MF.importer.comparePlan(plan, local);
        if (!info.canImport) {
          paintPreview(plan, source, info);
          ui.toast(info.text, 'info');
          return;
        }
        var now = util.isoWithOffset(new Date());
        var rec = Object.assign({}, plan.form, {
          withdrawn: false,
          source: source === 'file' ? 'file' : 'code',
          updated_at: now
        });
        await store.put('forms', rec);
        await store.put('form_versions', MF.importer.snapshotOf(plan.form));
        if (plan.units && plan.units.length) {
          await mergeImportedUnits(plan.units); /* 保留本地已有详情；JSON 仅 id+名称，下次同步从主程序补齐 */
        }
        ui.toast('导入成功：' + plan.form.name + ' v' + plan.form.version, 'ok');
        app.navigate('#/home');
      } catch (e) {
        ui.toast('导入失败：' + util.errMsg(e), 'err');
        btn.disabled = false;
        btn.textContent = oldText;
      }
    }

    async function doImportBundle(cur, btn) {
      btn.disabled = true;
      var oldText = btn.textContent;
      btn.textContent = '导入中…';
      try {
        var b = cur.bundle;
        var now = util.isoWithOffset(new Date());
        var n = 0;
        var latestCount = 0;
        for (var i = 0; i < cur.plans.length; i++) {
          var item = cur.plans[i];
          var local = null;
          try { local = await store.get('forms', item.plan.form.id); } catch (e) { local = null; }
          var info = MF.importer.comparePlan(item.plan, local);
          if (!info.canImport) {
            latestCount++;
            continue;
          }
          var src = cur.source === 'file' ? 'file' : (cur.source === 'link' ? 'cloud' : 'code');
          var rec = Object.assign({}, item.plan.form, { withdrawn: false, source: src, updated_at: now });
          await store.put('forms', rec);
          await store.put('form_versions', MF.importer.snapshotOf(item.plan.form));
          n++;
        }
        if (b.units && b.units.length) {
          await mergeImportedUnits(b.units);
        }
        if (!n) {
          ui.toast('没有可导入的表单（本机已是最新）', 'info');
          btn.disabled = false;
          btn.textContent = oldText;
          return;
        }
        ui.toast('已导入 ' + n + ' 个表单' + (b.units && b.units.length ? ('，单位库 ' + b.units.length + ' 家') : ''), 'ok');
        app.navigate('#/home');
      } catch (e) {
        ui.toast('导入失败：' + util.errMsg(e), 'err');
        btn.disabled = false;
        btn.textContent = oldText;
      }
    }

    /* 从分享 / 其他应用打开 JSON：进入导入页后直接填入并弹出解析预览 */
    if (MF.state && MF.state.pendingShareImport) {
      var shImp = MF.state.pendingShareImport;
      MF.state.pendingShareImport = null;
      fileName = shImp.name || '分享的文件.json';
      textarea.value = shImp.text || '';
      hidePreview();
      try { doPreview(textarea.value, 'file'); } catch (eSh) { ui.toast('导入分享文件失败：' + util.errMsg(eSh), 'err'); }
    }

    fileInput.addEventListener('change', function () {
      var file = fileInput.files && fileInput.files[0];
      fileInput.value = '';
      if (!file) return;
      fileName = file.name || '表单文件';
      readTextFromFile(file).then(function (text) {
        if (!text || !util.trim(text)) {
          ui.toast('文件内容为空', 'err');
          return;
        }
        textarea.value = text;
        return doPreview(text, 'file');
      }).catch(function (e) {
        ui.toast('读取文件失败：' + util.errMsg(e), 'err');
      });
    });

    textarea.addEventListener('input', function () {
      if (current) hidePreview();
    });

    parseBtn.addEventListener('click', function () {
      var text = textarea.value;
      if (!util.trim(text)) {
        ui.toast('请先选择表单文件或粘贴 JSON 文本', 'info');
        return;
      }
      hidePreview();
      fileName = '';
      doPreview(text, 'code');
    });
  };
})();

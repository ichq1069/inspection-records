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
    var forms = [], drafts = [], outbox = [], units = [], lastAt = '', lastSummary = '';
    if (store.hasDb()) {
      try {
        var res = await Promise.all([
          store.getAll('forms'),
          store.getAll('drafts'),
          store.getAll('outbox'),
          store.kvGet('last_sync_at', ''),
          store.kvGet('last_sync_summary', ''),
          store.getAll('units')
        ]);
        forms = res[0] || [];
        drafts = res[1] || [];
        outbox = res[2] || [];
        lastAt = res[3] || '';
        lastSummary = res[4] || '';
        units = res[5] || [];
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
    var outboxCount = outbox.length;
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
        app.navigate('#/outbox');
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
    actions.appendChild(syncBtn);
    actions.appendChild(impBtn);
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
      fsec.appendChild(h('div', 'sec-title', '可填报表单（' + activeForms.length + '）'));
      for (var fx = 0; fx < activeForms.length; fx++) {
        (function (f) {
          var card = h('button', 'card form-card');
          card.type = 'button';
          var top = h('div', 'fc-top');
          top.appendChild(h('span', 'fc-name', f.name || '未命名表单'));
          top.appendChild(h('span', 'fc-ver', 'v' + (Number(f.version) || 1)));
          card.appendChild(top);
          if (f.description) card.appendChild(h('div', 'fc-desc', String(f.description)));
          var stats = formFieldsStats(f);
          var tags = h('div', 'fc-tags');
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
              app.navigate('#/fill?form=' + encodeURIComponent(f.id));
            });
          }
          fsec.appendChild(card);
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

  MF.views.outbox = async function (container, params, seq) {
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
    var list = [], forms = [];
    try {
      var res = await Promise.all([store.getAll('outbox'), store.getAll('forms')]);
      list = res[0] || [];
      forms = res[1] || [];
    } catch (e) {
      if (!app.isCurrent(seq)) return;
      container.textContent = '';
      var ep = h('div', 'page');
      ep.appendChild(ui.errorBox('读取待同步记录失败：' + util.errMsg(e), '重试', function () { app.rerender(); }));
      container.appendChild(ep);
      return;
    }
    if (!app.isCurrent(seq)) return;
    list.sort(function (a, b) {
      var x = String(a.created_at || ''), y = String(b.created_at || '');
      if (x < y) return -1;
      if (x > y) return 1;
      var ax = String(a.record_uid || ''), bx = String(b.record_uid || '');
      return ax < bx ? -1 : (ax > bx ? 1 : 0);
    });
    var formsById = {};
    for (var fi = 0; fi < forms.length; fi++) {
      if (forms[fi] && forms[fi].id) formsById[forms[fi].id] = forms[fi];
    }
    var names = {};
    for (var ni = 0; ni < list.length; ni++) {
      names[list[ni].record_uid] = await resolveFormName(formsById, list[ni].form_id, list[ni].form_version);
    }
    if (!app.isCurrent(seq)) return;
    var syncing = !!(MF.state && MF.state.syncing) || MF.sync.isRunning();

    container.textContent = '';
    var page = h('div', 'page');
    var head = h('div', 'page-head');
    var hl = h('div', 'ph-left');
    hl.appendChild(h('div', 'ph-title', '待同步 ' + list.length + ' 条'));
    hl.appendChild(h('div', 'ph-sub', '按提交时间从早到晚上传，每批最多 10 条且附件 ≤ 40MB'));
    head.appendChild(hl);
    var syncBtn = h('button', 'btn btn-primary ph-btn', syncing ? '同步中…' : '全部同步');
    syncBtn.type = 'button';
    syncBtn.id = 'btnSyncAll';
    syncBtn.disabled = syncing;
    syncBtn.addEventListener('click', function () {
      if (MF.sync.isRunning()) return;
      app.startSync();
    });
    head.appendChild(syncBtn);
    page.appendChild(head);

    if (syncing) {
      var p = MF.state ? MF.state.syncProgress : null;
      var prog = h('div', 'sync-progress js-sync-progress', p ? ('同步中：第 ' + p.current + ' / ' + p.total + ' 条') : '同步中…');
      page.appendChild(prog);
    }

    if (!list.length) {
      page.appendChild(emptyCard('svg', '没有待同步的记录', '离线填写的表单提交后会先保存在这里；回到队站网络后点击「全部同步」，或在首页点击待同步横幅即可上传。', [
        { text: '去填写表单', cls: 'btn-primary', onClick: function () { app.navigate('#/home'); } }
      ]));
    } else {
      for (var i = 0; i < list.length; i++) {
        (function (rec) {
          var name = names[rec.record_uid] || '未知表单';
          var card = h('div', 'card ob-item');
          var top = h('div', 'ob-top');
          var tt = h('div', 'ob-title');
          tt.appendChild(h('span', 'ob-name', name));
          tt.appendChild(h('span', 'ver', 'v' + (Number(rec.form_version) || 1)));
          top.appendChild(tt);
          var bText = '待同步', bCls = 'badge-pending';
          if (rec.status === 'uploading') { bText = '同步中'; bCls = 'badge-uploading'; }
          else if (rec.status === 'returned') { bText = '管理员退回'; bCls = 'badge-rejected'; }
          else if (rec.status === 'rejected') { bText = '被拒绝'; bCls = 'badge-rejected'; }
          top.appendChild(h('span', 'badge ' + bCls, bText));
          card.appendChild(top);
          card.appendChild(h('div', 'ob-meta', '填报时间：' + (util.formatTime(rec.filled_at) || '—')));
          if (rec.status === 'rejected' || rec.status === 'returned') {
            card.appendChild(h('div', 'ob-reason', (rec.status === 'returned' ? '退回原因：' : '原因：') + (rec.last_error || '请编辑后重新同步')));
          }
          var acts = h('div', 'ob-actions');
          var editBtn = h('button', 'btn btn-ghost', '编辑');
          editBtn.type = 'button';
          editBtn.disabled = syncing;
          editBtn.addEventListener('click', function () {
            if (MF.sync.isRunning()) { ui.toast('正在同步，请稍候再操作', 'info'); return; }
            app.navigate('#/fill?record=' + encodeURIComponent(rec.record_uid));
          });
          var delBtn = h('button', 'btn btn-danger-ghost', '删除');
          delBtn.type = 'button';
          delBtn.disabled = syncing;
          delBtn.addEventListener('click', function () {
            if (MF.sync.isRunning()) { ui.toast('正在同步，请稍候再操作', 'info'); return; }
            var ok = window.confirm('确定删除这条待同步记录吗？\n表单：' + name + '\n填报时间：' + (util.formatTime(rec.filled_at) || '—') + '\n删除后无法恢复。');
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
          acts.appendChild(editBtn);
          acts.appendChild(delBtn);
          card.appendChild(acts);
          page.appendChild(card);
        })(list[i]);
      }
    }
    container.appendChild(page);
  };

  /* ================= 已同步 ================= */

  MF.views.synced = async function (container, params, seq) {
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
    var list = [];
    try {
      list = (await store.getAll('synced')) || [];
    } catch (e) {
      if (!app.isCurrent(seq)) return;
      container.textContent = '';
      var ep = h('div', 'page');
      ep.appendChild(ui.errorBox('读取已同步记录失败：' + util.errMsg(e), '重试', function () { app.rerender(); }));
      container.appendChild(ep);
      return;
    }
    if (!app.isCurrent(seq)) return;
    list.sort(function (a, b) {
      var x = String(a.synced_at || a.filled_at || ''), y = String(b.synced_at || b.filled_at || '');
      return x < y ? 1 : (x > y ? -1 : 0);
    });
    var syncing = !!(MF.state && MF.state.syncing) || MF.sync.isRunning();

    container.textContent = '';
    var page = h('div', 'page');
    var head = h('div', 'page-head');
    var hl = h('div', 'ph-left');
    hl.appendChild(h('div', 'ph-title', '已同步 ' + list.length + ' 条'));
    hl.appendChild(h('div', 'ph-sub', '仅保留文本与附件名称，不含照片/附件文件'));
    head.appendChild(hl);
    var clearBtn = h('button', 'btn btn-danger-ghost ph-btn', '清理已同步');
    clearBtn.type = 'button';
    clearBtn.disabled = !list.length || syncing;
    clearBtn.addEventListener('click', function () {
      if (MF.sync.isRunning()) { ui.toast('正在同步，请稍候再操作', 'info'); return; }
      var ok = window.confirm('确定清理本机所有已同步记录吗？\n只清除本机查看用的记录，不影响主程序已入库的数据。');
      if (!ok) return;
      store.clear('synced').then(function () {
        ui.toast('已清理已同步记录', 'ok');
        app.rerender();
      }).catch(function (e) {
        ui.toast('清理失败：' + util.errMsg(e), 'err');
      });
    });
    head.appendChild(clearBtn);
    page.appendChild(head);

    if (!list.length) {
      page.appendChild(emptyCard('svg', '还没有已同步的记录', '待同步记录上传成功后会出现在这里，可查看填报内容与记录编号。', [
        { text: '去首页', cls: 'btn-primary', onClick: function () { app.navigate('#/home'); } }
      ]));
    } else {
      for (var i = 0; i < list.length; i++) {
        (function (rec) {
          var card = h('button', 'card sy-item');
          card.type = 'button';
          var top = h('div', 'sy-top');
          var tt = h('div', 'ob-title');
          tt.appendChild(h('span', 'ob-name', rec.form_name || '未知表单'));
          tt.appendChild(h('span', 'ver', 'v' + (Number(rec.form_version) || 1)));
          top.appendChild(tt);
          top.appendChild(h('span', 'sy-no', rec.record_id !== null && rec.record_id !== undefined ? ('#' + rec.record_id) : '#—'));
          card.appendChild(top);
          card.appendChild(h('div', 'sy-meta', '填报时间：' + (util.formatTime(rec.filled_at) || '—')));
          card.appendChild(h('div', 'sy-meta', '接收时间：' + (util.formatTime(rec.synced_at) || '—')));
          if (rec.flags === 'conflict') {
            card.appendChild(h('div', 'sy-flag', '内容冲突：服务端已有不同内容的记录，已保留首次提交'));
          }
          card.addEventListener('click', function () {
            app.navigate('#/detail?uid=' + encodeURIComponent(rec.record_uid));
          });
          page.appendChild(card);
        })(list[i]);
      }
    }
    container.appendChild(page);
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
    if (uid && store.hasDb()) {
      try {
        rec = await store.get('synced', uid);
        if (rec) snap = await store.getSnapshot(rec.form_id, rec.form_version);
      } catch (e) { rec = null; }
    }
    if (!app.isCurrent(seq)) return;
    container.textContent = '';
    var page = h('div', 'page');
    if (!rec) {
      page.appendChild(emptyCard('svg', '记录不存在', '这条已同步记录可能已被清理，或链接已失效。', [
        { text: '返回已同步', cls: 'btn-primary', onClick: function () { app.navigate('#/synced'); } }
      ]));
      container.appendChild(page);
      return;
    }
    var headCard = h('div', 'card dt-head');
    var htop = h('div', 'sy-top');
    var htitle = h('div', 'ob-title');
    htitle.appendChild(h('span', 'dt-name', rec.form_name || (snap && snap.name) || '未知表单'));
    htitle.appendChild(h('span', 'ver', 'v' + (Number(rec.form_version) || (snap && snap.version) || 1)));
    htop.appendChild(htitle);
    htop.appendChild(h('span', 'sy-no', rec.record_id !== null && rec.record_id !== undefined ? ('#' + rec.record_id) : '#—'));
    headCard.appendChild(htop);
    headCard.appendChild(h('div', 'sy-meta', '填报时间：' + (util.formatTime(rec.filled_at) || '—')));
    headCard.appendChild(h('div', 'sy-meta', '接收时间：' + (util.formatTime(rec.synced_at) || '—')));
    if (rec.flags === 'conflict') {
      headCard.appendChild(h('div', 'sy-flag', '内容冲突：服务端已有相同编号但内容不同的记录，已保留首次提交；本页显示的是本机提交的内容。'));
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
    var back = h('button', 'btn btn-ghost btn-block', '返回已同步列表');
    back.type = 'button';
    back.addEventListener('click', function () { app.navigate('#/synced'); });
    page.appendChild(back);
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
    var urlHint = h('div', 'set-hint', '默认地址来自上次使用 / 队站主程序 / APK 内置；私有仓库需填只读令牌（填了令牌会自动改用 GitHub API 拉取）。');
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
        localStorage.setItem('fill_import_token', tok);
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
      savedImportTok = String(localStorage.getItem('fill_import_token') || '').trim();
    } catch (e2) { savedImportUrl = ''; savedImportTok = ''; }
    function applyImportDefaults(st) {
      var defUrl = '';
      var defTok = '';
      try { defUrl = String(window.XFDefaultCloudUrl || '').trim(); } catch (e0) { defUrl = ''; }
      try { defTok = String(window.XFDefaultCloudToken || '').trim(); } catch (e1) { defTok = ''; }
      var stUrl = (st && st.cloud_url) ? String(st.cloud_url).trim() : '';
      if (!urlInp.value) urlInp.value = savedImportUrl || stUrl || defUrl || '';
      if (!urlTok.value) urlTok.value = savedImportTok || defTok || '';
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
          await store.putMany('units', plan.units); /* 同名覆盖，其余保留 */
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
          await store.putMany('units', b.units); /* 同名覆盖，其余保留 */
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

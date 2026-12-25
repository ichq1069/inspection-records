/* 队员填报 · 同步引擎（全局串行、防重入：ping → forms/check → 上传 outbox） */
(function () {
  'use strict';
  var MF = window.MF = window.MF || {};
  var util = MF.util;
  var store = MF.store;
  var api = MF.api;

  var MAX_BATCH_RECORDS = 10;
  var MAX_BATCH_BYTES = 40 * 1024 * 1024;
  var running = null;

  function baseUrlFor(ident) {
    if (ident && ident.server_url) return ident.server_url;
    return api.defaultServerUrl();
  }

  function summaryText(s) {
    var txt = '表单更新 ' + s.forms_updated + ' 个，上传 ' + s.uploaded + ' 条，拒收 ' + s.rejected + ' 条';
    if (s.pulled) txt += '，拉回我的记录 ' + s.pulled + ' 条';
    return txt;
  }

  function pickResultMap(results) {
    var map = {};
    if (!Array.isArray(results)) return map;
    for (var i = 0; i < results.length; i++) {
      var r = results[i];
      if (r && typeof r.record_uid === 'string') map[r.record_uid] = r;
    }
    return map;
  }

  /* 一条记录引用的全部附件元数据（优先按表单快照的 image/file 字段收集，缺失时扫描 data 中含 uid 的数组） */
  async function attachmentsOfRecord(rec) {
    var out = [];
    var seen = {};
    function add(m) {
      if (!m || typeof m !== 'object') return;
      var uid = (typeof m.uid === 'string' && m.uid) ? m.uid : '';
      if (!uid || seen[uid]) return;
      seen[uid] = true;
      out.push(store.normMeta(m));
    }
    var snap = null;
    try { snap = await store.getSnapshot(rec.form_id, rec.form_version); } catch (e) { snap = null; }
    var data = (rec.data && typeof rec.data === 'object') ? rec.data : {};
    if (snap && Array.isArray(snap.fields)) {
      for (var i = 0; i < snap.fields.length; i++) {
        var f = snap.fields[i];
        if (!f || (f.type !== 'image' && f.type !== 'file')) continue;
        var v = data[f.id];
        if (Array.isArray(v)) for (var j = 0; j < v.length; j++) add(v[j]);
      }
    } else {
      var refs = store.collectUidsFromData(data);
      var uids = Object.keys(refs);
      for (var k = 0; k < uids.length; k++) add({ uid: uids[k], name: '', size: 0 });
    }
    return out;
  }

  async function resetBatchToPending(batch, lastError) {
    var now = util.isoWithOffset(new Date());
    for (var i = 0; i < batch.length; i++) {
      var rec = batch[i].rec;
      try {
        var cur = await store.get('outbox', rec.record_uid);
        if (!cur) continue; /* 已被处理 */
        if (cur.status === 'uploading') {
          cur.status = 'pending';
          if (lastError) cur.last_error = lastError;
          cur.updated_at = now;
          await store.put('outbox', cur);
        }
      } catch (e) { /* 忽略单条恢复失败 */ }
    }
  }

  /* 应用 forms/check 响应；返回本地最新表单的 id → form 映射 */
  async function applyCheckResult(res, ident, summary, formsById) {
    var now = util.isoWithOffset(new Date());
    var prevFormsVer = '';
    try { prevFormsVer = String(await store.kvGet('forms_ver', '') || ''); } catch (eFv0) { prevFormsVer = ''; }
    /* 首次配对同步（从未记录过 forms_ver 且本地无表单）不逐条提醒；之后即使此前没有任何表单，管理员首次推送也提醒 */
    var hadForms = Object.keys(formsById).length > 0 || !!prevFormsVer;
    var notifyMap = (res && res.notify_members && typeof res.notify_members === 'object') ? res.notify_members : {};
    var formNotices = [];
    var notifiedIds = {};
    var pushedMap = {};
    try { pushedMap = (await store.kvGet('pushed_forms', {})) || {}; } catch (ePM0) { pushedMap = {}; }
    if (!pushedMap || typeof pushedMap !== 'object') pushedMap = {};
    var pushedChanged = false;
    function notifyAllowed(fid, rf) {
      if (Object.prototype.hasOwnProperty.call(notifyMap, fid)) return notifyMap[fid] !== false;
      if (rf && rf.notify_members === false) return false;
      return true;
    }
    var incoming = Array.isArray(res.forms) ? res.forms : [];
    for (var i = 0; i < incoming.length; i++) {
      var rf = incoming[i];
      if (!rf || typeof rf !== 'object' || !rf.id) continue;
      var rv = Math.floor(Number(rf.version) || 1);
      if (rv < 1) rv = 1;
      var lf = formsById[rf.id];
      var lv = lf ? (Number(lf.version) || 0) : 0;
      if (!lf || rv > lv) {
        var isUpdateForm = !!lf;
        var notifyFlag = notifyAllowed(rf.id, rf);
        var rec = Object.assign({}, rf, {
          id: String(rf.id), version: rv, fields: Array.isArray(rf.fields) ? rf.fields : [],
          withdrawn: false, source: 'sync', updated_at: now, notify_members: notifyFlag
        });
        await store.put('forms', rec);
        await store.put('form_versions', store.snapshotOf(rf));
        formsById[rf.id] = rec;
        summary.forms_updated++;
        if (hadForms && notifyFlag) {
          notifiedIds[rf.id] = true;
          pushedMap[rf.id] = { version: rv, at: now, kind: isUpdateForm ? 'update' : 'new' };
          pushedChanged = true;
          formNotices.push({
            type: 'form',
            key: 'form:' + rf.id + ':' + rv,
            title: (isUpdateForm ? '管理员更新了表单：' : '管理员推送了新表单：') + (rec.name || rf.name || '未命名表单'),
            body: '版本 v' + rv + (isUpdateForm && lf ? ('（原 v' + lv + '）') : '') + '，点击「首页」查看并填写',
            form_id: rf.id,
            created_at: now
          });
        }
      }
    }
    var withdrawn = Array.isArray(res.withdrawn) ? res.withdrawn : [];
    for (var w = 0; w < withdrawn.length; w++) {
      var wid = withdrawn[w];
      if (!wid) continue;
      var cur = formsById[wid];
      if (!cur) continue; /* 只标记本地已有的表单 */
      if (!cur.withdrawn) {
        cur.withdrawn = true;
        cur.updated_at = now;
        await store.put('forms', cur);
      }
    }
    if (res.units !== null && res.units !== undefined) {
      var units = [];
      var oldUnits = [];
      try { oldUnits = (await store.getAll('units')) || []; } catch (eOldU0) { oldUnits = []; }
      var oldUnitByName = {};
      var localManualUnits = [];
      for (var ou = 0; ou < oldUnits.length; ou++) {
        var ouIt = oldUnits[ou];
        if (!ouIt || !ouIt.name) continue;
        oldUnitByName[ouIt.name] = ouIt;
        if (ouIt.local) localManualUnits.push(ouIt);
      }
      if (Array.isArray(res.units)) {
        for (var u = 0; u < res.units.length; u++) {
          var it = res.units[u];
          if (!it || typeof it !== 'object') continue;
          var nm = (it.name === null || it.name === undefined) ? '' : util.trim(it.name);
          if (!nm) continue;
          var prevUnit = oldUnitByName[nm];
          var srvUnit = {
            name: nm,
            address: it.address == null ? '' : String(it.address),
            contact: it.contact == null ? '' : String(it.contact),
            phone: it.phone == null ? '' : String(it.phone),
            license_code: it.license_code == null ? ((prevUnit && prevUnit.license_code) ? String(prevUnit.license_code) : '') : String(it.license_code)
          };
          if (prevUnit && prevUnit.id !== undefined && prevUnit.id !== null) srvUnit.id = prevUnit.id;
          units.push(srvUnit);
        }
      }
      await store.replaceStore('units', units);
      /* 保留本机手动新增（local:true）且不在主程序名单中的单位；同名单位以主程序详情为准 */
      if (localManualUnits.length) {
        var serverUnitNames = {};
        for (var sn = 0; sn < units.length; sn++) serverUnitNames[units[sn].name] = true;
        var keepUnits = [];
        for (var lu = 0; lu < localManualUnits.length; lu++) {
          if (!serverUnitNames[localManualUnits[lu].name]) keepUnits.push(localManualUnits[lu]);
        }
        if (keepUnits.length) {
          try { await store.putMany('units', keepUnits); } catch (eKeepU) { /* 忽略 */ }
        }
      }
    }
    if (typeof res.units_hash === 'string') {
      await store.kvSet('units_hash', res.units_hash);
    }
    /* 当前有效（已发布且指定给本队员）的表单：若之前被标记撤回，恢复可填 */
    var actives = Array.isArray(res.active) ? res.active : [];
    for (var ai = 0; ai < actives.length; ai++) {
      var af = formsById[actives[ai]];
      if (af && af.withdrawn) {
        af.withdrawn = false;
        af.updated_at = now;
        await store.put('forms', af);
        if (hadForms && !notifiedIds[af.id] && notifyAllowed(af.id, af)) {
          notifiedIds[af.id] = true;
          var afv = Math.floor(Number(af.version) || 1);
          pushedMap[af.id] = { version: afv, at: now, kind: 'push' };
          pushedChanged = true;
          formNotices.push({
            type: 'form',
            key: 'formpush:' + af.id + ':' + afv,
            title: '管理员向你推送了表单：' + (af.name || '未命名表单'),
            body: '版本 v' + afv + '，点击「首页」查看并填写',
            form_id: af.id,
            created_at: now
          });
        }
      }
    }
    /* 每人配额用量（服务端权威统计） */
    var quotas = (res && res.quotas) ? res.quotas : null;
    if (quotas) {
      var qids = Object.keys(quotas);
      for (var qi = 0; qi < qids.length; qi++) {
        var qf = formsById[qids[qi]];
        if (!qf) continue;
        var qinfo = quotas[qids[qi]] || {};
        var nl = Math.floor(Number(qinfo.limit) || 0);
        var nu = Math.floor(Number(qinfo.used) || 0);
        if (Number(qf.quota_limit) !== nl || Number(qf.quota_used) !== nu) {
          qf.quota_limit = nl;
          qf.quota_used = nu;
          try { await store.put('forms', qf); } catch (eQ) { /* 忽略 */ }
        }
      }
    }
    /* 单位配额名单与每家已填份数（服务端权威统计；未启用的表单也会返回 enabled:false 以清除旧配置） */
    var unitQuotas = (res && res.unit_quotas) ? res.unit_quotas : null;
    if (unitQuotas) {
      var uqIds = Object.keys(unitQuotas);
      for (var uqi = 0; uqi < uqIds.length; uqi++) {
        var uqf = formsById[uqIds[uqi]];
        if (!uqf) continue;
        var uqiInfo = unitQuotas[uqIds[uqi]] || {};
        var nextUq;
        if (uqiInfo.enabled) {
          var uqUnits = Array.isArray(uqiInfo.units) ? uqiInfo.units.map(function (x) { return String(x); }) : [];
          var uqUsed = {};
          if (uqiInfo.used && typeof uqiInfo.used === 'object') {
            Object.keys(uqiInfo.used).forEach(function (k) {
              var un = Math.floor(Number(uqiInfo.used[k]) || 0);
              if (k && un > 0) uqUsed[k] = un;
            });
          }
          var uqTags = [];
          if (Array.isArray(uqiInfo.tags)) {
            for (var uti = 0; uti < uqiInfo.tags.length; uti++) {
              var utg = util.trim(String(uqiInfo.tags[uti] == null ? '' : uqiInfo.tags[uti]));
              if (utg && uqTags.indexOf(utg) < 0) uqTags.push(utg);
            }
          }
          nextUq = {
            enabled: true,
            field_id: uqiInfo.field_id == null ? '' : String(uqiInfo.field_id),
            per_unit: Math.max(1, Math.floor(Number(uqiInfo.limit) || 1)),
            units: uqUnits,
            used: uqUsed,
            tags: uqTags
          };
        } else {
          nextUq = { enabled: false, per_unit: 1, field_id: '', units: [], used: {}, tags: [] };
        }
        if (JSON.stringify(uqf.unit_quota || null) !== JSON.stringify(nextUq)) {
          uqf.unit_quota = nextUq;
          try { await store.put('forms', uqf); } catch (eU) { /* 忽略 */ }
        }
      }
    }
    if (pushedChanged) {
      try { await store.kvSet('pushed_forms', pushedMap); } catch (ePM) { /* 忽略 */ }
    }
    if (res && typeof res.forms_ver === 'string' && res.forms_ver) {
      try { await store.kvSet('forms_ver', res.forms_ver); } catch (eFv) { /* 忽略 */ }
    }
    if (formNotices.length && MF.notices) {
      try { await MF.notices.notify(formNotices, { popup: true, system: true }); } catch (eFN) { /* 忽略 */ }
    }
    /* 服务端返回的队员姓名变了就更新身份 */
    if (res.member && res.member.id !== null && res.member.id !== undefined) {
      var changed = store.updateIdentityMember(ident.key, { id: res.member.id, name: res.member.name == null ? '' : String(res.member.name) });
      if (changed) MF.bus.emit('identity');
    }
    return formsById;
  }

  /* 管理员退回：拉取并放入待同步（状态 returned），队员修改后可重新提交（同一 record_uid）。
     主程序返回该队员所有 returned 记录（含已送达过的），因此卸载重装 / 换机后也能恢复退回记录；
     本地已有待同步/已编辑的同一记录时不覆盖，避免冲掉队员正在修改的内容。 */
  async function pullReturns(ident, baseUrl, token, summary) {
    var res = null;
    try {
      res = await api.returnsCheck(baseUrl, token);
    } catch (e) {
      var st = e && e.status ? e.status : 0;
      if (st === 403 && e && e.code === 'FILL_SYNC_DISABLED') {
        summary.error = 'sync_disabled';
        summary.syncDisabled = true;
      }
      return;
    }
    var items = (res && Array.isArray(res.items)) ? res.items : [];
    if (!items.length) return;
    var acked = [];
    var newNotices = [];
    var now = util.isoWithOffset(new Date());
    for (var i = 0; i < items.length; i++) {
      var it = items[i];
      if (!it || !it.record_uid || !it.form_id) continue;
      try {
        if (it.form && it.form.id) {
          await store.put('form_versions', store.snapshotOf(it.form));
        }
        var existing = null;
        try { existing = await store.get('outbox', it.record_uid); } catch (e0) { existing = null; }
        var prevSynced = null;
        try { prevSynced = await store.get('synced', it.record_uid); } catch (e2) { prevSynced = null; }
        if (existing && existing.status !== 'returned') {
          acked.push(it.record_uid);
          continue; /* 队员已编辑 / 正在同步 / 被拒收：保留本地版本，不覆盖 */
        }
        var isNewReturn = !existing || existing.status !== 'returned';
        if (prevSynced) { try { await store.del('synced', it.record_uid); } catch (e3) { /* 忽略 */ } }
        var rec = existing || {};
        rec.record_uid = it.record_uid;
        rec.form_id = it.form_id;
        rec.form_version = Number(it.form_version) || 1;
        rec.filled_at = it.filled_at || rec.filled_at || now;
        rec.data = it.data || rec.data || {};
        rec.status = 'returned';
        rec.attempts = Number(rec.attempts) || 0;
        rec.return_reason = it.reason || '';
        rec.returned_at = it.returned_at || rec.returned_at || '';
        rec.last_error = '管理员退回：' + (it.reason || '请修改后重新提交');
        rec.created_at = rec.created_at || it.filled_at || now;
        rec.updated_at = now;
        await store.put('outbox', rec);
        acked.push(it.record_uid);
        summary.returns = (summary.returns || 0) + 1;
        if (isNewReturn) {
          var fname = it.form_name || (it.form && it.form.name) || '未知表单';
          newNotices.push({
            type: 'return',
            key: 'return:' + it.record_uid + ':' + (it.returned_at || it.reason || ''),
            title: '记录被管理员退回：' + fname,
            body: '退回原因：' + (it.reason || '请修改后重新提交') + '\n请到「我的记录 → 待同步」编辑后重新提交。',
            record_uid: it.record_uid,
            created_at: it.returned_at || now
          });
        }
      } catch (e4) { /* 忽略单条 */ }
    }
    if (acked.length) {
      try { await api.returnsAck(baseUrl, token, acked); } catch (e5) { /* 忽略 */ }
      if (summary.returns > 0) {
        MF.ui.toast('有 ' + summary.returns + ' 条记录被管理员退回，请在「待同步」查看原因并修改后重新提交', 'info', 4200);
      }
    }
    if (newNotices.length && MF.notices) {
      try { await MF.notices.notify(newNotices, { popup: true, system: true }); } catch (e6) { /* 忽略 */ }
    }
  }

  /* 应用主程序「我的提交」列表：合并到本机已同步（synced）记录，支持卸载重装 / 换机后经局域网恢复 */
  async function applyMySubmissions(items) {
    if (!Array.isArray(items) || !items.length) return 0;
    var now = util.isoWithOffset(new Date());
    var n = 0;
    for (var i = 0; i < items.length; i++) {
      var it = items[i];
      if (!it || !it.record_uid || !it.form_id) continue;
      if (it.form && it.form.id) {
        try { await store.put('form_versions', store.snapshotOf(it.form)); } catch (eF) { /* 忽略单个快照 */ }
      }
      var existing = null;
      try { existing = await store.get('synced', it.record_uid); } catch (eE) { existing = null; }
      var flags = '';
      if (it.record_deleted) flags = 'deleted';
      var rec = {
        record_uid: it.record_uid,
        record_id: (it.record_id !== undefined && it.record_id !== null) ? it.record_id : null,
        synced_at: (existing && existing.synced_at) ? existing.synced_at : (it.received_at || now),
        updated_from_server_at: now,
        form_id: it.form_id,
        form_name: it.form_name || (it.form && it.form.name) || (existing && existing.form_name) || '未知表单',
        form_version: Number(it.form_version) || 1,
        filled_at: it.filled_at || (existing && existing.filled_at) || '',
        revised_at: it.revised_at || '',
        server_stamp: it.record_updated_at || '',
        snapshot_fallback: !!it.snapshot_fallback,
        pending: Number(it.pending) || 0,
        conflict: Number(it.conflict) || 0,
        quota_conflict: (Number(it.conflict) === 1) ? 1 : 0,
        data: (it.data && typeof it.data === 'object') ? it.data : {},
        flags: flags,
        from_server: true
      };
      /* 如果本机存在尚未上传的修改（outbox.revise），不要把服务端旧内容覆盖成本地最新？服务端仍是权威，
         保留 outbox 供重试；已同步视图展示服务端已入库内容。 */
      await store.put('synced', rec);
      n++;
    }
    return n;
  }

  async function pullMySubmissions(ident, baseUrl, token, summary) {
    try {
      var res = await api.mySubmissions(baseUrl, token, 500);
      var n = await applyMySubmissions(res.items || []);
      if (summary) summary.pulled = n;
      return n;
    } catch (e) {
      /* 旧版主程序没有该接口（404）或网络波动时不阻断同步 */
      return 0;
    }
  }

  /* 手动拉取「我的提交」（记录页按钮）：只拉自己已入库的记录，不执行表单检查 / 上传 */
  async function pullMine() {
    var ident = store.pairedIdentity() || store.currentIdentity();
    if (!ident || !ident.token) throw new Error('尚未配对，请先在设置中输入配对码');
    if (!store.hasDb()) throw new Error('本机数据不可用，请先配对');
    var baseUrl = baseUrlFor(ident);
    try {
      var res = await api.mySubmissions(baseUrl, ident.token, 500);
      var n = await applyMySubmissions(res.items || []);
      try { await store.kvSet('last_mine_pull_at', util.isoWithOffset(new Date())); } catch (e0) { /* 忽略 */ }
      MF.app.setConn('online');
      return n;
    } catch (e) {
      var st = e && e.status ? e.status : 0;
      if (st === 401) {
        store.clearToken(ident.key);
        MF.bus.emit('identity');
        MF.app.setConn('unpaired');
      } else if (st === 0) {
        MF.app.setConn('offline');
      }
      throw e;
    }
  }

  /* 待办事项同步：先补发本机尚未发送的完成回执，再拉取待办；保留尚未发出回执的本地完成 / 取消状态；
     识别新待办 / 到期提醒并弹窗 + 系统通知 */
  async function syncTodos(ident, baseUrl, token, opts) {
    opts = opts || {};
    try { await flushTodoReceipts(ident, baseUrl, token); } catch (eFl0) { /* 忽略 */ }
    var res = null;
    try {
      res = await api.todos(baseUrl, token);
    } catch (e) {
      return null;
    }
    var items = Array.isArray(res.items) ? res.items.map(function (x) { return Object.assign({}, x); }) : [];
    var prev = [];
    try { prev = await store.kvGet('todos', []); } catch (e0) { prev = []; }
    if (!Array.isArray(prev)) prev = [];
    /* 服务端仍为未完成但本机有尚未发出的回执（离线标记 / 回执发送失败）：保留本地完成状态，等待下次补发 */
    for (var pi = 0; pi < prev.length; pi++) {
      var pIt = prev[pi];
      if (!pIt || !pIt.done_pending || pIt.id === null || pIt.id === undefined) continue;
      var pFound = false;
      for (var mi = 0; mi < items.length; mi++) {
        if (items[mi] && String(items[mi].id) === String(pIt.id)) {
          items[mi].done = !!pIt.done;
          items[mi].done_at = pIt.done ? (pIt.done_at || items[mi].done_at || '') : '';
          items[mi].done_pending = true;
          pFound = true;
          break;
        }
      }
      if (!pFound) items.push(Object.assign({}, pIt));
    }
    try {
      await store.kvSet('todos', items);
      await store.kvSet('todos_ver', String(res.ver || ''));
    } catch (e1) { /* 忽略 */ }
    try { if (MF.notices && MF.notices.markDoneTodoRead) await MF.notices.markDoneTodoRead(); } catch (eDm) { /* 忽略 */ }
    var seenMap = {};
    try { seenMap = (await store.kvGet('todo_seen', {})) || {}; } catch (e2) { seenMap = {}; }
    if (!seenMap || typeof seenMap !== 'object') seenMap = {};
    var newNotices = [];
    var today = util.todayStr();
    for (var j = 0; j < items.length; j++) {
      var it = items[j];
      if (!it || it.id === null || it.id === undefined) continue;
      var idk = String(it.id);
      var sig = String(it.updated_at || '') + '|' + String(it.due_at || '');
      if (it.done) { seenMap[idk] = sig; continue; }
      if (seenMap[idk] !== sig) {
        seenMap[idk] = sig;
        var body = it.content || '';
        if (it.due_at) body += (body ? '\n' : '') + '截止日期：' + it.due_at;
        newNotices.push({
          type: 'todo',
          key: 'todo:' + idk + ':' + (it.updated_at || ''),
          title: '新待办：' + (it.title || ''),
          body: body || '请及时处理并在「待办与消息」中标记完成',
          todo_id: it.id,
          created_at: it.updated_at || ''
        });
      }
      if (it.due_at && it.due_at <= today) {
        var dueKey = 'todo:' + idk + ':due:' + today;
        if (!seenMap[dueKey]) {
          seenMap[dueKey] = '1';
          newNotices.push({
            type: 'todo',
            key: dueKey,
            title: '待办到期提醒：' + (it.title || ''),
            body: (it.due_at < today ? '已逾期（截止 ' + it.due_at + '）' : '今天截止（' + it.due_at + '）') + (it.content ? '；' + it.content : ''),
            todo_id: it.id,
            created_at: today
          });
        }
      }
    }
    try { await store.kvSet('todo_seen', seenMap); } catch (e3) { /* 忽略 */ }
    if (newNotices.length && MF.notices) {
      try { await MF.notices.notify(newNotices, { popup: opts.popup !== false, system: opts.system !== false }); } catch (e4) { /* 忽略 */ }
    }
    try { MF.bus.emit('todos', items); } catch (e5) { /* 忽略 */ }
    return items;
  }

  /* 待办完成回执补发：把本机已标记完成 / 取消完成但尚未发送的记录逐条发到主程序。
     离线时完成状态已保存在本机（done_pending），网络恢复 / 心跳 / 同步时自动补发。 */
  async function flushTodoReceipts(ident, baseUrlOverride, token) {
    if (!store.hasDb || !store.hasDb()) return { sent: 0, failed: 0, offline: false };
    var who = ident || store.pairedIdentity() || store.currentIdentity();
    if (!who || !who.token) return { sent: 0, failed: 0, offline: false };
    var base = baseUrlOverride || baseUrlFor(who);
    var items = [];
    try { items = await store.kvGet('todos', []); } catch (e0) { items = []; }
    if (!Array.isArray(items) || !items.length) return { sent: 0, failed: 0, offline: false };
    var pending = [];
    for (var p = 0; p < items.length; p++) {
      if (items[p] && items[p].done_pending && items[p].id !== null && items[p].id !== undefined) pending.push(items[p]);
    }
    if (!pending.length) return { sent: 0, failed: 0, offline: false };
    var sent = 0, failed = 0, changed = false, netOffline = false;
    for (var i = 0; i < pending.length; i++) {
      var td = pending[i];
      try {
        var res = await api.todoDone(base, token || who.token, td.id, !!td.done);
        td.done_pending = false;
        td.done_sync_at = util.isoWithOffset(new Date());
        td.done_sync_error = '';
        if (res && res.item) {
          td.done = !!res.item.done;
          td.done_at = res.item.done_at || td.done_at || '';
        }
        if (res && typeof res.ver === 'string') {
          try { await store.kvSet('todos_ver', String(res.ver)); } catch (eV) { /* 忽略 */ }
        }
        changed = true;
        sent++;
      } catch (e) {
        var st = e && e.status ? e.status : 0;
        var code = e && e.code ? String(e.code) : '';
        if (st === 404 || code === 'TODO_NOT_FOUND') {
          /* 待办已被管理员删除或不再分配给本人：不再重试，保留本地完成记录 */
          td.done_pending = false;
          td.done_sync_error = '待办已不存在';
          changed = true;
        } else if (st === 401) {
          failed++;
          break;
        } else if (st === 0 || code === 'NETWORK' || code === 'TIMEOUT' || code === 'ABORTED') {
          failed++;
          netOffline = true;
          break;
        } else {
          failed++;
          td.done_sync_error = (e && e.message) ? String(e.message) : '回执发送失败';
          changed = true;
        }
      }
    }
    if (changed) {
      try {
        await store.kvSet('todos', items);
        MF.bus.emit('todos', items);
      } catch (e2) { /* 忽略 */ }
    }
    return { sent: sent, failed: failed, offline: netOffline };
  }

  /* 标记待办完成 / 取消完成：先写入本机（done_pending=true）并立即刷新界面，再尝试马上发送回执；
     离线或发送失败时不报错，等心跳 / 同步 / 网络恢复时由 flushTodoReceipts 自动补发。 */
  async function setTodoDone(todoId, done) {
    var items = [];
    try { items = await store.kvGet('todos', []); } catch (e0) { items = []; }
    if (!Array.isArray(items)) items = [];
    var now = util.isoWithOffset(new Date());
    var localItem = null;
    for (var i = 0; i < items.length; i++) {
      if (items[i] && String(items[i].id) === String(todoId)) {
        items[i].done = !!done;
        items[i].done_at = done ? now : '';
        items[i].done_pending = true;
        items[i].done_sync_error = '';
        localItem = items[i];
      }
    }
    if (!localItem) {
      localItem = { id: todoId, title: '', content: '', due_at: '', done: !!done, done_at: done ? now : '', done_pending: true, updated_at: now };
      items.push(localItem);
    }
    try { await store.kvSet('todos', items); } catch (e1) { /* 忽略 */ }
    try { MF.bus.emit('todos', items); } catch (e2) { /* 忽略 */ }
    if (done) {
      try { if (MF.notices && MF.notices.markTodoRead) await MF.notices.markTodoRead(todoId); } catch (eMk) { /* 忽略 */ }
    }
    var ident = null;
    try { ident = store.pairedIdentity() || store.currentIdentity(); } catch (e3) { ident = null; }
    if (!ident || !ident.token) {
      return { item: localItem, synced: false, local: true, offline: true };
    }
    try {
      var res = await api.todoDone(baseUrlFor(ident), ident.token, todoId, done);
      var latest = [];
      try { latest = await store.kvGet('todos', items); } catch (e4) { latest = items; }
      if (!Array.isArray(latest)) latest = items;
      var hit = false;
      for (var k = 0; k < latest.length; k++) {
        if (latest[k] && String(latest[k].id) === String(todoId)) {
          latest[k].done = res.item ? !!res.item.done : !!done;
          latest[k].done_at = (res.item && res.item.done_at) ? res.item.done_at : (done ? now : '');
          latest[k].done_pending = false;
          latest[k].done_sync_error = '';
          localItem = latest[k];
          hit = true;
        }
      }
      if (!hit && res && res.item) {
        res.item.done_pending = false;
        latest.push(res.item);
        localItem = res.item;
      }
      try {
        await store.kvSet('todos', latest);
        await store.kvSet('todos_ver', String(res.ver || ''));
      } catch (e5) { /* 忽略 */ }
      try { MF.bus.emit('todos', latest); } catch (e6) { /* 忽略 */ }
      if (done) {
        try { if (MF.notices && MF.notices.markTodoRead) await MF.notices.markTodoRead(todoId); } catch (eMk2) { /* 忽略 */ }
      }
      return { item: localItem, synced: true, local: false };
    } catch (e) {
      /* 离线或服务端暂时失败：本地已完成状态已保留，等待同步 / 心跳补发回执 */
      return { item: localItem, synced: false, local: true, error: e };
    }
  }

  /* 上传待同步 / 被管理员退回 / 被拒绝的记录 */
  async function uploadOutbox(ident, baseUrl, token, summary, manual, formsById, reached) {
    var tokenNow = token;
    var list = await store.getAll('outbox');
    list = list.filter(function (r) {
      if (!r) return false;
      if (r.status !== 'pending') return false; /* 仅上传待同步；退回 / 拒收需队员编辑保存后才重新提交 */
      if (!manual) {
        var ff = formsById ? formsById[r.form_id] : null;
        if (ff && ff.auto_sync === false) return false; /* 单表单关闭自动同步：等待手动同步或主程序拉取 */
      }
      return true;
    });
    list.sort(function (a, b) {
      var x = String(a.created_at || ''), y = String(b.created_at || '');
      if (x < y) return -1;
      if (x > y) return 1;
      var ax = String(a.record_uid || ''), bx = String(b.record_uid || '');
      return ax < bx ? -1 : (ax > bx ? 1 : 0);
    });
    if (!list.length) return;

    /* 预检：单条附件合计 > 40MB 跳过；缺 blob 标 rejected */
    var candidates = [];
    for (var i = 0; i < list.length; i++) {
      var rec = list[i];
      var atts = await attachmentsOfRecord(rec);
      var declared = 0;
      for (var d = 0; d < atts.length; d++) declared += Number(atts[d].size) || 0;
      if (declared > MAX_BATCH_BYTES) {
        rec.last_error = '单条附件超过 40MB';
        rec.updated_at = util.isoWithOffset(new Date());
        await store.put('outbox', rec);
        continue;
      }
      var blobs = {};
      var missing = false;
      var actual = 0;
      for (var j = 0; j < atts.length; j++) {
        var be = null;
        try { be = await store.get('blobs', atts[j].uid); } catch (e) { be = null; }
        if (!be || !be.blob) {
          if (atts[j].remote) { continue; } /* 管理员退回的附件仍在主程序，无需重传 */
          missing = true; break;
        }
        blobs[atts[j].uid] = be;
        actual += Number(be.blob.size) || 0;
      }
      if (missing) {
        rec.status = 'rejected';
        rec.last_error = '附件丢失';
        rec.updated_at = util.isoWithOffset(new Date());
        await store.put('outbox', rec);
        summary.rejected++;
        continue;
      }
      if (actual > MAX_BATCH_BYTES) {
        rec.last_error = '单条附件超过 40MB';
        rec.updated_at = util.isoWithOffset(new Date());
        await store.put('outbox', rec);
        continue;
      }
      candidates.push({ rec: rec, atts: atts, blobs: blobs, size: actual });
    }
    summary.total = candidates.length;
    if (!candidates.length) return;

    /* 分批：每批 ≤10 条且附件合计 ≤40MB */
    var batches = [];
    var cur = [];
    var curSize = 0;
    for (var c = 0; c < candidates.length; c++) {
      var cand = candidates[c];
      if (cur.length > 0 && (cur.length >= MAX_BATCH_RECORDS || curSize + cand.size > MAX_BATCH_BYTES)) {
        batches.push(cur);
        cur = [];
        curSize = 0;
      }
      cur.push(cand);
      curSize += cand.size;
    }
    if (cur.length) batches.push(cur);

    var deviceName = '';
    try { deviceName = await store.kvGet('device_name', ''); } catch (e) { deviceName = ''; }
    if (!deviceName) deviceName = (navigator.userAgent || 'Web').slice(0, 60);

    var done = 0;
    for (var bi = 0; bi < batches.length; bi++) {
      var batch = batches[bi];
      var nowUp = util.isoWithOffset(new Date());
      for (var m = 0; m < batch.length; m++) {
        var r = batch[m].rec;
        r.status = 'uploading';
        r.updated_at = nowUp;
        await store.put('outbox', r);
      }
      MF.bus.emit('sync:progress', { phase: 'upload', done: done, total: candidates.length, current: Math.min(done + 1, candidates.length) });

      var fd = new FormData();
      var payload = {
        schema: 1,
        batch_id: util.batchId(),
        platform: 'web',
        app_version: util.APP_VERSION,
        device_name: deviceName,
        records: []
      };
      for (var p = 0; p < batch.length; p++) {
        var cc = batch[p];
        var payloadRec = {
          record_uid: cc.rec.record_uid,
          form_id: cc.rec.form_id,
          form_version: cc.rec.form_version,
          filled_at: cc.rec.filled_at,
          data: cc.rec.data
        };
        if (cc.rec.revise) {
          payloadRec.revise = true;
          if (cc.rec.base_stamp) payloadRec.base_stamp = String(cc.rec.base_stamp);
        }
        if (cc.rec.force_quota) payloadRec.force_quota = true;
        payload.records.push(payloadRec);
      }
      fd.append('payload', JSON.stringify(payload));
      for (var q = 0; q < batch.length; q++) {
        var cq = batch[q];
        for (var a = 0; a < cq.atts.length; a++) {
          var meta = cq.atts[a];
          var entry = cq.blobs[meta.uid];
          if (!entry || !entry.blob) continue; /* remote 附件已在主程序，不上传二进制 */
          var fname = meta.name || (entry && entry.meta && entry.meta.name) || 'file';
          fd.append('att:' + meta.uid, entry.blob, fname);
        }
      }

      var resp = null;
      try {
        resp = await api.submissions(baseUrl, tokenNow, fd);
      } catch (e) {
        var st = e && e.status ? e.status : 0;
        if (st === 401) {
          store.clearToken(ident.key);
          MF.bus.emit('identity');
          MF.app.setConn('unpaired');
          await resetBatchToPending(batch);
          MF.ui.toast('配对已失效，请重新输入配对码（本地数据已保留）', 'err');
          summary.error = 'unauthorized';
          summary.unauthorized = true;
          return;
        }
        if (st === 403) {
          await resetBatchToPending(batch);
          if (e && e.code === 'FILL_SYNC_DISABLED') {
            MF.ui.toast('主程序已关闭队员填报同步，请联系管理员开启', 'err');
            summary.error = 'sync_disabled';
            summary.syncDisabled = true;
          } else {
            MF.ui.toast('账号已停用，请联系管理员', 'err');
            summary.error = 'disabled';
            summary.disabled = true;
          }
          return;
        }
        if (st === 413) {
          await resetBatchToPending(batch, '批次过大，服务端拒收（413）');
          if (manual) MF.ui.toast('上传失败：批次过大（413），其余记录已保存在本机', 'err');
          summary.error = 'too_large';
          return;
        }
        if (st === 0 || (e && (e.code === 'NETWORK' || e.code === 'TIMEOUT' || e.code === 'ABORTED'))) {
          await resetBatchToPending(batch);
          MF.app.setConn('offline');
          summary.offline = true;
          summary.error = 'network';
          if (manual) MF.ui.toast('网络中断，已上传 ' + done + ' / ' + candidates.length + ' 条，其余已保存在本机', 'err');
          return;
        }
        await resetBatchToPending(batch, (e && e.message) || '上传失败');
        summary.error = 'http';
        if (manual) MF.ui.toast('上传失败：' + ((e && e.message) || '服务器错误'), 'err');
        return;
      }

      var byUid = pickResultMap(resp.results);
      var nowDone = util.isoWithOffset(new Date());
      for (var b = 0; b < batch.length; b++) {
        var item = batch[b];
        var rec2 = item.rec;
        var rr = byUid[rec2.record_uid];
        if (!rr || !rr.status) {
          try {
            var latest = await store.get('outbox', rec2.record_uid);
            if (latest && latest.status === 'uploading') {
              latest.status = 'pending';
              latest.updated_at = nowDone;
              await store.put('outbox', latest);
            }
          } catch (e2) { /* 忽略 */ }
          continue;
        }
        if (rr.status === 'accepted' || rr.status === 'duplicate' || rr.status === 'updated') {
          var fname2 = '';
          try { fname2 = await store.formName(rec2.form_id, rec2.form_version); } catch (e3) { fname2 = ''; }
          if (!fname2 || fname2 === '未知表单') {
            if (formsById[rec2.form_id] && formsById[rec2.form_id].name) fname2 = String(formsById[rec2.form_id].name);
          }
          var prevSynced = null;
          try { prevSynced = await store.get('synced', rec2.record_uid); } catch (e3b) { prevSynced = null; }
          var isUpdated = rr.status === 'updated';
          var isConflict = !!rr.quota_conflict;
          var synced = {
            record_uid: rec2.record_uid,
            record_id: (rr.record_id !== undefined && rr.record_id !== null) ? rr.record_id : (prevSynced ? prevSynced.record_id : null),
            synced_at: (prevSynced && prevSynced.synced_at) ? prevSynced.synced_at : nowDone,
            form_id: rec2.form_id,
            form_name: fname2 || (prevSynced && prevSynced.form_name) || '未知表单',
            form_version: rec2.form_version,
            filled_at: rec2.filled_at,
            data: rec2.data,
            revised_at: rr.revised_at || (isUpdated ? nowDone : ((prevSynced && prevSynced.revised_at) || '')),
            server_stamp: rr.record_updated_at || (prevSynced && prevSynced.server_stamp) || '',
            snapshot_fallback: false,
            pending: isConflict ? 1 : ((rr.pending && !isUpdated) ? 1 : 0),
            conflict: isConflict ? 1 : 0,
            quota_conflict: isConflict ? 1 : 0,
            flags: rr.content_mismatch && !isUpdated ? 'conflict' : ''
          };
          await store.put('synced', synced);
          await store.del('outbox', rec2.record_uid);
          for (var z = 0; z < item.atts.length; z++) {
            try { await store.del('blobs', item.atts[z].uid); } catch (e4) { /* 忽略 */ }
          }
          summary.uploaded++;
          if (isConflict) summary.conflicts = (summary.conflicts || 0) + 1;
        } else if (rr.status === 'rejected') {
          var lrec = null;
          try { lrec = await store.get('outbox', rec2.record_uid); } catch (e5) { lrec = rec2; }
          if (!lrec) lrec = rec2;
          lrec.status = 'rejected';
          lrec.last_error = String(rr.message || rr.code || '服务端拒收');
          lrec.attempts = (Number(lrec.attempts) || 0) + 1;
          lrec.updated_at = nowDone;
          await store.put('outbox', lrec);
          summary.rejected++;
        } else {
          try {
            var lrec2 = await store.get('outbox', rec2.record_uid);
            if (lrec2 && lrec2.status === 'uploading') {
              lrec2.status = 'pending';
              lrec2.updated_at = nowDone;
              await store.put('outbox', lrec2);
            }
          } catch (e6) { /* 忽略 */ }
        }
      }
      done += batch.length;
      MF.bus.emit('sync:progress', { phase: 'upload', done: done, total: candidates.length, current: Math.min(done + 1, candidates.length) });
    }
  }

  async function doRun(opts) {
    var manual = !!(opts && opts.manual);
    var summary = { ok: false, forms_updated: 0, uploaded: 0, rejected: 0, pulled: 0, total: 0, conflicts: 0, units_added: 0, units_msg: '', error: '', offline: false, unauthorized: false, disabled: false };
    var ident = store.currentIdentity();
    var baseUrl = baseUrlFor(ident);
    MF.bus.emit('sync:start', { manual: manual });

    /* 1. ping（2.5 秒超时） */
    var pingRes = null;
    if (baseUrl) {
      try { pingRes = await api.ping(baseUrl); } catch (e) { pingRes = null; }
    }
    if (!pingRes) {
      if (ident && ident.token) {
        MF.app.setConn('offline');
        summary.error = 'offline';
        summary.offline = true;
        if (manual) MF.ui.toast('未连接队站网络，数据已保存在本机', 'err');
      } else {
        MF.app.setConn('unpaired');
        summary.error = 'unpaired';
        if (manual) MF.ui.toast('尚未配对，请在「设置」中输入主程序地址和配对码', 'info');
      }
      return summary;
    }

    /* 2. 令牌检查 */
    if (!ident || !ident.token) {
      MF.app.setConn('unpaired');
      summary.error = 'unpaired';
      if (manual) MF.ui.toast('尚未配对，请在「设置」中输入主程序地址和配对码', 'info');
      return summary;
    }
    if (!store.hasDb()) {
      summary.error = 'db';
      if (manual) MF.ui.toast('本地数据库不可用，无法同步', 'err');
      return summary;
    }
    MF.app.setConn('online');

    /* 2.5 先补发本机待发送的待办完成回执（离线时标记的完成 / 取消完成） */
    try { await flushTodoReceipts(ident, baseUrl, ident.token); } catch (eTdFl) { /* 忽略 */ }

    /* 3. forms/check */
    var localForms = [];
    try { localForms = await store.getAll('forms'); } catch (e) { localForms = []; }
    var formsById = {};
    var reqForms = {};
    for (var i = 0; i < localForms.length; i++) {
      var f = localForms[i];
      if (!f || !f.id) continue;
      formsById[f.id] = f;
      reqForms[f.id] = Number(f.version) || 0;
    }
    var unitsHash = '';
    try { unitsHash = await store.kvGet('units_hash', ''); } catch (e2) { unitsHash = ''; }
    /* 本机手动新增（未同步）的单位随本次同步提交到主程序单位库 */
    var localUnitsPayload = [];
    try {
      var allLocalUnits = await store.getAll('units');
      for (var lui = 0; lui < (allLocalUnits || []).length; lui++) {
        var luIt = allLocalUnits[lui];
        if (!luIt || !luIt.local || !luIt.name) continue;
        localUnitsPayload.push({
          name: String(luIt.name),
          contact: String(luIt.contact || ''),
          phone: String(luIt.phone || ''),
          address: String(luIt.address || ''),
          note: String(luIt.note || ''),
          license_code: String(luIt.license_code || '')
        });
      }
    } catch (eLu0) { localUnitsPayload = []; }
    var res = null;
    try {
      res = await api.formsCheck(baseUrl, ident.token, reqForms, unitsHash || '', localUnitsPayload);
    } catch (e3) {
      var st = e3 && e3.status ? e3.status : 0;
      if (st === 401) {
        store.clearToken(ident.key);
        MF.bus.emit('identity');
        MF.app.setConn('unpaired');
        MF.ui.toast('配对已失效，请重新输入配对码（本地数据已保留）', 'err');
        summary.error = 'unauthorized';
        summary.unauthorized = true;
        return summary;
      }
      if (st === 403) {
        if (e3 && e3.code === 'FILL_SYNC_DISABLED') {
          MF.ui.toast('主程序已关闭队员填报同步，请联系管理员开启', 'err');
          summary.error = 'sync_disabled';
          summary.syncDisabled = true;
        } else {
          MF.ui.toast('账号已停用，请联系管理员', 'err');
          summary.error = 'disabled';
          summary.disabled = true;
        }
        return summary;
      }
      if (st === 0 || (e3 && (e3.code === 'NETWORK' || e3.code === 'TIMEOUT' || e3.code === 'ABORTED'))) {
        MF.app.setConn('offline');
        summary.error = 'offline';
        summary.offline = true;
        if (manual) MF.ui.toast('未连接队站网络，数据已保存在本机', 'err');
        return summary;
      }
      summary.error = 'check_failed';
      if (manual) MF.ui.toast('同步表单失败：' + ((e3 && e3.message) || '服务器错误'), 'err');
      return summary;
    }

    try {
      await applyCheckResult(res, ident, summary, formsById);
    } catch (e4) {
      summary.error = 'apply_failed';
      if (manual) MF.ui.toast('保存表单数据失败：' + util.errMsg(e4), 'err');
      return summary;
    }
    if (res && res.local_units) {
      var luAdded = Array.isArray(res.local_units.added) ? res.local_units.added.length : 0;
      var luUpdated = Array.isArray(res.local_units.updated) ? res.local_units.updated.length : 0;
      if (luAdded || luUpdated) {
        var luBits = [];
        if (luAdded) luBits.push('新增 ' + luAdded + ' 家');
        if (luUpdated) luBits.push('补充 ' + luUpdated + ' 家');
        summary.units_added = luAdded;
        summary.units_msg = '已把本机新增单位同步到主程序单位库（' + luBits.join('，') + '）';
      }
    }

    /* 3.5 管理员退回的记录：拉取并放入待同步，等待队员修改后重新提交 */
    try { await pullReturns(ident, baseUrl, ident.token, summary); } catch (eRet) { /* 忽略 */ }

    /* 4. 上传 outbox */
    try {
      await uploadOutbox(ident, baseUrl, ident.token, summary, manual, formsById, true);
    } catch (e5) {
      summary.error = summary.error || 'upload_failed';
      if (manual && summary.error === 'upload_failed') MF.ui.toast('上传中断：' + util.errMsg(e5), 'err');
      try { await store.resetUploading(); } catch (e6) { /* 忽略 */ }
    }

    /* 4.1 上传成功后刷新一次配额用量（每人配额 / 单位配额名单与已填份数），用于首页进度与单位选择器禁用已满单位 */
    if (summary.uploaded > 0 && !summary.offline && !summary.unauthorized && !summary.disabled && summary.error !== 'network') {
      try {
        var _lf = await store.getAll('forms');
        var _fmap = {}, _freq = {};
        for (var _li = 0; _li < _lf.length; _li++) {
          var _lfm = _lf[_li];
          if (_lfm && _lfm.id) {
            _fmap[_lfm.id] = _lfm;
            _freq[_lfm.id] = Number(_lfm.version) || 0;
          }
        }
        var _uhash = '';
        try { _uhash = await store.kvGet('units_hash', ''); } catch (eUh) { _uhash = ''; }
        var _chkRes = await api.formsCheck(baseUrl, ident.token, _freq, _uhash || '');
        await applyCheckResult(_chkRes, ident, summary, _fmap);
      } catch (eQr) { /* 忽略：下次同步仍会刷新配额 */ }
    }

    /* 4.5 拉回自己已入库的提交记录（重装 / 换机后恢复「已同步」记录；上传的修订也在此刷新为最新） */
    if (!summary.offline && !summary.unauthorized && !summary.disabled && summary.error !== 'network') {
      try { await pullMySubmissions(ident, baseUrl, ident.token, summary); } catch (eMine) { /* 忽略 */ }
      try { await syncTodos(ident, baseUrl, ident.token, { popup: true, system: true }); } catch (eTodo) { /* 忽略 */ }
    }

    /* 5. 记录上次同步信息 */
    var now = util.isoWithOffset(new Date());
    var txt = summaryText(summary);
    try {
      await store.kvSet('last_sync_at', now);
      await store.kvSet('last_sync_summary', txt);
    } catch (e7) { /* 忽略 */ }

    if (!summary.error) {
      summary.ok = true;
      if (manual) MF.ui.toast('同步完成：' + txt, summary.rejected > 0 ? 'info' : 'ok');
    }
    if (!summary.error && summary.units_msg) {
      try { MF.ui.toast(summary.units_msg, 'ok', 3400); } catch (eUm) { /* 忽略 */ }
    }
    if (!summary.error && summary.conflicts > 0) {
      try { MF.ui.toast('有 ' + summary.conflicts + ' 条强制推送记录已送达主程序，等待管理员对比前期数据后合并或删除', 'info', 4600); } catch (eCm) { /* 忽略 */ }
    }
    return summary;
  }

  function run(opts) {
    if (running) return running;
    var p = doRun(opts || {}).catch(async function (e) {
      try { await store.resetUploading(); } catch (e2) { /* 忽略 */ }
      var manual = !!(opts && opts.manual);
      if (manual) MF.ui.toast('同步出错：' + util.errMsg(e), 'err');
      return { ok: false, forms_updated: 0, uploaded: 0, rejected: 0, total: 0, error: util.errMsg(e) };
    }).then(function (summary) {
      running = null;
      MF.bus.emit('sync:end', summary);
      return summary;
    });
    running = p;
    return p;
  }

  MF.sync = {
    run: run,
    pullMine: pullMine,
    syncTodos: syncTodos,
    setTodoDone: setTodoDone,
    flushTodoReceipts: flushTodoReceipts,
    isRunning: function () { return !!running; }
  };
})();

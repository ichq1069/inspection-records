/* 队员填报 · 待办与消息通知：本地通知历史、弹窗提醒、系统通知（APK 原生 / 浏览器） */
(function () {
  'use strict';
  var MF = window.MF = window.MF || {};
  var util = MF.util, store = MF.store, ui = MF.ui;
  var MAX = 120;
  var notices = {};

  function safeKey(item) {
    if (item.key) return String(item.key);
    return [item.type || 'info', item.record_uid || '', item.todo_id || '', item.title || '', item.created_at || ''].join(':');
  }

  /* 已完成待办 id 集合：已完成待办不再生成 / 下发通知，未读红点也不计入 */
  async function doneTodoIdMap() {
    var map = {};
    try {
      var todos = await store.kvGet('todos', []);
      if (Array.isArray(todos)) {
        for (var i = 0; i < todos.length; i++) {
          var td = todos[i];
          if (td && td.id !== null && td.id !== undefined && td.done) map[String(td.id)] = true;
        }
      }
    } catch (e) { /* 忽略 */ }
    return map;
  }

  notices.load = async function () {
    try {
      var l = await store.kvGet('notices', []);
      return Array.isArray(l) ? l : [];
    } catch (e) {
      return [];
    }
  };

  notices.save = async function (list) {
    var l = Array.isArray(list) ? list.slice(0, MAX) : [];
    try { await store.kvSet('notices', l); } catch (e) { /* 忽略 */ }
    try { MF.bus.emit('notices', l); } catch (e2) { /* 忽略 */ }
    return l;
  };

  notices.unreadCount = async function () {
    var l = await notices.load();
    var doneMap = await doneTodoIdMap();
    var n = 0;
    for (var i = 0; i < l.length; i++) {
      var it = l[i];
      if (!it || it.read) continue;
      if (it.type === 'todo' && it.todo_id !== null && it.todo_id !== undefined && doneMap[String(it.todo_id)]) continue;
      n++;
    }
    return n;
  };

  notices.markRead = async function (id) {
    var l = await notices.load();
    var changed = false;
    for (var i = 0; i < l.length; i++) {
      if (l[i] && l[i].id === id && !l[i].read) { l[i].read = true; changed = true; }
    }
    if (changed) await notices.save(l);
    return changed;
  };

  notices.markAllRead = async function () {
    var l = await notices.load();
    var changed = false;
    for (var i = 0; i < l.length; i++) {
      if (l[i] && !l[i].read) { l[i].read = true; changed = true; }
    }
    if (changed) await notices.save(l);
    return changed;
  };

  /* 按条件批量标记已读（只保存有变化时，保存会触发 notices 事件刷新顶栏红点角标） */
  notices.markReadWhere = async function (pred) {
    if (typeof pred !== 'function') return 0;
    var l = await notices.load();
    var changed = 0;
    for (var i = 0; i < l.length; i++) {
      if (l[i] && !l[i].read && pred(l[i])) { l[i].read = true; changed++; }
    }
    if (changed) await notices.save(l);
    return changed;
  };

  notices.markReturnRead = function (recordUid) {
    if (recordUid === null || recordUid === undefined || recordUid === '') return Promise.resolve(0);
    var k = String(recordUid);
    return notices.markReadWhere(function (n) { return n.type === 'return' && String(n.record_uid || '') === k; });
  };

  notices.markFormRead = function (formId) {
    if (formId === null || formId === undefined || formId === '') return Promise.resolve(0);
    var k = String(formId);
    return notices.markReadWhere(function (n) { return n.type === 'form' && String(n.form_id || '') === k; });
  };

  notices.markTodoRead = function (todoId) {
    if (todoId === null || todoId === undefined || todoId === '') return Promise.resolve(0);
    var k = String(todoId);
    return notices.markReadWhere(function (n) { return n.type === 'todo' && n.todo_id !== null && n.todo_id !== undefined && String(n.todo_id) === k; });
  };

  /* 已完成待办对应的未读通知自动标记已读（清除红点） */
  notices.markDoneTodoRead = async function () {
    var doneMap = await doneTodoIdMap();
    if (!Object.keys(doneMap).length) return 0;
    return notices.markReadWhere(function (n) {
      return n.type === 'todo' && n.todo_id !== null && n.todo_id !== undefined && !!doneMap[String(n.todo_id)];
    });
  };

  notices.markAnnounceRead = function () {
    return notices.markReadWhere(function (n) { return n.type === 'announce'; });
  };

  /* 点击某条通知：该通知 + 同一表单 / 同一退回记录 / 同一待办的未读通知一起标记已读 */
  notices.markNoticeRead = function (nt) {
    if (!nt) return Promise.resolve(0);
    var id = nt.id || '';
    var key = nt.key || '';
    return notices.markReadWhere(function (n) {
      if ((id && n.id === id) || (key && n.key === key)) return true;
      if (nt.type === 'form' && nt.form_id && n.type === 'form' && String(n.form_id) === String(nt.form_id)) return true;
      if (nt.type === 'return' && nt.record_uid && n.type === 'return' && String(n.record_uid) === String(nt.record_uid)) return true;
      if (nt.type === 'todo' && nt.todo_id !== null && nt.todo_id !== undefined && n.type === 'todo' && String(n.todo_id) === String(nt.todo_id)) return true;
      return false;
    });
  };

  /* 按页面跳转目标标记已读：打开退回记录（#/detail?uid= / #/fill?record= / #/fill?synced=）或表单卡片（#/fill?form=） */
  notices.markForTarget = function (target) {
    var t = String(target || '');
    if (!t) return Promise.resolve(0);
    function dec(v) { try { return decodeURIComponent(String(v).replace(/\+/g, ' ')); } catch (e) { return String(v); } }
    var jobs = [];
    var m = /[?&](?:uid|record)=([^&#]+)/.exec(t);
    if (m) jobs.push(notices.markReturnRead(dec(m[1])));
    var ms = /[?&]synced=([^&#]+)/.exec(t);
    if (ms) jobs.push(notices.markReturnRead(dec(ms[1])));
    var mf = /[?&]form=([^&#]+)/.exec(t);
    if (mf) jobs.push(notices.markFormRead(dec(mf[1])));
    return Promise.all(jobs).then(function (arr) { var n = 0; for (var i = 0; i < arr.length; i++) n += Number(arr[i]) || 0; return n; });
  };

  notices.systemNotify = function (title, body, tag) {
    var t = String(title || '队员填报提醒');
    var b = String(body || '');
    try {
      if (window.XFNative && typeof window.XFNative.notifyMessage === 'function') {
        window.XFNative.notifyMessage(t, b, String(tag || (Date.now())));
        return true;
      }
    } catch (e) { /* 忽略原生通知失败 */ }
    try {
      if (window.Notification && window.Notification.permission === 'granted') {
        new window.Notification(t, { body: b, tag: String(tag || 'xf-msg') });
        return true;
      }
    } catch (e2) { /* 忽略 */ }
    return false;
  };

  function showPopup(newItems) {
    if (!newItems || !newItems.length) return;
    try {
      var sheet = ui.openSheet('新消息提醒（' + newItems.length + '）');
      var body = sheet.body;
      var n = Math.min(newItems.length, 6);
      for (var i = 0; i < n; i++) {
        (function (it) {
          var card = util.el('button', 'notice-pop-item');
          card.type = 'button';
          card.appendChild(util.el('div', 'notice-pop-title', it.title || '提醒'));
          if (it.body) card.appendChild(util.el('div', 'notice-pop-body', it.body));
          card.addEventListener('click', async function () {
            try { await notices.markNoticeRead(it); } catch (eR) { /* 忽略 */ }
            try { sheet.close(); } catch (eC) { /* 忽略 */ }
            var target = '#/messages';
            if (it.type === 'return') target = '#/records?tab=outbox';
            else if (it.type === 'form') target = '#/home';
            try { MF.app.navigate(target); } catch (eN) { /* 忽略 */ }
          });
          body.appendChild(card);
        })(newItems[i]);
      }
      if (newItems.length > n) {
        body.appendChild(util.el('div', 'notice-pop-more', '还有 ' + (newItems.length - n) + ' 条新消息，请在「待办与消息」查看'));
      }
      var acts = util.el('div', 'notice-pop-actions');
      var later = util.el('button', 'btn btn-ghost', '稍后处理');
      later.type = 'button';
      later.addEventListener('click', function () { sheet.close(); });
      var go = util.el('button', 'btn btn-primary', '查看待办与消息');
      go.type = 'button';
      go.addEventListener('click', function () {
        sheet.close();
        try { MF.app.navigate('#/messages'); } catch (e) { /* 忽略 */ }
      });
      acts.appendChild(later);
      acts.appendChild(go);
      body.appendChild(acts);
    } catch (e) { /* 忽略弹窗失败 */ }
  }

  /* 新增通知（按 key 去重）：保存本地历史 → 系统通知 → 应用内弹窗提醒 */
  notices.notify = async function (items, opts) {
    opts = opts || {};
    var incoming = Array.isArray(items) ? items : (items ? [items] : []);
    if (!incoming.length) return [];
    var list = await notices.load();
    var existing = {};
    for (var i = 0; i < list.length; i++) {
      if (list[i] && list[i].key) existing[list[i].key] = true;
    }
    var added = [];
    var now = util.isoWithOffset(new Date());
    var doneMap = await doneTodoIdMap();
    for (var j = 0; j < incoming.length; j++) {
      var it = incoming[j];
      if (!it || typeof it !== 'object') continue;
      /* 已完成的待办不再生成新通知，也不弹窗 / 发系统推送 */
      if (it.type === 'todo' && it.todo_id !== null && it.todo_id !== undefined && doneMap[String(it.todo_id)]) continue;
      var key = safeKey(it);
      if (existing[key]) continue;
      existing[key] = true;
      var rec = {
        id: 'n_' + util.uuidV4(),
        key: key,
        type: it.type || 'info',
        title: it.title || '提醒',
        body: it.body || '',
        record_uid: it.record_uid || '',
        form_id: it.form_id || '',
        todo_id: (it.todo_id !== undefined && it.todo_id !== null) ? it.todo_id : null,
        created_at: it.created_at || now,
        read: false
      };
      added.push(rec);
      list.unshift(rec);
    }
    if (!added.length) return [];
    await notices.save(list.slice(0, MAX));
    if (opts.system !== false) {
      var maxSys = Math.min(added.length, 3);
      for (var k = 0; k < maxSys; k++) {
        notices.systemNotify(added[k].title, added[k].body || '', added[k].key);
      }
    }
    if (opts.popup !== false) showPopup(added);
    return added;
  };

  notices.badgeCount = async function () {
    var unread = await notices.unreadCount();
    var todos = [];
    try { todos = await store.kvGet('todos', []); } catch (e) { todos = []; }
    var undone = 0;
    if (Array.isArray(todos)) {
      for (var i = 0; i < todos.length; i++) {
        if (todos[i] && !todos[i].done) undone++;
      }
    }
    return unread + undone;
  };

  MF.notices = notices;
})();

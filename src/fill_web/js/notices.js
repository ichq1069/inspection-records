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
    var n = 0;
    for (var i = 0; i < l.length; i++) {
      if (l[i] && !l[i].read) n++;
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
        var it = newItems[i];
        var card = util.el('div', 'notice-pop-item');
        card.appendChild(util.el('div', 'notice-pop-title', it.title || '提醒'));
        if (it.body) card.appendChild(util.el('div', 'notice-pop-body', it.body));
        body.appendChild(card);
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
    for (var j = 0; j < incoming.length; j++) {
      var it = incoming[j];
      if (!it || typeof it !== 'object') continue;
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

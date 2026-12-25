/* 队员填报 · 本地存储：身份（localStorage）+ 按队员分库的 IndexedDB 封装 */
(function () {
  'use strict';
  var MF = window.MF = window.MF || {};
  var util = MF.util;
  var LS_IDENT = 'member_fill_identities';
  var LS_SETTINGS = 'member_fill_settings';
  var STORES = ['kv', 'forms', 'form_versions', 'drafts', 'blobs', 'outbox', 'synced', 'units'];
  var KEYPATHS = {
    kv: 'key',
    forms: 'id',
    form_versions: 'key',
    drafts: 'draft_id',
    blobs: 'uid',
    outbox: 'record_uid',
    synced: 'record_uid',
    units: 'name'
  };
  var db = null;
  var dbName = '';
  var store = {};

  /* ---------------- 身份信息 ---------------- */

  store.loadIdentities = function () {
    try {
      var raw = window.localStorage.getItem(LS_IDENT);
      var o = raw ? JSON.parse(raw) : null;
      if (!o || typeof o !== 'object') o = {};
      if (!o.items || typeof o.items !== 'object') o.items = {};
      if (typeof o.current !== 'string') o.current = '';
      return o;
    } catch (e) {
      return { current: '', items: {} };
    }
  };

  store.saveIdentities = function (o) {
    window.localStorage.setItem(LS_IDENT, JSON.stringify(o));
  };

  store.identKey = function (serverUrl, memberId) {
    return String(serverUrl) + '#' + String(memberId);
  };

  store.currentIdentity = function () {
    var all = store.loadIdentities();
    var it = all.items[all.current];
    if (!it || typeof it !== 'object') return null;
    return {
      key: all.current,
      server_url: it.server_url || '',
      token: it.token || '',
      member: it.member || { id: null, name: '' },
      last_used_at: it.last_used_at || ''
    };
  };

  /* 只有带令牌的当前身份才算已配对 */
  store.pairedIdentity = function () {
    var it = store.currentIdentity();
    return (it && it.token) ? it : null;
  };

  store.upsertIdentity = function (serverUrl, token, member) {
    var all = store.loadIdentities();
    var key = store.identKey(serverUrl, member.id);
    all.items[key] = {
      server_url: serverUrl,
      token: token || '',
      member: { id: member.id, name: member.name == null ? '' : String(member.name) },
      last_used_at: util.isoWithOffset(new Date())
    };
    all.current = key;
    store.saveIdentities(all);
    return key;
  };

  store.updateIdentityMember = function (key, member) {
    var all = store.loadIdentities();
    if (!all.items[key]) return false;
    var cur = all.items[key].member || {};
    if (cur.name === member.name && cur.id === member.id) return false;
    all.items[key].member = { id: member.id, name: member.name == null ? '' : String(member.name) };
    store.saveIdentities(all);
    return true;
  };

  store.clearToken = function (key) {
    var all = store.loadIdentities();
    if (!all.items[key]) return;
    all.items[key].token = '';
    store.saveIdentities(all);
  };

  store.setCurrent = function (key) {
    var all = store.loadIdentities();
    if (!all.items[key]) return false;
    all.current = key;
    store.saveIdentities(all);
    return true;
  };

  store.removeIdentity = function (key) {
    var all = store.loadIdentities();
    if (all.items[key]) delete all.items[key];
    if (all.current === key) all.current = '';
    store.saveIdentities(all);
  };

  /* ---------------- 设置 ---------------- */

  store.loadSettings = function () {
    try {
      var raw = window.localStorage.getItem(LS_SETTINGS);
      var o = raw ? JSON.parse(raw) : null;
      if (!o || typeof o !== 'object') o = {};
      return { auto_sync: o.auto_sync !== false, cloud_auto: o.cloud_auto !== false };
    } catch (e) {
      return { auto_sync: true, cloud_auto: true };
    }
  };

  store.saveSettings = function (s) {
    var cur = store.loadSettings();
    var out = {
      auto_sync: (s && s.auto_sync !== undefined) ? !!s.auto_sync : cur.auto_sync,
      cloud_auto: (s && s.cloud_auto !== undefined) ? !!s.cloud_auto : cur.cloud_auto
    };
    window.localStorage.setItem(LS_SETTINGS, JSON.stringify(out));
    return out;
  };

  /* ---------------- IndexedDB ---------------- */

  store.dbNameFor = function (serverUrl, memberId) {
    return 'member_fill_' + util.djb2(serverUrl) + '_' + memberId;
  };

  store.getDbName = function () { return dbName; };
  store.hasDb = function () { return !!db; };

  store.closeDb = function () {
    if (db) {
      try { db.close(); } catch (e) { /* 忽略 */ }
    }
    db = null;
    dbName = '';
  };

  store.openDb = function (serverUrl, memberId) {
    store.closeDb();
    return new Promise(function (resolve, reject) {
      if (!window.indexedDB) {
        reject(new Error('当前浏览器不支持 IndexedDB 本地存储'));
        return;
      }
      var name = store.dbNameFor(serverUrl, memberId);
      var req;
      try {
        req = window.indexedDB.open(name, 1);
      } catch (e) {
        reject(new Error('无法打开本地数据库：' + util.errMsg(e)));
        return;
      }
      var settled = false;
      req.onupgradeneeded = function (ev) {
        var d = ev.target.result;
        for (var i = 0; i < STORES.length; i++) {
          var s = STORES[i];
          if (!d.objectStoreNames.contains(s)) {
            d.createObjectStore(s, { keyPath: KEYPATHS[s] });
          }
        }
      };
      req.onsuccess = function () {
        if (settled) {
          try { req.result.close(); } catch (e2) { /* 忽略 */ }
          return;
        }
        settled = true;
        db = req.result;
        dbName = name;
        try {
          db.onversionchange = function () {
            try { db.close(); } catch (e3) { /* 忽略 */ }
            db = null;
          };
        } catch (e4) { /* 忽略 */ }
        resolve(db);
      };
      req.onerror = function () {
        if (settled) return;
        settled = true;
        reject(new Error('打开本地数据库失败：' + (req.error && req.error.message ? req.error.message : '未知错误')));
      };
      req.onblocked = function () {
        if (settled) return;
        settled = true;
        reject(new Error('本地数据库被其他页面占用，请关闭其他标签页后重试'));
      };
    });
  };

  store.deleteDb = function (serverUrl, memberId) {
    if (!window.indexedDB) return Promise.resolve();
    var name = store.dbNameFor(serverUrl, memberId);
    if (db && dbName === name) store.closeDb();
    return new Promise(function (resolve, reject) {
      var req;
      try {
        req = window.indexedDB.deleteDatabase(name);
      } catch (e) {
        reject(new Error('删除本地数据库失败：' + util.errMsg(e)));
        return;
      }
      var settled = false;
      req.onsuccess = function () {
        if (settled) return;
        settled = true;
        resolve();
      };
      req.onerror = function () {
        if (settled) return;
        settled = true;
        reject(new Error('删除本地数据库失败'));
      };
      req.onblocked = function () {
        if (settled) return;
        settled = true;
        reject(new Error('本地数据库被其他页面占用，请关闭其他标签页后重试'));
      };
    });
  };

  function requireDb() {
    if (!db) throw new Error('本地数据库尚未打开，请先配对');
    return db;
  }

  function reqP(req) {
    return new Promise(function (resolve, reject) {
      req.onsuccess = function () { resolve(req.result); };
      req.onerror = function () { reject(req.error || new Error('本地数据库操作失败')); };
    });
  }

  store.get = function (storeName, key) {
    try {
      var d = requireDb();
      return reqP(d.transaction(storeName, 'readonly').objectStore(storeName).get(key));
    } catch (e) {
      return Promise.reject(e);
    }
  };

  store.getAll = function (storeName) {
    try {
      var d = requireDb();
      return reqP(d.transaction(storeName, 'readonly').objectStore(storeName).getAll());
    } catch (e) {
      return Promise.reject(e);
    }
  };

  function writeOp(storeName, fn) {
    try {
      var d = requireDb();
      var t = d.transaction(storeName, 'readwrite');
      var p = new Promise(function (resolve, reject) {
        t.oncomplete = function () { resolve(); };
        t.onerror = function () { reject(t.error || new Error('本地数据库写入失败')); };
        t.onabort = function () { reject(t.error || new Error('本地数据库写入被中止（可能存储空间不足）')); };
      });
      fn(t.objectStore(storeName));
      return p;
    } catch (e) {
      return Promise.reject(e);
    }
  }

  store.put = function (storeName, value) {
    return writeOp(storeName, function (os) { os.put(value); }).then(function () { return value; });
  };

  store.del = function (storeName, key) {
    return writeOp(storeName, function (os) { os['delete'](key); });
  };

  store.clear = function (storeName) {
    return writeOp(storeName, function (os) { os.clear(); });
  };

  store.putMany = function (storeName, values) {
    return writeOp(storeName, function (os) {
      for (var i = 0; i < values.length; i++) os.put(values[i]);
    });
  };

  store.replaceStore = function (storeName, values) {
    return writeOp(storeName, function (os) {
      os.clear();
      for (var i = 0; i < values.length; i++) os.put(values[i]);
    });
  };

  store.kvGet = function (key, def) {
    return store.get('kv', key).then(function (row) {
      return (row && row.value !== undefined) ? row.value : def;
    }, function () {
      return def;
    });
  };

  store.kvSet = function (key, value) {
    return store.put('kv', { key: key, value: value });
  };

  /* 启动时把残留的 uploading 重置为 pending */
  store.resetUploading = async function () {
    if (!db) return 0;
    var list = await store.getAll('outbox');
    var n = 0;
    for (var i = 0; i < list.length; i++) {
      if (list[i] && list[i].status === 'uploading') {
        list[i].status = 'pending';
        list[i].updated_at = util.isoWithOffset(new Date());
        await store.put('outbox', list[i]);
        n++;
      }
    }
    return n;
  };

  /* 不可变表单快照（form_versions 值），key = form_id + "@" + version */
  store.snapshotOf = function (form) {
    return {
      key: String(form.id) + '@' + (Number(form.version) || 1),
      id: String(form.id),
      name: form.name == null ? '' : String(form.name),
      description: form.description == null ? '' : String(form.description),
      version: Number(form.version) || 1,
      hash: form.hash == null ? '' : String(form.hash),
      published_at: form.published_at == null ? '' : String(form.published_at),
      auto_sync: form.auto_sync === false ? false : true,
      quota_limit: Math.max(0, Math.floor(Number(form.quota_limit) || 0)),
      quota_used: Math.max(0, Math.floor(Number(form.quota_used) || 0)),
      unit_quota: (form.unit_quota && typeof form.unit_quota === 'object') ? JSON.parse(JSON.stringify(form.unit_quota)) : null,
      fields: Array.isArray(form.fields) ? form.fields : []
    };
  };

  /* 先按 form_id@version 取快照，缺失时回退 forms 里的最新表单 */
  store.getSnapshot = async function (formId, version) {
    if (!db) return null;
    var snap = null;
    if (version !== undefined && version !== null) {
      try {
        snap = await store.get('form_versions', String(formId) + '@' + String(version));
      } catch (e) {
        snap = null;
      }
    }
    if (snap) return snap;
    try {
      return (await store.get('forms', String(formId))) || null;
    } catch (e2) {
      return null;
    }
  };

  store.formName = async function (formId, version) {
    if (!db) return '未知表单';
    var snap = await store.getSnapshot(formId, version);
    return (snap && snap.name) ? String(snap.name) : '未知表单';
  };

  store.normMeta = function (m) {
    return {
      uid: String(m && m.uid != null ? m.uid : ''),
      name: (m && m.name != null) ? String(m.name) : '',
      mime: (m && m.mime != null) ? String(m.mime) : '',
      size: (m && isFinite(Number(m.size))) ? Number(m.size) : 0,
      width: (m && isFinite(Number(m.width))) ? Number(m.width) : 0,
      height: (m && isFinite(Number(m.height))) ? Number(m.height) : 0,
      remote: !!(m && m.remote)
    };
  };

  /* 从记录 data 中收集所有附件元数据的 uid（image/file 字段的值是含 uid 的对象数组） */
  store.collectUidsFromData = function (data, set) {
    set = set || {};
    if (!data || typeof data !== 'object') return set;
    var keys = Object.keys(data);
    for (var i = 0; i < keys.length; i++) {
      var v = data[keys[i]];
      if (!Array.isArray(v)) continue;
      for (var j = 0; j < v.length; j++) {
        var it = v[j];
        if (it && typeof it === 'object' && typeof it.uid === 'string' && it.uid) set[it.uid] = true;
      }
    }
    return set;
  };

  /* 只删除同时不被任何草稿或待同步记录引用的 blob */
  store.cleanupUnreferenced = async function (uids) {
    if (!db) return;
    var list = [];
    if (Array.isArray(uids)) list = uids.slice();
    else if (uids && typeof uids === 'object') list = Object.keys(uids);
    if (!list.length) return;
    var refs = {};
    var drafts = await store.getAll('drafts');
    for (var i = 0; i < drafts.length; i++) store.collectUidsFromData(drafts[i].data, refs);
    var outbox = await store.getAll('outbox');
    for (var k = 0; k < outbox.length; k++) store.collectUidsFromData(outbox[k].data, refs);
    for (var n = 0; n < list.length; n++) {
      var uid = list[n];
      if (!uid || refs[uid]) continue;
      try { await store.del('blobs', uid); } catch (e) { /* 忽略单个删除失败 */ }
    }
  };

  MF.store = store;
})();

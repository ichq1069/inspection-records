/* 队员填报 · 基础工具（ES2017，纯本地、无外网依赖） */
(function () {
  'use strict';
  var MF = window.MF = window.MF || {};
  var util = {};
  var FALLBACK_APP_VERSION = '1.14.0';
  /* APK 壳会在页面加载完成后注入 window.XFAppVersion（真实安装包版本号）；动态读取避免页面里写死 1.0.0 */
  try {
    Object.defineProperty(util, 'APP_VERSION', {
      enumerable: true,
      get: function () {
        try {
          if (window.XFAppVersion) return String(window.XFAppVersion);
        } catch (e) { /* 忽略 */ }
        return FALLBACK_APP_VERSION;
      }
    });
  } catch (e) {
    util.APP_VERSION = FALLBACK_APP_VERSION;
  }

  util.el = function (tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = String(text);
    return e;
  };

  util.bytesToHex = function (bytes) {
    var s = '';
    for (var i = 0; i < bytes.length; i++) {
      var b = bytes[i] & 0xff;
      s += (b < 16 ? '0' : '') + b.toString(16);
    }
    return s;
  };

  util.randomBytes = function (arr) {
    var c = window.crypto || window.msCrypto;
    if (c && typeof c.getRandomValues === 'function') {
      try { c.getRandomValues(arr); return arr; } catch (e) { /* 回退 Math.random */ }
    }
    for (var i = 0; i < arr.length; i++) arr[i] = Math.floor(Math.random() * 256);
    return arr;
  };

  util.randHex = function (n) {
    n = Math.max(1, Math.floor(Number(n) || 1));
    var bytes = new Uint8Array(Math.ceil(n / 2));
    util.randomBytes(bytes);
    return util.bytesToHex(bytes).slice(0, n);
  };

  /* UUID v4（自行用 getRandomValues 生成，非安全上下文可用） */
  util.uuidV4 = function () {
    var bytes = new Uint8Array(16);
    util.randomBytes(bytes);
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    var h = util.bytesToHex(bytes);
    return h.slice(0, 8) + '-' + h.slice(8, 12) + '-' + h.slice(12, 16) + '-' + h.slice(16, 20) + '-' + h.slice(20, 32);
  };

  /* 附件 uid：a + 32 位小写 hex，匹配 /^a[0-9a-f]{32}$/ */
  util.attUid = function () { return 'a' + util.randHex(32); };

  /* 批次号：b_ + 12 位小写 hex */
  util.batchId = function () { return 'b_' + util.randHex(12); };

  /* djb2 32 位哈希 → 8 位 hex */
  util.djb2 = function (str) {
    var h = 5381;
    str = String(str == null ? '' : str);
    for (var i = 0; i < str.length; i++) {
      h = ((h << 5) + h + str.charCodeAt(i)) >>> 0;
    }
    return ('0000000' + h.toString(16)).slice(-8);
  };

  util.escapeHtml = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (ch) {
      if (ch === '&') return '&amp;';
      if (ch === '<') return '&lt;';
      if (ch === '>') return '&gt;';
      if (ch === '"') return '&quot;';
      return '&#39;';
    });
  };

  util.pad2 = function (n) { return (n < 10 ? '0' : '') + n; };

  util.todayStr = function (d) {
    d = d || new Date();
    return d.getFullYear() + '-' + util.pad2(d.getMonth() + 1) + '-' + util.pad2(d.getDate());
  };

  /* 本地时间 ISO 8601 带时区偏移：2026-12-25T10:30:00+08:00 */
  util.isoWithOffset = function (d) {
    d = d || new Date();
    var off = -d.getTimezoneOffset();
    var sign = off >= 0 ? '+' : '-';
    var abs = Math.abs(off);
    return d.getFullYear() + '-' + util.pad2(d.getMonth() + 1) + '-' + util.pad2(d.getDate()) +
      'T' + util.pad2(d.getHours()) + ':' + util.pad2(d.getMinutes()) + ':' + util.pad2(d.getSeconds()) +
      sign + util.pad2(Math.floor(abs / 60)) + ':' + util.pad2(abs % 60);
  };

  util.parseDate = function (v) {
    if (v === null || v === undefined || v === '') return null;
    var d = (v instanceof Date) ? v : new Date(v);
    if (isNaN(d.getTime())) return null;
    return d;
  };

  util.formatTime = function (v) {
    if (!v) return '';
    var d = (v instanceof Date) ? v : util.parseDate(v);
    if (!d) return String(v);
    return d.getFullYear() + '-' + util.pad2(d.getMonth() + 1) + '-' + util.pad2(d.getDate()) +
      ' ' + util.pad2(d.getHours()) + ':' + util.pad2(d.getMinutes());
  };

  util.formatSize = function (bytes) {
    var n = Number(bytes);
    if (!isFinite(n) || n < 0) return '0 B';
    if (n < 1024) return Math.round(n) + ' B';
    if (n < 1024 * 1024) return (n / 1024).toFixed(n / 1024 < 10 ? 1 : 0) + ' KB';
    var mb = n / 1024 / 1024;
    return mb.toFixed(mb < 10 ? 2 : 1) + ' MB';
  };

  /* 主程序地址规范化：去尾部斜杠，缺协议自动补 http 协议前缀，粘贴 /fill/ 页面地址也能识别 */
  util.normalizeServerUrl = function (raw) {
    var s = util.trim(raw);
    if (!s) return '';
    s = s.replace(/\/+$/, '');
    if (!/^[a-z][a-z0-9+.\-]*:\/\//i.test(s)) {
      s = 'http://' + s;
    }
    s = s.replace(/^https?:\/\//i, function (m) { return m.toLowerCase(); });
    s = s.replace(/\/+$/, '');
    s = s.replace(/\/fill(\/index\.html)?$/i, '');
    s = s.replace(/\/+$/, '');
    return s;
  };

  util.trim = function (s) { return String(s == null ? '' : s).replace(/^\s+|\s+$/g, ''); };

  util.clone = function (obj) {
    if (obj === undefined) return undefined;
    return JSON.parse(JSON.stringify(obj));
  };

  util.errMsg = function (e) {
    if (!e) return '未知错误';
    if (typeof e === 'string') return e;
    return e.message ? String(e.message) : '未知错误';
  };

  /* 网络类错误的友好中文说明 */
  util.errText = function (e) {
    if (!e) return '未知错误';
    if (e.status === 0 || e.code === 'TIMEOUT' || e.code === 'NETWORK' || e.code === 'ABORTED') {
      return '连接超时或网络不可达，请检查地址与局域网连接';
    }
    return util.errMsg(e);
  };

  util.hasKeys = function (o) {
    if (!o) return false;
    for (var k in o) {
      if (Object.prototype.hasOwnProperty.call(o, k)) return true;
    }
    return false;
  };

  /* 极简事件总线：sync / identity / data 等跨模块通知 */
  var listeners = {};
  MF.bus = {
    on: function (evt, fn) {
      (listeners[evt] || (listeners[evt] = [])).push(fn);
    },
    emit: function (evt, data) {
      var arr = listeners[evt];
      if (!arr) return;
      var copy = arr.slice();
      for (var i = 0; i < copy.length; i++) {
        try { copy[i](data); } catch (e) {
          if (window.console && window.console.error) window.console.error(e);
        }
      }
    }
  };

  MF.util = util;
})();

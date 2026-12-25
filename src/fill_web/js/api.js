/* 队员填报 · 网络接口（同源 /api/fill/v1/*，XHR 超时 + fetch/XHR 上传） */
(function () {
  'use strict';
  var MF = window.MF = window.MF || {};
  var util = MF.util;
  var api = {};

  api.BASE_PATH = '/api/fill/v1';

  api.makeError = function (code, message, status, data) {
    var err = new Error(message || '请求失败');
    err.code = code || 'ERROR';
    err.status = status || 0;
    err.data = data || null;
    return err;
  };

  function httpMessage(status) {
    if (status === 400) return '请求格式错误（400）';
    if (status === 401) return '配对已失效，请重新配对（401）';
    if (status === 403) return '账号已停用或无权限（403）';
    if (status === 404) return '接口不存在（404），请确认主程序版本';
    if (status === 413) return '批次过大（413）';
    if (status === 429) return '操作过于频繁，请稍后再试（429）';
    if (status >= 500) return '服务器内部错误（' + status + '）';
    return '请求失败（HTTP ' + status + '）';
  }

  api.httpMessage = httpMessage;

  /* 主程序地址：优先已配对/当前身份地址，否则在 Web 托管环境下取页面来源 */
  api.defaultServerUrl = function () {
    try {
      var loc = window.location;
      if (!loc) return '';
      if ((loc.protocol === 'http:' || loc.protocol === 'https:') && loc.host && loc.hostname !== 'appassets.androidplatform.net') {
        return loc.protocol + '//' + loc.host;
      }
    } catch (e) { /* 忽略 */ }
    try {
      if (window.XFDefaultServer) return String(window.XFDefaultServer); /* APK 壳注入的默认主程序地址 */
    } catch (e0) { /* 忽略 */ }
    return '';
  };

  api.apiUrl = function (baseUrl, path) {
    var base = util.normalizeServerUrl(baseUrl);
    if (!base) throw api.makeError('NO_SERVER', '请先填写主程序地址', 0, null);
    return base + api.BASE_PATH + path;
  };

  /* JSON 接口：XMLHttpRequest（所有旧 WebView 均支持 timeout） */
  function jsonRequest(method, url, body, token, timeoutMs) {
    return new Promise(function (resolve, reject) {
      var xhr;
      try {
        xhr = new XMLHttpRequest();
      } catch (e) {
        reject(api.makeError('NETWORK', '当前环境不支持网络请求', 0, null));
        return;
      }
      try {
        xhr.open(method, url, true);
      } catch (e2) {
        reject(api.makeError('BAD_URL', '主程序地址格式不正确', 0, null));
        return;
      }
      xhr.timeout = timeoutMs || 15000;
      try {
        xhr.setRequestHeader('Accept', 'application/json');
        if (body !== undefined && body !== null) xhr.setRequestHeader('Content-Type', 'application/json; charset=utf-8');
        if (token) xhr.setRequestHeader('Authorization', 'Bearer ' + token);
      } catch (e3) { /* 忽略 */ }
      xhr.onload = function () {
        var data = null;
        try { data = xhr.responseText ? JSON.parse(xhr.responseText) : null; } catch (e4) { data = null; }
        if (xhr.status >= 200 && xhr.status < 300) {
          if (data && typeof data === 'object') {
            resolve(data);
          } else {
            reject(api.makeError('BAD_RESPONSE', '服务器返回了无法识别的内容（HTTP ' + xhr.status + '）', xhr.status, null));
          }
          return;
        }
        var code = (data && data.code) || ('HTTP_' + xhr.status);
        var msg = (data && data.message) || httpMessage(xhr.status);
        reject(api.makeError(code, msg, xhr.status, data));
      };
      xhr.onerror = function () { reject(api.makeError('NETWORK', '网络连接失败', 0, null)); };
      xhr.ontimeout = function () { reject(api.makeError('TIMEOUT', '连接超时', 0, null)); };
      xhr.onabort = function () { reject(api.makeError('ABORTED', '请求已取消', 0, null)); };
      try {
        xhr.send((body !== undefined && body !== null) ? JSON.stringify(body) : null);
      } catch (e5) {
        reject(api.makeError('NETWORK', '网络请求发送失败', 0, null));
      }
    });
  }

  /* 1. 连通性检查，2.5 秒超时 */
  api.ping = function (baseUrl, timeoutMs) {
    var url;
    try {
      url = api.apiUrl(baseUrl, '/ping') + '?_=' + Date.now();
    } catch (e) {
      return Promise.reject(e);
    }
    return jsonRequest('GET', url, null, '', timeoutMs || 2500).then(function (data) {
      if (!data || data.ok !== true) {
        throw api.makeError('BAD_RESPONSE', '该地址不是有效的队员填报主程序服务', 200, data);
      }
      return data;
    });
  };

  /* 2. 配对码换设备令牌 */
  api.pair = function (baseUrl, payload) {
    var url;
    try {
      url = api.apiUrl(baseUrl, '/pair');
    } catch (e) {
      return Promise.reject(e);
    }
    return jsonRequest('POST', url, payload, '', 12000).then(function (data) {
      if (!data || typeof data.token !== 'string' || !data.token || !data.member || data.member.id === null || data.member.id === undefined) {
        throw api.makeError('BAD_RESPONSE', '配对响应异常，请确认主程序版本', 200, data);
      }
      return data;
    });
  };

  /* 3. 表单 / 单位库增量检查 */
  api.formsCheck = function (baseUrl, token, forms, unitsHash, localUnits) {
    var url;
    try {
      url = api.apiUrl(baseUrl, '/forms/check');
    } catch (e) {
      return Promise.reject(e);
    }
    var body = { forms: forms || {}, units_hash: unitsHash || '' };
    if (Array.isArray(localUnits) && localUnits.length) body.local_units = localUnits;
    return jsonRequest('POST', url, body, token, 15000).then(function (data) {
      if (!data || data.ok === false || !Array.isArray(data.forms)) {
        throw api.makeError('BAD_RESPONSE', '表单同步响应异常', 200, data);
      }
      return data;
    });
  };

  function parseSubmitResponse(status, ok, text) {
    var data = null;
    try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
    if (ok) {
      if (data && typeof data === 'object' && Array.isArray(data.results)) return data;
      throw api.makeError('BAD_RESPONSE', '上传响应异常（HTTP ' + status + '）', status, data);
    }
    var code = (data && data.code) || ('HTTP_' + status);
    var msg = (data && data.message) || httpMessage(status);
    throw api.makeError(code, msg, status, data);
  }

  function postFormXhr(url, token, formData, timeoutMs) {
    return new Promise(function (resolve, reject) {
      var xhr;
      try { xhr = new XMLHttpRequest(); } catch (e) { reject(api.makeError('NETWORK', '当前环境不支持网络请求', 0, null)); return; }
      xhr.open('POST', url, true);
      xhr.timeout = timeoutMs || 120000;
      xhr.setRequestHeader('Authorization', 'Bearer ' + token);
      xhr.onload = function () {
        try {
          resolve(parseSubmitResponse(xhr.status, xhr.status >= 200 && xhr.status < 300, xhr.responseText));
        } catch (err) { reject(err); }
      };
      xhr.onerror = function () { reject(api.makeError('NETWORK', '网络连接失败', 0, null)); };
      xhr.ontimeout = function () { reject(api.makeError('TIMEOUT', '上传超时', 0, null)); };
      xhr.onabort = function () { reject(api.makeError('ABORTED', '上传已取消', 0, null)); };
      try { xhr.send(formData); } catch (e2) { reject(api.makeError('NETWORK', '上传发送失败', 0, null)); }
    });
  }

  /* 4. 上传分批记录（multipart/form-data）：优先 fetch + AbortController，旧环境回退 XHR */
  api.submissions = function (baseUrl, token, formData) {
    var url = api.apiUrl(baseUrl, '/submissions');
    if (typeof window.fetch === 'function') {
      var ctrl = null;
      try {
        if (typeof window.AbortController === 'function') ctrl = new window.AbortController();
      } catch (e) { ctrl = null; }
      var opts = { method: 'POST', headers: { 'Authorization': 'Bearer ' + token }, body: formData };
      if (ctrl) opts.signal = ctrl.signal;
      var timedOut = false;
      var timer = null;
      if (ctrl) {
        timer = setTimeout(function () {
          timedOut = true;
          try { ctrl.abort(); } catch (e2) { /* 忽略 */ }
        }, 120000);
      }
      return window.fetch(url, opts).then(function (resp) {
        return resp.text().then(function (txt) {
          if (timer) clearTimeout(timer);
          return parseSubmitResponse(resp.status, resp.status >= 200 && resp.status < 300, txt);
        }, function () {
          if (timer) clearTimeout(timer);
          throw api.makeError('NETWORK', '读取上传响应失败', 0, null);
        });
      }, function () {
        if (timer) clearTimeout(timer);
        if (timedOut) throw api.makeError('TIMEOUT', '上传超时', 0, null);
        throw api.makeError('NETWORK', '网络连接失败', 0, null);
      });
    }
    return postFormXhr(url, token, formData, 120000);
  };

  /* 配对错误码 → 中文 */
  api.pairErrorText = function (e) {
    var code = e && e.code;
    if (code === 'PAIR_CODE_INVALID') return '配对码错误，请核对后重试';
    if (code === 'PAIR_CODE_EXPIRED') return '配对码已过期，请在主程序重新生成';
    if (code === 'RATE_LIMITED') return '尝试次数过多，请 5 分钟后再试';
    if (code === 'MEMBER_DISABLED') return '该队员已停用，请联系管理员';
    if (e && (e.status === 0 || code === 'TIMEOUT' || code === 'NETWORK')) return util.errText(e);
    return util.errMsg(e);
  };

  /* 在线心跳：上报待同步条数，返回主程序拉取请求（需用户在本机同意） */
  api.heartbeat = function (baseUrl, token, payload) {
    return jsonRequest('POST', api.apiUrl(baseUrl, '/heartbeat'), payload || {}, token, 8000);
  };

  /* 回应主程序拉取请求：accept / reject / done */
  api.pullRespond = function (baseUrl, token, payload) {
    return jsonRequest('POST', api.apiUrl(baseUrl, '/pull/respond'), payload || {}, token, 10000);
  };

  /* 拉取管理员退回的记录（设备确认收到后 ack，避免重复下发） */
  api.returnsCheck = function (baseUrl, token) {
    return jsonRequest('POST', api.apiUrl(baseUrl, '/returns'), {}, token, 12000);
  };
  api.returnsAck = function (baseUrl, token, recordUids) {
    return jsonRequest('POST', api.apiUrl(baseUrl, '/returns/ack'), { record_uids: recordUids || [] }, token, 10000);
  };

  /* 拉取自己已入库的提交记录（卸载重装 / 换机后经局域网恢复「已同步」记录） */
  api.mySubmissions = function (baseUrl, token, limit) {
    var url;
    try {
      url = api.apiUrl(baseUrl, '/my/submissions');
    } catch (e) {
      return Promise.reject(e);
    }
    return jsonRequest('POST', url, { limit: limit || 500 }, token, 15000).then(function (data) {
      if (!data || data.ok === false || !Array.isArray(data.items)) {
        throw api.makeError('BAD_RESPONSE', '我的提交响应异常', 200, data);
      }
      return data;
    });
  };

  /* 待办事项同步 / 标记完成 */
  api.todos = function (baseUrl, token) {
    var url;
    try { url = api.apiUrl(baseUrl, '/todos'); } catch (e) { return Promise.reject(e); }
    return jsonRequest('POST', url, {}, token, 12000).then(function (data) {
      if (!data || data.ok === false || !Array.isArray(data.items)) {
        throw api.makeError('BAD_RESPONSE', '待办同步响应异常', 200, data);
      }
      return data;
    });
  };
  api.todoDone = function (baseUrl, token, id, done) {
    return jsonRequest('POST', api.apiUrl(baseUrl, '/todos/done'), { id: id, done: !!done }, token, 10000);
  };

  MF.api = api;
})();

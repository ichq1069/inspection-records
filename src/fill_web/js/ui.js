/* 队员填报 · 通用 UI 组件（toast / 底部面板 / 加载态） */
(function () {
  'use strict';
  var MF = window.MF = window.MF || {};
  var util = MF.util;
  var el = util.el;
  var ui = {};

  ui.toast = function (msg, type, dur) {
    var wrap = document.getElementById('toastWrap');
    if (!wrap) return;
    var t = el('div', 'toast toast-' + (type || 'info'));
    t.textContent = String(msg == null ? '' : msg);
    wrap.appendChild(t);
    while (wrap.children.length > 2) wrap.removeChild(wrap.firstChild);
    /* 触发过渡动画（强制重排） */
    void t.offsetWidth;
    t.className = t.className + ' show';
    var ms = dur || (type === 'err' ? 3400 : 2300);
    setTimeout(function () {
      t.className = t.className.replace(/ show/g, '');
      setTimeout(function () {
        if (t.parentNode) t.parentNode.removeChild(t);
      }, 260);
    }, ms);
  };

  ui.loading = function (text) {
    var w = el('div', 'loading');
    w.appendChild(el('span', 'spinner'));
    w.appendChild(el('span', 'loading-text', text || '加载中…'));
    return w;
  };

  ui.emptyIcon = function () {
    var d = el('div', 'empty-icon');
    /* 静态常量 SVG，不含任何用户数据 */
    d.innerHTML = '<svg viewBox="0 0 24 24" width="30" height="30" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="3.5" width="14" height="17" rx="2.5"></rect><path d="M9 8.5h6M9 12h6M9 15.5h4"></path></svg>';
    return d;
  };

  ui.errorBox = function (message, retryText, onRetry) {
    var card = el('div', 'card empty-card');
    card.appendChild(el('div', 'empty-icon', '!'));
    card.appendChild(el('div', 'empty-title', '出错了'));
    card.appendChild(el('div', 'empty-desc', message || '未知错误'));
    if (onRetry) {
      var b = el('button', 'btn btn-primary btn-block', retryText || '重试');
      b.type = 'button';
      b.addEventListener('click', onRetry);
      card.appendChild(b);
    }
    return card;
  };

  /* 底部弹出面板（单位选择 / 切换队员 / 图片预览） */
  ui.openSheet = function (title) {
    var root = document.getElementById('sheetRoot');
    root.textContent = '';
    var overlay = el('div', 'sheet-overlay');
    var panel = el('div', 'sheet-panel');
    var head = el('div', 'sheet-head');
    head.appendChild(el('div', 'sheet-title', title || ''));
    var closeBtn = el('button', 'sheet-close', '×');
    closeBtn.type = 'button';
    closeBtn.setAttribute('aria-label', '关闭');
    head.appendChild(closeBtn);
    var body = el('div', 'sheet-body');
    panel.appendChild(head);
    panel.appendChild(body);
    overlay.appendChild(panel);
    root.appendChild(overlay);
    var closed = false;
    function onKey(e) {
      if (e.key === 'Escape' || e.keyCode === 27) close();
    }
    function close() {
      if (closed) return;
      closed = true;
      document.removeEventListener('keydown', onKey);
      root.textContent = '';
    }
    closeBtn.addEventListener('click', close);
    overlay.addEventListener('click', function (e) {
      if (e.target === overlay) close();
    });
    document.addEventListener('keydown', onKey);
    return { close: close, body: body, panel: panel };
  };

  MF.ui = ui;
})();

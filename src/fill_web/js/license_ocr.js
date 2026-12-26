/* 队员填报 · 营业执照 OCR：原生/离线文字识别 + 名称 / 统一社会信用代码 / 地址解析 */
(function () {
  'use strict';
  var MF = window.MF = window.MF || {};
  var pending = {};

  function toAsciiAlnum(s) {
    var out = '';
    var str = String(s == null ? '' : s);
    for (var i = 0; i < str.length; i++) {
      var code = str.charCodeAt(i);
      var ch = str.charAt(i);
      if (code >= 0xFF10 && code <= 0xFF19) ch = String.fromCharCode(code - 0xFF10 + 48);
      else if (code >= 0xFF21 && code <= 0xFF3A) ch = String.fromCharCode(code - 0xFF21 + 65);
      else if (code >= 0xFF41 && code <= 0xFF5A) ch = String.fromCharCode(code - 0xFF41 + 97);
      out += ch;
    }
    return out;
  }

  function cleanLine(s) {
    return String(s == null ? '' : s).replace(/\u3000/g, ' ').replace(/[ \t]+/g, ' ').trim();
  }

  function cleanName(raw) {
    var s = cleanLine(raw);
    s = s.replace(/^[：:、，,\s]+/, '').replace(/[：:；;，,\s]+$/, '');
    if (!s) return '';
    if (/^(?:类型|法定代表人|负责人|经营者|注册资本|出资额|成立日期|注册日期|住所|经营场所|营业场所|经营范围|登记机关|营业期限|统一社会信用代码|社会信用代码|注册号|名称|企业名称|单位名称)/.test(s)) return '';
    if (s.length > 60) s = s.slice(0, 60);
    return s;
  }

  function isLabelLine(s) {
    return /^(?:类型|法定代表人|负责人|经营者|注册资本|出资额|成立日期|注册日期|住所|经营场所|营业场所|经营范围|登记机关|营业期限|统一社会信用代码|社会信用代码|注册号|名称|企业名称|单位名称|名\s*称)(?:[\s：:]|$)/.test(s);
  }

  function parseLicenseText(rawText) {
    var text = String(rawText == null ? '' : rawText).replace(/\r/g, '\n');
    var lines = text.split('\n').map(cleanLine).filter(function (x) { return !!x; });
    var result = { name: '', code: '', address: '' };
    /* 1) 营业执照代码（统一社会信用代码 18 位 / 旧版注册号 15 位） */
    var upper = toAsciiAlnum(text).toUpperCase();
    var flat = upper.replace(/\s+/g, '');
    var m = /(?:统一社会信用代码|社会信用代码|信用代码|营业执照代码|执照代码)[:：]?([0-9A-Z]{18})/.exec(flat);
    if (m) result.code = m[1];
    if (!result.code) {
      for (var i = 0; i < lines.length; i++) {
        var toks = toAsciiAlnum(lines[i]).toUpperCase().split(/[^0-9A-Z]+/);
        for (var k = 0; k < toks.length; k++) {
          var tk = toks[k];
          if (/^[0-9A-HJ-NPQRTUWXY]{18}$/.test(tk) && (tk.match(/\d/g) || []).length >= 5) {
            result.code = tk;
            break;
          }
        }
        if (result.code) break;
      }
    }
    if (!result.code) {
      var cands = flat.match(/[0-9A-HJ-NPQRTUWXY]{18}/g) || [];
      for (var ci = 0; ci < cands.length; ci++) {
        if ((cands[ci].match(/\d/g) || []).length >= 5) { result.code = cands[ci]; break; }
      }
    }
    if (!result.code) {
      var m2 = /(?:注册号|营业执照注册号)[:：]?(\d{15})/.exec(flat);
      if (m2) result.code = m2[1];
    }
    /* 2) 单位名称 */
    for (var li = 0; li < lines.length; li++) {
      var line = lines[li];
      var mm = /^(?:企业名称|单位名称|名称|名\s*称)\s*[:：]?\s*(.*)$/.exec(line);
      if (mm) {
        var val = cleanName(mm[1]);
        if (!val && li + 1 < lines.length && !isLabelLine(lines[li + 1])) val = cleanName(lines[li + 1]);
        if (val && val.length >= 2 && !/^\d+$/.test(val)) { result.name = val; break; }
      }
    }
    if (!result.name) {
      var kwRe = /(?:有限责任公司|股份有限公司|有限公司|公司|农民专业合作社|专业合作社|合作社|个体工商户|经营部|工作室|服务中心|中心|饭店|宾馆|酒店|旅馆|商店|超市|药店|诊所|学校|幼儿园|加工厂|厂|店)$/;
      var best = '';
      for (var lj = 0; lj < lines.length; lj++) {
        if (isLabelLine(lines[lj])) continue;
        var cand = cleanName(lines[lj].replace(/^[^\u4e00-\u9fa5A-Za-z0-9（）()]+/, ''));
        if (cand.length >= 4 && cand.length <= 40 && kwRe.test(cand) && cand.indexOf('经营范围') < 0) {
          if (cand.length > best.length) best = cand;
        }
      }
      result.name = best;
    }
    /* 3) 地址（住所 / 经营场所，可选） */
    for (var ai = 0; ai < lines.length; ai++) {
      var am = /^(?:住所|经营场所|营业场所|地址)\s*[:：]?\s*(.*)$/.exec(lines[ai]);
      if (am) {
        var av = cleanLine(am[1]);
        if (!av && ai + 1 < lines.length && !isLabelLine(lines[ai + 1])) av = cleanLine(lines[ai + 1]);
        if (av && av.length >= 4 && !/^(?:经营范围|类型|法定代表人)/.test(av)) {
          result.address = av.length > 120 ? av.slice(0, 120) : av;
          break;
        }
      }
    }
    return result;
  }

  function isAvailable() {
    try {
      return !!(window.XFNative && (typeof window.XFNative.ocrImageBase64 === 'function' || typeof window.XFNative.ocrLicenseImage === 'function'));
    } catch (e) { return false; }
  }

  function hasNativeSource() {
    try { return !!(window.XFNative && typeof window.XFNative.ocrLicenseImage === 'function'); } catch (e) { return false; }
  }

  function readAsDataUrl(file) {
    return new Promise(function (resolve, reject) {
      try {
        var reader = new FileReader();
        reader.onload = function () { resolve(String(reader.result || '')); };
        reader.onerror = function () { reject(new Error('读取图片失败')); };
        reader.readAsDataURL(file);
      } catch (e) { reject(new Error('读取图片失败：' + (e && e.message ? e.message : '未知错误'))); }
    });
  }

  function errorWithCancel(message) {
    var msg = String(message || '识别失败，请重试');
    var err = new Error(msg);
    if (msg.indexOf('取消') >= 0) err.cancelled = true;
    return err;
  }

  function recognizeWith(invoke, timeoutMs) {
    var reqId = 'ocr_' + Date.now() + '_' + Math.floor(Math.random() * 100000);
    return new Promise(function (resolve, reject) {
      var finished = false;
      var timer = setTimeout(function () {
        if (finished) return;
        finished = true;
        delete pending[reqId];
        reject(new Error('识别超时，请重试'));
      }, timeoutMs);
      pending[reqId] = function (ev) {
        if (finished) return;
        finished = true;
        clearTimeout(timer);
        delete pending[reqId];
        if (ev && ev.ok) {
          var txt = String(ev.text || '');
          resolve({ text: txt, parsed: parseLicenseText(txt) });
        } else {
          reject(errorWithCancel((ev && ev.error) ? String(ev.error) : '识别失败，请重试'));
        }
      };
      try {
        invoke(reqId);
      } catch (e) {
        if (finished) return;
        finished = true;
        clearTimeout(timer);
        delete pending[reqId];
        reject(new Error('调用原生识别失败：' + (e && e.message ? e.message : '未知错误')));
      }
    });
  }

  async function recognizeImage(file) {
    if (!isAvailable()) throw new Error('本地营业执照识别仅支持安卓客户端（App），网页版请手动填写');
    if (!file) throw new Error('请选择营业执照图片');
    if (Number(file.size) > 12 * 1024 * 1024) throw new Error('图片过大（超过 12MB），请压缩或重新拍摄');
    var dataUrl = await readAsDataUrl(file);
    return recognizeWith(function (reqId) {
      window.XFNative.ocrImageBase64(dataUrl, reqId);
    }, 30000);
  }

  /* 原生相机 / 相册选择并识别（安卓 APK 使用，避免系统文件选择器不显示相机入口） */
  async function recognizeSource(source) {
    if (!hasNativeSource()) throw new Error('当前客户端不支持直接调用相机 / 相册，请改用文件选择');
    if (source !== 'camera' && source !== 'gallery') throw new Error('不支持的图片来源');
    return recognizeWith(function (reqId) {
      window.XFNative.ocrLicenseImage(source, reqId);
    }, 180000);
  }

  /* 图纸来源选择面板（挂在 body 上，z-index 高于底部弹出面板，不会关闭正在编辑的单位表单） */
  function chooseSourceOverlay() {
    return new Promise(function (resolve, reject) {
      var mask = document.createElement('div');
      mask.className = 'ocr-src-mask';
      var card = document.createElement('div');
      card.className = 'ocr-src-card';
      var title = document.createElement('div');
      title.className = 'ocr-src-title';
      title.textContent = '拍照识别营业执照';
      var tip = document.createElement('div');
      tip.className = 'ocr-src-tip';
      tip.textContent = '请选择拍摄营业执照照片，或从相册选择已有照片；自动识别单位名称、营业执照代码与地址';
      var bCam = document.createElement('button');
      bCam.type = 'button';
      bCam.className = 'btn btn-primary btn-block ocr-src-camera';
      bCam.textContent = '拍照';
      var bGal = document.createElement('button');
      bGal.type = 'button';
      bGal.className = 'btn btn-ghost btn-block ocr-src-gallery';
      bGal.textContent = '从相册选择';
      var bCancel = document.createElement('button');
      bCancel.type = 'button';
      bCancel.className = 'btn btn-ghost btn-block ocr-src-cancel';
      bCancel.textContent = '取消';
      var closed = false;
      function close() {
        if (closed) return;
        closed = true;
        try { document.body.removeChild(mask); } catch (e0) { /* 忽略 */ }
      }
      function pick(src) {
        close();
        resolve(src);
      }
      function cancel() {
        close();
        var err = new Error('已取消选择图片');
        err.cancelled = true;
        reject(err);
      }
      bCam.addEventListener('click', function () { pick('camera'); });
      bGal.addEventListener('click', function () { pick('gallery'); });
      bCancel.addEventListener('click', cancel);
      mask.addEventListener('click', function (ev) { if (ev && ev.target === mask) cancel(); });
      card.appendChild(title);
      card.appendChild(tip);
      card.appendChild(bCam);
      card.appendChild(bGal);
      card.appendChild(bCancel);
      mask.appendChild(card);
      document.body.appendChild(mask);
    });
  }

  function pickFileWeb() {
    return new Promise(function (resolve, reject) {
      var inp = document.createElement('input');
      inp.type = 'file';
      inp.accept = 'image/*';
      inp.className = 'file-hidden';
      document.body.appendChild(inp);
      var done = false;
      function cleanup() {
        try { document.body.removeChild(inp); } catch (e0) { /* 忽略 */ }
      }
      inp.addEventListener('change', function () {
        if (done) return;
        done = true;
        var f = inp.files && inp.files[0];
        cleanup();
        if (f) {
          resolve(f);
        } else {
          var err = new Error('已取消选择图片');
          err.cancelled = true;
          reject(err);
        }
      });
      try {
        inp.click();
      } catch (e) {
        cleanup();
        reject(new Error('无法打开图片选择：' + (e && e.message ? e.message : '未知错误')));
      }
    });
  }

  async function pickAndRecognize() {
    if (hasNativeSource()) {
      var src = await chooseSourceOverlay();
      return await recognizeSource(src);
    }
    var file = await pickFileWeb();
    return await recognizeImage(file);
  }

  window.XFOcrEvent = function (ev) {
    try {
      var id = ev && ev.id ? String(ev.id) : '';
      if (id && pending[id]) pending[id](ev);
    } catch (e) { /* 忽略 */ }
  };

  MF.licenseOcr = {
    parse: parseLicenseText,
    recognizeImage: recognizeImage,
    recognizeSource: recognizeSource,
    pickAndRecognize: pickAndRecognize,
    hasNativeSource: hasNativeSource,
    isAvailable: isAvailable
  };
})();

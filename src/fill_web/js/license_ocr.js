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
    try { return !!(window.XFNative && typeof window.XFNative.ocrImageBase64 === 'function'); } catch (e) { return false; }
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

  async function recognizeImage(file) {
    if (!isAvailable()) throw new Error('本地营业执照识别仅支持安卓客户端（App），网页版请手动填写');
    if (!file) throw new Error('请选择营业执照图片');
    if (Number(file.size) > 12 * 1024 * 1024) throw new Error('图片过大（超过 12MB），请压缩或重新拍摄');
    var dataUrl = await readAsDataUrl(file);
    var reqId = 'ocr_' + Date.now() + '_' + Math.floor(Math.random() * 100000);
    return new Promise(function (resolve, reject) {
      var finished = false;
      var timer = setTimeout(function () {
        if (finished) return;
        finished = true;
        delete pending[reqId];
        reject(new Error('识别超时，请重试'));
      }, 30000);
      pending[reqId] = function (ev) {
        if (finished) return;
        finished = true;
        clearTimeout(timer);
        delete pending[reqId];
        if (ev && ev.ok) {
          var txt = String(ev.text || '');
          resolve({ text: txt, parsed: parseLicenseText(txt) });
        } else {
          reject(new Error((ev && ev.error) ? String(ev.error) : '识别失败，请重试'));
        }
      };
      try {
        window.XFNative.ocrImageBase64(dataUrl, reqId);
      } catch (e) {
        if (finished) return;
        finished = true;
        clearTimeout(timer);
        delete pending[reqId];
        reject(new Error('调用原生识别失败：' + (e && e.message ? e.message : '未知错误')));
      }
    });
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
    isAvailable: isAvailable
  };
})();

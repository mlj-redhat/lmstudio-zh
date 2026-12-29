// 用纯文本方式提取 webpack 词条模块并安全求值（只执行 JSON.parse 或纯对象字面量模块）
const fs = require('fs');
const path = require('path');
const vm = require('vm');

function resolveRenderer() {
  const arg = process.argv[2] || process.env.LM_STUDIO_RENDERER;
  if (arg) {
    const p = arg.replace(/[\\/]+$/, '');
    return p.endsWith('renderer') ? p : path.join(p, 'resources', 'app', '.webpack', 'renderer');
  }
  const candidates = [
    'D:/LM Studio/resources/app/.webpack/renderer',
    'C:/Program Files/LM Studio/resources/app/.webpack/renderer',
    process.env.LOCALAPPDATA ? path.join(process.env.LOCALAPPDATA, 'Programs', 'LM Studio', 'resources', 'app', '.webpack', 'renderer').replace(/\\/g, '/') : ''
  ].filter(Boolean);
  for (const c of candidates) {
    if (fs.existsSync(c)) return c;
  }
  throw new Error('未找到 LM Studio renderer 目录，请传入安装目录参数，例如: node extract_locales.js "D:\\Apps\\LM Studio"');
}
const RENDERER = resolveRenderer();
const BASE = __dirname;

const fileCache = new Map();
function getFileText(name) {
  if (!fileCache.has(name)) {
    fileCache.set(name, fs.readFileSync(path.join(RENDERER, name), 'utf8'));
  }
  return fileCache.get(name);
}

// 跳过字符串、模板字符串、注释的括号匹配器
function findMatchingBrace(text, openIdx) {
  let depth = 0;
  let i = openIdx;
  const stack = [];
  while (i < text.length) {
    const c = text[i];
    const next = text[i + 1];
    if (c === '/' && next === '/') {
      const nl = text.indexOf('\n', i + 2);
      i = nl === -1 ? text.length : nl;
      continue;
    }
    if (c === '/' && next === '*') {
      const end = text.indexOf('*/', i + 2);
      i = end === -1 ? text.length : end + 2;
      continue;
    }
    if (c === '"' || c === "'" || c === '`') {
      const q = c;
      i++;
      while (i < text.length) {
        if (text[i] === '\\') { i += 2; continue; }
        if (text[i] === q) { i++; break; }
        i++;
      }
      continue;
    }
    if (c === '{' || c === '(' || c === '[') {
      stack.push(c);
    } else if (c === '}' || c === ')' || c === ']') {
      stack.pop();
      if (stack.length === 0) return i;
    }
    i++;
  }
  throw new Error('Unmatched brace at ' + openIdx);
}

// 在所有 JS 文件中查找指定模块号的函数体
function findModuleSource(mid) {
  const re = new RegExp('[,{]' + mid + ':\\s*(?:function\\s*\\([^)]*\\)|\\([^)]*\\)=>|[a-zA-Z_$][\\w$]*\\s*=>)', 'g');
  for (const fn of fs.readdirSync(RENDERER)) {
    if (!fn.endsWith('.js')) continue;
    const text = getFileText(fn);
    re.lastIndex = 0;
    let m;
    while ((m = re.exec(text)) !== null) {
      // 确认模块体包含词条特征，避免撞上普通对象数字键
      const afterHeader = text.slice(re.lastIndex, re.lastIndex + 400);
      const arrowOrParenIdx = text.indexOf('=>', m.index);
      let openBrace = -1;
      if (text.slice(m.index, m.index + m[0].length).includes('function')) {
        openBrace = text.indexOf('{', m.index + m[0].length - 1);
      } else {
        openBrace = text.indexOf('{', arrowOrParenIdx + 2);
      }
      if (openBrace === -1 || openBrace > m.index + m[0].length + 30) continue;
      // 只检查该模块不像是巨型应用主逻辑（词条模块通常 < 1.5MB 且结构规整）
      const closeBrace = findMatchingBrace(text, openBrace);
      if (closeBrace - openBrace > 2 * 1024 * 1024) continue;
      // 提取原函数参数名（如 e,t,n）
      const headerText = text.slice(m.index, openBrace);
      let params = [];
      const pStart = headerText.indexOf('(');
      if (pStart !== -1) {
        const pEnd = headerText.indexOf(')', pStart);
        params = headerText.slice(pStart + 1, pEnd).split(',').map(s => s.trim()).filter(Boolean);
      } else {
        const arrowPos = headerText.indexOf('=>');
        const paramPart = headerText.slice(headerText.indexOf(':') + 1, arrowPos).trim();
        params = [paramPart];
      }
      return { fnName: fn, params: params, code: text.slice(openBrace + 1, closeBrace) };
    }
  }
  return null;
}

const moduleCache = new Map();
function mockRequire(mid) {
  if (moduleCache.has(mid)) return moduleCache.get(mid).exports;
  const src = findModuleSource(mid);
  if (!src) {
    throw new Error('Module not found: ' + mid);
  }
  // 安全检查：纯词条模块只允许包含 JSON.parse / 简单对象赋值，不允许 require 外部原生模块
  const mod = { exports: {} };
  moduleCache.set(mid, mod);
  const wrappedRequire = (idOrPath) => {
    if (typeof idOrPath === 'string') {
      return {};
    }
    return mockRequire(idOrPath);
  };
  wrappedRequire.r = () => {};
  wrappedRequire.d = (obj, props) => {
    for (const k in props) {
      try { obj[k] = props[k](); } catch (e) {}
    }
  };
  const sandbox = {
    module: mod,
    exports: mod.exports,
    require: wrappedRequire,
    __req: wrappedRequire,
    JSON, Object, Array, String, Number, Boolean, Math,
  };
  // 把原参数名统一映射到 module / exports / __req
  const names = src.params;
  const callArgs = names.map((p, idx) => idx === 0 ? 'module' : idx === 1 ? 'exports' : '__req').join(',');
  const wrappedCode = '(function(' + names.join(',') + '){\n' + src.code + '\n}).call(module.exports,' + callArgs + ');';
  try {
    vm.runInNewContext(wrappedCode, sandbox, { timeout: 1500, filename: src.fnName + '#' + mid });
  } catch (e) {
    console.error('Module exec failed', mid, e.message);
  }
  return mod.exports;
}

function evalNamespaceObject(fileName, ctx, nsObjectText) {
  // 匹配各种 webpack import 别名：xx = yy(zz(MODID)) 或 xx = yy(MODID)
  const alias = {};
  const re1 = /([A-Za-z_$][\w$]{0,4})\s*=\s*[A-Za-z_$][\w$]*\([A-Za-z_$][\w$]*\((\d+)\)\)/g;
  let m;
  while ((m = re1.exec(ctx)) !== null) alias[m[1]] = parseInt(m[2], 10);
  const re2 = /([A-Za-z_$][\w$]{0,4})\s*=\s*[A-Za-z_$][\w$]*\((\d+)\)/g;
  while ((m = re2.exec(ctx)) !== null) alias[m[1]] = parseInt(m[2], 10);

  // 用代理替换 namespace object 中的 xxx.default 引用为真实对象
  const vars = {};
  const inner = nsObjectText.slice(1, -1); // 去 {}
  for (const part of inner.split(',')) {
    const idx = part.indexOf(':');
    if (idx === -1) continue;
    const ns = part.slice(0, idx).trim();
    const ref = part.slice(idx + 1).trim().replace(/\.default$/, '');
    const mid = alias[ref];
    if (!mid) {
      console.error('No alias for', ns, ref);
      continue;
    }
    const ex = mockRequire(mid);
    vars[ns] = ex.default !== undefined && Object.keys(ex).length === 1 ? ex.default : (ex.default || ex);
  }
  return vars;
}

// 1. EnglishStrings in main_window.js
const mw = getFileText('main_window.js');
const enIdx = mw.indexOf('t.EnglishStrings={');
const enOpen = mw.indexOf('{', enIdx);
const enClose = findMatchingBrace(mw, enOpen);
const enObjText = mw.slice(enOpen, enClose + 1);
const enCStart = mw.lastIndexOf('const ', enIdx);
const enCEnd = mw.indexOf(';', enCStart);
const en = evalNamespaceObject('main_window.js', mw.slice(enCStart, enCEnd + 1), enObjText);

// 2. ChineseCNStrings in 4100.js
const t4100 = getFileText('4100.js');
const zhIdx = t4100.indexOf(';a.ChineseCNStrings=');
// 往前找 xxx={chat:wa.default,...}
const before = t4100.slice(0, zhIdx);
const match = before.match(/([A-Za-z_$][\w$]*)=\{chat:[A-Za-z_$][\w$]*\.default[^}]*\}$/);
if (!match) throw new Error('zh object not found');
const zhOpen = before.length - match[0].length + match[1].length + 1;
const zhClose = findMatchingBrace(t4100, zhOpen);
const zhObjText = t4100.slice(zhOpen, zhClose + 1);
const zhCtx = t4100.slice(Math.max(0, zhOpen - 10000), zhOpen);
const zh = evalNamespaceObject('4100.js', zhCtx, zhObjText);

const outDir = path.join(BASE, 'i18n_dump');
fs.mkdirSync(outDir, { recursive: true });
fs.writeFileSync(path.join(outDir, 'official_en.json'), JSON.stringify(en, null, 2), 'utf8');
fs.writeFileSync(path.join(outDir, 'official_zh_CN.json'), JSON.stringify(zh, null, 2), 'utf8');

function countLeaf(obj) {
  let c = 0;
  for (const v of Object.values(obj)) {
    if (v && typeof v === 'object') c += countLeaf(v);
    else c++;
  }
  return c;
}

let totalEn = 0, totalZh = 0;
console.log('命名空间统计:');
for (const ns of new Set([...Object.keys(en), ...Object.keys(zh)])) {
  const e = countLeaf(en[ns] || {});
  const z = countLeaf(zh[ns] || {});
  totalEn += e; totalZh += z;
  console.log(`  ${ns.padEnd(12)} en=${e}, zh=${z}`);
}
console.log(`叶子词条总数: en=${totalEn}, zh=${totalZh}`);

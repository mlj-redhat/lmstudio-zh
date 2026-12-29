"""
全量扫描 renderer/*.js 中明确处于 ui / name_prop 位置的英文字符串，
用于找出首批 9 文件候选遗漏的真实界面文案。
"""
import os, re, json, glob, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from js_lexer import scan_js_strings
from rules import classify_token

BASE = os.path.dirname(os.path.abspath(__file__))
RENDERER = r"D:\LM Studio\resources\app\.webpack\renderer"

# 纯语言包 chunk（如 4100.js、6239.js 等含 classicLocalizationResources 的文件）不在硬编码替换里处理
files = sorted(glob.glob(os.path.join(RENDERER, "*.js")))
locale_files = set()
for f in files:
    with open(f, "r", encoding="utf-8", errors="ignore") as fh:
        head = fh.read(400000)
    if "classicLocalizationResources" in head:
        locale_files.add(os.path.basename(f))

print("语言包 chunk（跳过硬编码扫描）:", sorted(locale_files))

BAD_VALUE_RE = re.compile(
    r'^(?:https?://|www\.|/|[A-Za-z]:\\|#|\.)|'
    r'^[a-z][a-z0-9_-]*(?:(?:\s+[a-z][a-z0-9_:\[\]\/.\-%-]*)+)?$|'  # 纯小写单词或 CSS 类列表
    r'^[A-Za-z0-9_.-]+:[A-Za-z0-9_.\/-]+$|'  # ns:key i18n
    r'^--[a-zA-Z0-9_-]+$|'
    r'^[a-z]+[A-Z][A-Za-z0-9]*$|'  # camelCase 标识符
    r'^\{.*\}$'
)

records = {}  # value -> {count, files:set, cats:set}
for f in files:
    bname = os.path.basename(f)
    if bname in locale_files:
        continue
    code = open(f, "r", encoding="utf-8").read()
    if bname == "main_window.js":
        doc_end = 546187
    else:
        doc_end = -1
    for tok in scan_js_strings(code):
        if tok["kind"] not in ("string", "template_quasi"):
            continue
        if doc_end > 0 and tok["start"] < doc_end:
            continue
        val = tok["value"]
        if not val or len(val) > 180 or len(val.strip()) < 1:
            continue
        if not re.search(r'[A-Za-z]', val):
            continue
        # 必须含空格，或是首字母大写/常见的短 UI 词（排除纯小写标识符）
        s = val.strip()
        if BAD_VALUE_RE.match(s):
            continue
        # 含模板占位符 ${...} 的 template_quasi 不会有（quasi 不含 ${}），但 string 可能含转义
        if "\\" in val and len(val) > 30 and " " not in val:
            continue
        cat = classify_token(code, tok)
        if cat not in ("ui", "name_prop"):
            continue
        r = records.setdefault(val, {"count": 0, "files": set(), "cats": set()})
        r["count"] += 1
        r["files"].add(bname)
        r["cats"].add(cat)

out = {k: {"count": v["count"], "files": sorted(v["files"]), "cats": sorted(v["cats"])}
       for k, v in sorted(records.items(), key=lambda kv: (-kv[1]["count"], kv[0]))}
json.dump(out, open(os.path.join(BASE, "all_ui_strings.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

# 与已有翻译对比
todo = json.load(open(os.path.join(BASE, "todo_values.json"), encoding="utf-8"))
seed = json.load(open(os.path.join(BASE, "seed_map.json"), encoding="utf-8"))
import glob as g2
tr = {}
for p in sorted(g2.glob(os.path.join(BASE, "batches", "tr_*.json"))):
    tr.update(json.load(open(p, encoding="utf-8")))
merged = {todo[int(k)]: v for k, v in {**seed, **tr}.items() if int(k) < len(todo) and v != todo[int(k)]}

remaining = [k for k in out if k not in merged]
print(f"全部文件 UI 位置英文总数: {len(out)}，其中已有词典译文: {len(out)-len(remaining)}，尚未翻译: {len(remaining)}")
with open(os.path.join(BASE, "remaining_ui.txt"), "w", encoding="utf-8") as f:
    for i, k in enumerate(remaining):
        f.write(f"{i}\t{k.count if False else out[k]['count']}\t{json.dumps(k, ensure_ascii=False)}\n")

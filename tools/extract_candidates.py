"""
提取 LM Studio 前端硬编码英文 UI 文案候选，并进行上下文安全审计。
输出 candidates.json: 包含每个候选词条的出现次数、UI 位置次数、非安全位置原因，以及官方语言包参考译文。
"""
import os, re, json, sys, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from js_lexer import scan_js_strings
from rules import classify_token

BASE = os.path.dirname(os.path.abspath(__file__))
RENDERER = r"D:\LM Studio\resources\app\.webpack\renderer"

# 补丁会处理的界面文件（Monaco 等纯库不碰）
TARGET_FILES = [
    "main_window.js",
    "5853.js",
    "3951.js",
    "3318.js",
    "9420.js",
    "5151.js",
    "downloads_window.js",
    "gpu_window.js",
    "startup_conflict.js",
]

# UI 属性名（其后直接跟字符串时属于显示文案）
UI_PROP_NAMES = (
    "children", "label", "title", "placeholder", "description", "subtitle", "tooltip",
    "heading", "buttonText", "emptyText", "emptyLabel", "caption", "labelText",
    "confirmText", "cancelText", "defaultValue", "routeName", "subtext", "header",
    "tooltipText", "titleText", "errorMessage", "successMessage", "loadingText", "message",
)
UI_PROP_RE = re.compile(
    r'(?:\b(?:' + "|".join(UI_PROP_NAMES) + r')|["\']aria-label["\'])\s*:\s*$'
)
# 名称属性在值为短语（含空格）时也是 UI 标签（如 AppHeaderButton name:"My Models"）
NAME_PROP_RE = re.compile(r'\bname\s*:\s*$')

DANGER_PROP_RE = re.compile(
    r'(?:\b(?:className|id|key|type|path|to|href|src|method|role|rel|target|variant|size|format|field|prop|strategy|color|style|code|env|domain|model|provider|lang|locale|currency|unit|icon|command|action)\s*:|["\']data-[^"\']*["\']\s*)\s*:\s*$'
)

# 函数调用参数黑名单：i18n key、国际化库调用、Map/Set 键查询、比较方法等
CALL_KEY_RE = re.compile(r'(?:\b(?:t|i18nKey|useTranslation|require|import|setTimeout|setInterval|atob|btoa)|\.(?:get|has|set|delete|includes|indexOf|lastIndexOf|startsWith|endsWith|split|match|replace|querySelector|getElementById|addEventListener|postMessage))\s*\([^()]*$')
COMPARE_TAIL_RE = re.compile(r'(?:===|!==|==|!=)\s*$')
CASE_RE = re.compile(r'\bcase\s*$')


def find_module_ranges_with_docs(text):
    """找出包含英文文档文章列表的模块区间（articles:[{route:... 等），排除文档标题干扰"""
    ranges = []
    # 通过 webpack 模块边界定位所有包含 "type:\"article\"" 或 "metadata:{title:" 且 route:"..." 聚集的模块
    # 简化策略：找所有 articles:[{route: 或 {type:"article",route: 出现位置，向上找到所属模块头 `数字:(e,t,n)=>{`
    positions = [m.start() for m in re.finditer(r'(?:articles:\[\{route:|type:"article",route:)', text)]
    for pos in positions:
        # 向上最多 50KB 找模块头 `,\d+:` 后跟 function/箭头函数
        win_start = max(0, pos - 200000)
        headers = list(re.finditer(r'[,\{](\d+):\s*(?:\([^)]*\)\s*=>|function\s*\([^)]*\))\s*\{', text[win_start:pos]))
        if headers:
            h = headers[-1]
            mod_start = win_start + h.start()
            # 用简单括号计数找模块结束（不考虑字符串也可接受，因为我们只用范围粗判 docs）
            ranges.append((mod_start, pos))
    # 合并/扩展区间到下一个模块头
    expanded = []
    if positions:
        # 直接从第一个 docs 位置往前找 `8339:` 这种，往后找下一个 `,\d+:(` 且不含 article 的
        first_pos = positions[0]
        last_pos = positions[-1]
        # 往前找包含 articles:[{route: 的模块头
        before = text[max(0, first_pos - 100000):first_pos]
        hm = None
        for m in re.finditer(r'[,\{](\d+):\s*\(', before):
            hm = m
        start_bound = max(0, first_pos - 100000) + hm.start() if hm else max(0, first_pos - 10000)
        # 往后找下一个 webpack 模块头 `},<digits>:(` 且不在 docs 里
        after = text[last_pos:last_pos + 500000]
        ends = [m.start() for m in re.finditer(r'\},\d+:\s*\(', after)]
        end_bound = last_pos + ends[0] + 1 if ends else min(len(text), last_pos + 100000)
        expanded.append((start_bound, end_bound))
    return expanded, len(positions)


NEAREST_PROP_RE = re.compile(r'\b([A-Za-z_$][\w$]*)\s*:\s*')
DANGER_PROPS = {
    "className", "style", "id", "key", "type", "path", "to", "href", "src", "method", "role",
    "rel", "target", "variant", "size", "format", "field", "prop", "strategy", "color", "code",
    "env", "domain", "model", "provider", "lang", "locale", "currency", "unit", "icon", "command",
    "action", "name", "align", "side", "placement", "position", "direction", "layout", "mode",
}


def is_ui_context(prev):
    ps = prev.rstrip()
    # 找最近的属性赋值 prop: （如 label: cond ? "a" : "b" 对 "b" 来说最近属性是 label:）
    props = list(NEAREST_PROP_RE.finditer(ps[-160:]))
    nearest = props[-1].group(1) if props else None
    if nearest is not None:
        # 若最近属性是 UI 属性，且其后没有开始新的函数调用/对象字面量（含 { 则说明进入了嵌套对象，归属不明则谨慎）
        tail_after_prop = ps[-160:][props[-1].end():]
        if nearest in UI_PROP_NAMES:
            # 排除嵌套进入了新的 JSX props 或对象的情况：tail 里出现 "title:" 之类已由 nearest 处理；
            # 若 tail 含 `({` 或 `return {` 或 `children:{` 则可能是子对象，谨慎要求 tail 较短
            if len(tail_after_prop) <= 120:
                return True
            return False
        if nearest in DANGER_PROPS or nearest in DANGER_PROPS:
            # name: 允许带空格的标签字符串（在调用处判断）
            if nearest == "name":
                return "name_prop"
            return False
        # 其他未知属性名：只允许 prev 直接以 UI 属性冒号结尾
    if DANGER_PROP_RE.search(ps):
        return False
    if UI_PROP_RE.search(ps):
        return True
    if re.search(r'\bchildren\s*:\s*\[[^\]]*$', ps):
        return True
    return False


def classify_position(code, tok):
    """判断单个字符串出现位置的性质：ui / general / danger"""
    prev = tok["prev"].rstrip()
    end = tok["end"]
    nxt = code[end:end + 30].lstrip()

    if DANGER_PROP_RE.search(prev):
        return "danger_prop"
    if prev.startswith("...") or re.search(r'\.\.\.\s*$', prev):
        # 展开操作符中的字符串罕见
        return "spread"
    # 对象键名: { "foo": ... 或 , "foo": ... （排除三元分支 ? "foo" : ）
    if nxt.startswith(":") and (prev.endswith("{") or prev.endswith(",") or prev == "" or prev.endswith("return {")):
        return "object_key"
    # 比较运算
    if COMPARE_TAIL_RE.search(prev) or nxt.startswith("==") or nxt.startswith("!="):
        return "comparison"
    # case 标签
    if CASE_RE.search(prev):
        return "case_label"
    # 计算属性访问 obj["key"] 或 obj?.["key"]
    if prev.endswith("["):
        # 排除数组字面量 children:[...] 已在 UI 判断中
        before_bracket = prev[:-1].rstrip()
        if before_bracket and (before_bracket[-1].isalnum() or before_bracket[-1] in "_$.)?"):
            return "computed_prop"
    # t() / i18next 函数参数（字符串是 key）
    if CALL_KEY_RE.search(prev):
        # 特殊放行：toast({ title: "..." }) 已由 UI_PROP 命中
        return "function_call"
    uictx = is_ui_context(tok["prev"])
    if uictx is True:
        return "ui"
    if uictx == "name_prop":
        return "name_prop"
    # 对象属性值但不是已知 UI 属性：可能是数据字段，归为 general（由 exact 规则把关）
    if nxt.startswith(":") and prev.endswith("{"):
        return "object_key"
    return "general"


HTML_TAGS = {
    "a", "b", "i", "p", "div", "span", "p", "ul", "ol", "li", "dl", "dt", "dd", "hr", "br",
    "h1", "h2", "h3", "h4", "h5", "h6", "pre", "code", "img", "svg", "path", "g", "rect",
    "table", "thead", "tbody", "tfoot", "tr", "td", "th", "tr", "input", "button", "form",
    "label", "select", "option", "textarea", "strong", "em", "small", "sub", "sup", "mark",
    "section", "header", "footer", "main", "nav", "aside", "article", "canvas", "iframe",
}
BAD_SHORT = {"px", "ms", "ns", "s", "rem", "em", "vh", "vw", "sm", "md", "lg", "xl", "xs", "2xl", "2xs", "3xl", "en", "on", "off", "no", "or", "to", "in", "of", "at", "by", "as", "is", "it", "id"}
BAD_PHRASES = {
    "use strict", "use client", "[object object]", "open sans", "lucide", "pingfang sc",
    "microsoft yahei", "sans-serif", "monospace", "serif", "ellipsis", "nowrap", "normal",
    "medium", "solid", "none", "default", "auto", "inherit", "initial", "unset", "static",
    "relative", "absolute", "fixed", "sticky", "block", "inline", "hidden", "visible",
    "pointer", "grab", "pointer-events", "border-bottom", "border-top", "border-left",
}


def looks_like_ui_english(v):
    """判断字符串是否是自然语言界面文案（排除代码标识符/路径/样式/URL/枚举）"""
    v_strip = v.strip()
    if len(v_strip) < 2 or len(v_strip) > 300:
        return False
    low = v_strip.lower()
    if low in HTML_TAGS or low in BAD_SHORT or low in BAD_PHRASES:
        return False
    if not re.search(r"[A-Za-z]", v):
        return False
    if re.search(r'[\u4e00-\u9fff]', v):
        return False
    # URL / 路径 / 协议 / CSS 字体模板残留
    if re.search(r'https?://|ftp://|file://|wss?://|url\(|sans-serif|@font-face|var\(--', v):
        return False
    if v_strip.startswith(("/", "./", "../", "#", ".", "@", "data:", ")", ",", "=")):
        return False
    if "_" in v_strip and " " not in v_strip:
        return False
    if re.fullmatch(r'[A-Z0-9_]{2,}', v_strip):
        # 允许少量产品缩写组合? 全大写缩写一般不翻译（如 GGUF, JSON）
        return False
    # 长度 <= 2 的仅白名单放行
    if len(v_strip) <= 2 and v_strip not in ("OK", "AI", "3D", "5G"):
        return False

    # 小写连字符样式/设计令牌：`text-foreground-muted`, `top-center`, `action-muted`
    if re.fullmatch(r'[a-z0-9.\[\]/]+(?:-[a-z0-9.\[\]/]+)+', v_strip):
        return False
    # 纯小写标识符 camelCase
    if re.fullmatch(r'[a-z][a-zA-Z0-9]{2,}', v_strip):
        return False
    # 多词串中若全部是 Tailwind/CSS 类名 token（含 - 或 [ 的小写串），拒绝
    words = v_strip.split()
    if len(words) >= 2:
        css_like = sum(1 for w in words if re.fullmatch(r'[a-z0-9]+(?:[-\[:][a-z0-9\]\[./:-]+)+', w))
        if css_like / len(words) >= 0.6:
            return False
    # 含 `:` 的伪类样式（如 hover:bg-...）或变体前缀
    if re.search(r'\b(?:hover|focus|active|dark|md|lg|sm|disabled|group):', v):
        return False
    # i18n 插值模板
    if "{{" in v and "}}" in v:
        return False
    # i18next 命名空间键名（如 models:modelsDirectory.reveal.mac）绝不能当字面量翻译
    if re.fullmatch(r'[a-zA-Z_][a-zA-Z0-9_]*:[a-zA-Z0-9_.\/-]+', v_strip):
        return False
    # LaTeX / 转义命令（如 \fbox）
    if v_strip.startswith("\\") or "\\" in v_strip and len(words) <= 2:
        return False
    # 组件名 PascalCase 连写单词（如 ToastButton、ModelLoaderCard）
    if " " not in v_strip and re.fullmatch(r'[A-Z][a-z]+(?:[A-Z][a-z]+)+[A-Za-z]*', v_strip):
        return False
    # 纯快捷键修饰键前缀或纯按键名
    if re.fullmatch(r'(?:Ctrl|Shift|Alt|Cmd|Command|Option|Meta|Tab|Enter|Escape|Esc|Space|Backspace|Delete)\s*[+ +]*', v_strip):
        return False
    # 产品专有品牌名保持英文
    if v_strip in ("LM Studio", "LM Link", "LMmy", "Hugging Face", "GitHub", "OpenAI", "Ollama", "Claude", "ChatGPT"):
        return False
    # 内嵌 snake_case 标识符（如 Zod 报错文案里的 invalid_type_error）多为库内部字符串
    if re.search(r'\b[a-z]+(?:_[a-z]+){2,}\b', v):
        return False
    if ":outline" in v or re.search(r'\b[a-z]+-shape\b', v):
        return False
    # MIME 类型（image/png, text/html）、file: 单协议头、HTML 实体（&amp;）
    if re.fullmatch(r'[a-z0-9.+-]+/[a-z0-9.+-]+', v_strip):
        return False
    if v_strip.startswith("&") and v_strip.endswith(";") and len(v_strip) <= 10:
        return False
    if v_strip.endswith(":") and " " not in v_strip:
        return False
    # 无空格含点号的标识符/权限作用域（Files.ReadWrite, image.edit）
    if "." in v_strip and " " not in v_strip:
        return False
    # 内嵌大写缩写的技术专名（AdvSIMD, OpenVINO, WebGPU）
    if " " not in v_strip and re.search(r'[a-z][A-Z]{2,}|[A-Z]{3,}[a-z]', v_strip):
        return False
    # 文件扩展名
    if re.search(r'\.(?:js|ts|py|json|gguf|exe|dll|so|dylib|bin|md|txt|yaml|yml|sh|bat|ps1)(?:\b|$)', v) and len(words) == 1:
        return False
    return True


def main():
    out = {}
    # 官方英文 -> 官方中文 参考映射
    i18n_dir = os.path.join(BASE, "i18n_dump")
    official_en = json.load(open(os.path.join(i18n_dir, "official_en.json"), encoding="utf-8"))
    official_zh = json.load(open(os.path.join(i18n_dir, "official_zh_CN.json"), encoding="utf-8"))
    en_to_zh = {}
    for ns, d in official_en.items():
        zd = official_zh.get(ns, {})
        for k, ev in d.items():
            if k in zd and isinstance(ev, str) and isinstance(zd[k], str) and zd[k] != ev:
                en_to_zh[ev] = zd[k]

    pos_counts = {}
    token_locations = {}  # s -> list of (file, category)

    for fn in TARGET_FILES:
        p = os.path.join(RENDERER, fn)
        if not os.path.exists(p):
            print("skip missing", fn)
            continue
        text = open(p, encoding="utf-8").read()
        docs_ranges, doc_marks = find_module_ranges_with_docs(text)
        toks = scan_js_strings(text)
        file_ui = 0
        for tok in toks:
            if tok["kind"] not in ("string", "template_quasi"):
                continue
            start = tok["start"]
            in_docs = any(a <= start <= b for a, b in docs_ranges) if docs_ranges else False
            if in_docs:
                continue
            v = tok["value"]
            if not looks_like_ui_english(v):
                continue
            cat = classify_token(text, tok)
            out.setdefault(v, {"ui": 0, "name_prop": 0, "general": 0, "danger": 0, "reasons": {}, "files": {}})
            entry = out[v]
            if cat in ("ui", "name_prop"):
                entry[cat] += 1
                file_ui += 1
            elif cat == "general":
                entry["general"] += 1
            else:
                entry["danger"] += 1
                entry["reasons"][cat] = entry["reasons"].get(cat, 0) + 1
            entry["files"][fn] = entry["files"].get(fn, 0) + 1
        print(f"{fn}: docs_ranges={docs_ranges}, 提取有效候选累计={file_ui}")

    # 汇总排序
    candidates = []
    for s, info in out.items():
        total = info["ui"] + info["name_prop"] + info["general"] + info["danger"]
        # 必须有真实 UI 属性上下文出现；或至少有明确的 UI 短语特征
        if info["ui"] == 0 and info["name_prop"] == 0:
            continue
        # 纯小写单词/短枚举不允许靠 name_prop 或弱 general 混入（如 none/auto/default/open）
        vs = s.strip()
        if info["ui"] == 0 and not (" " in vs and vs[0].isupper()):
            continue
        # 如果某词主要出现在非 UI general/danger 上下文（>10 倍于 ui 次数），很可能是配置枚举或命令参数
        non_ui = info["general"] + info["danger"]
        if info["ui"] > 0 and non_ui > info["ui"] * 5 and " " not in vs:
            continue
        info["official_zh"] = en_to_zh.get(s, None)
        info["total"] = total
        candidates.append((s, info))

    candidates.sort(key=lambda x: -x[1]["total"])
    result = {s: info for s, info in candidates}
    json.dump(result, open(os.path.join(BASE, "candidates.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    n_ui = len(result)
    n_official = sum(1 for info in result.values() if info["official_zh"])
    n_clean_exact = sum(1 for info in result.values() if info["danger"] == 0 and info["name_prop"] == 0 and info["general"] == 0)
    print(f"\n候选总词条: {n_ui}")
    print(f"  可直接复用官方中文译文的: {n_official}")
    print(f"  纯 UI 位置（无任何危险上下文）: {n_clean_exact}")
    print("\n前 80 个高频候选样例:")
    for s, info in candidates[:80]:
        print(f"  {info['total']:4d} (ui={info['ui']},gen={info['general']},dan={info['danger']}) {s[:70]!r} -> official: {info['official_zh']!r}")


if __name__ == "__main__":
    main()

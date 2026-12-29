"""
上下文安全判定规则（离线审计与运行时补丁共用，确保二者行为完全一致）。
"""
import re

# UI 属性名（其后字符串属于界面显示文案）
UI_PROP_NAMES = (
    "children", "label", "title", "placeholder", "description", "subtitle", "tooltip",
    "heading", "buttonText", "emptyText", "emptyLabel", "caption", "labelText",
    "confirmText", "cancelText", "defaultValue", "routeName", "subtext", "header",
    "tooltipText", "titleText", "errorMessage", "successMessage", "loadingText", "message",
    "displayName", "hint", "ariaLabel", "tabLabel", "menuLabel", "groupLabel",
    "sectionTitle", "emptyTitle", "emptyDescription", "confirmLabel", "cancelLabel",
    "okText", "doneText", "closeText", "nextText", "previousText", "backText", "submitText",
    "labelSubtext", "sectionTitleTranslationKey", "optionLabel", "menuItemLabel",
)
UI_PROP_SET = frozenset(UI_PROP_NAMES)

DANGER_PROPS = frozenset({
    "className", "style", "id", "key", "type", "path", "to", "href", "src", "method", "role",
    "rel", "target", "variant", "size", "format", "field", "prop", "strategy", "color", "code",
    "env", "domain", "model", "provider", "lang", "locale", "currency", "unit", "icon", "command",
    "action", "align", "side", "placement", "position", "direction", "layout", "mode",
})

NEAREST_PROP_RE = re.compile(r'\b([A-Za-z_$][\w$]*)\s*:\s*')
COMPARE_TAIL_RE = re.compile(r'(?:===|!==|==|!=)\s*$')
CASE_RE = re.compile(r'\bcase\s*$')
CALL_KEY_RE = re.compile(
    r'(?:\b(?:t|i18nKey|useTranslation|require|import|setTimeout|setInterval|atob|btoa)|'
    r'\.(?:get|has|set|delete|includes|indexOf|lastIndexOf|startsWith|endsWith|split|match|replace|querySelector|getElementById|addEventListener|postMessage))\s*\([^()]*$'
)

# 返回类别说明：
#   "ui"            - 明确 UI 显示位置（label/children/title/placeholder 等，含三元分支）
#   "name_prop"     - name: 属性（仅含空格短语可作为标签处理）
#   "general"       - 数组元素/Map 值等普通位置（非比较/非键名/非函数直接参数）
#   "danger_*"      - 危险位置：比较、switch case、对象键、函数调用参数、计算属性、DANGER 属性等


def classify_token(code, tok):
    prev = tok["prev"].rstrip()
    end = tok["end"]
    nxt = code[end:end + 30].lstrip()
    ps_full = tok["prev"]

    if prev.endswith("("):
        return "danger_function_call"
    # TS 数值枚举反向映射 e[e.Developer=2]="Developer"
    if prev.endswith("]=") or prev.endswith("]= "):
        return "danger_enum_reverse"

    # 计算属性 obj["key"]（不是数组元素 ["a", "b"]）
    if prev.endswith("["):
        before_bracket = prev[:-1].rstrip()
        if before_bracket and (before_bracket[-1].isalnum() or before_bracket[-1] in "_$.)?"):
            return "danger_computed_prop"

    # 对象键名: { "foo": ... 或 , "foo": ...
    if nxt.startswith(":") and (prev.endswith("{") or prev.endswith(",") or prev == ""):
        return "danger_object_key"

    if COMPARE_TAIL_RE.search(prev) or nxt.startswith("==") or nxt.startswith("!="):
        return "danger_comparison"

    if CASE_RE.search(prev):
        return "danger_case_label"

    if CALL_KEY_RE.search(prev):
        return "danger_function_call"

    # children:[图标组件, "文本"] 数组内的元素：若仍位于 children:[ 未闭合区间内且前面以 , 或 [ 分隔
    child_m = None
    for m_c in re.finditer(r'\bchildren\s*:\s*\[', prev):
        child_m = m_c
    if child_m is not None and child_m.start() > prev.rfind("]") and (prev.endswith(",") or prev.endswith("[")):
        return "ui"

    # Map 键值对数组的第二项值：[expr, "显示值"]（prev 以逗号结尾，下一个字符为 ]）
    if prev.endswith(",") and nxt.startswith("]") and re.search(r'\[[^\[\]]*,\s*$', prev):
        return "ui"

    # 最近属性归属判断
    props = list(NEAREST_PROP_RE.finditer(prev[-160:]))
    if props:
        last_p = props[-1]
        nearest = last_p.group(1)
        # 检查属性名后冒号到字符串之间的片段是否包含新的对象/JSX 嵌套边界
        tail_after_prop = prev[-160:][last_p.end():]
        if nearest in UI_PROP_SET:
            # defaultValue 仅允许句子型值（避免配置枚举 defaultValue:"auto" 被误翻）
            if nearest == "defaultValue":
                val = tok["value"].strip()
                if not (" " in val or val.startswith(("s", "S")) and False):
                    if " " not in val:
                        return "danger_default_enum"
            if len(tail_after_prop) <= 120 and not re.search(r'\}\s*,?\s*$', tail_after_prop):
                # 若 tail 以 "}" 收尾说明已离开该属性的值对象，不属于该属性值
                return "ui"
            if "{" not in tail_after_prop and len(tail_after_prop) <= 120:
                return "ui"
            return "general"
        if nearest in DANGER_PROPS:
            return "danger_prop"
        if nearest == "name":
            # name: 属性带空格的是按钮/标签文字，单词型不碰
            if " " in tok["value"].strip():
                return "name_prop"
            return "general"
        # 其他非白名单属性：若 prev 直接以该属性冒号结尾，视为 general（不进入 ui）
        if re.search(r'[A-Za-z_$][\w$]*\s*:\s*$', prev):
            return "general"
    elif re.search(r'[A-Za-z_$][\w$]*\s*:\s*$', prev):
        # prev 截断到 100 字符，属性名靠近末尾一定在上述 160 窗口内，这里兜底
        return "general"

    # children: [...] 数组中的字符串
    if re.search(r'\bchildren\s*:\s*\[[^\]]*$', prev):
        return "ui"

    # 其余属于数组元素、Map 元素对值等普通位置
    return "general"


# patcher 运行时允许替换的位置集合：严格限制为明确 UI 显示位置。
# 不再替换 general（避免误伤键盘映射表数组、内部常量字符串等非 UI 位置）。
ALLOWED_FOR_EXACT = frozenset({"ui", "name_prop"})
ALLOWED_FOR_UI_ONLY = frozenset({"ui", "name_prop"})
ALLOWED_UI_POSITIONS = frozenset({"ui", "name_prop"})

"""
构建 LM Studio 汉化词典 zh-CN.json：
- exact: 全文件离线审计 danger==0 的词条，补丁时替换 ui + general 位置
- ui_only: 存在危险位置（如函数参数、枚举反向映射）或补充的单词标签，仅替换 ui + name_prop 位置
- i18n_extra: 合并进 4100.js 官方 zh_CN 语言包的缺失键（按命名空间嵌套）
- i18n_override: 覆盖个别官方不自然译文（如 Runtimes -> 运行时间 改为 运行时）
"""
import os, re, json, glob

BASE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(BASE, "dist")
os.makedirs(OUT_DIR, exist_ok=True)

todo = json.load(open(os.path.join(BASE, "todo_values.json"), encoding="utf-8"))
seed = json.load(open(os.path.join(BASE, "seed_map.json"), encoding="utf-8"))
cand = json.load(open(os.path.join(BASE, "candidates.json"), encoding="utf-8"))
hard_map = json.load(open(os.path.join(BASE, "hard_index_map.json"), encoding="utf-8"))
missing_spec = json.load(open(os.path.join(BASE, "missing_paths.json"), encoding="utf-8"))
auto_official = json.load(open(os.path.join(BASE, "auto_official_extra.json"), encoding="utf-8"))
all_ui = json.load(open(os.path.join(BASE, "all_ui_strings.json"), encoding="utf-8"))

tr = {}
for p in sorted(glob.glob(os.path.join(BASE, "batches", "tr_*.json"))):
    tr.update(json.load(open(p, encoding="utf-8")))

merged_idx = {}
for k, v in {**seed, **tr}.items():
    i = int(k)
    if 0 <= i < len(todo) and isinstance(v, str) and v.strip() and v != todo[i]:
        merged_idx[i] = v

exact = {}
ui_only = {}

# 保留首尾空白的规范：若原文有首尾空格，译文对应保留（译文已显式带空格则直接用）
for s, i in hard_map.items():
    z = merged_idx.get(i)
    if not z or z == s:
        continue
    info = cand.get(s)
    if info is None:
        ui_only[s] = z
    elif info.get("danger", 1) == 0 and info.get("ui", 0) + info.get("name_prop", 0) + info.get("general", 0) > 0:
        exact[s] = z
    else:
        # 只要仍有 ui 或 name_prop 位置就收录到 ui_only
        if info.get("ui", 0) + info.get("name_prop", 0) > 0:
            ui_only[s] = z

# 全量扫描补充的官方词条（仅在 ui / name_prop 位置替换，保证安全）
for s, z in auto_official.items():
    if s not in exact and s not in ui_only:
        ui_only[s] = z

# 人工精选补充：单词级标签、设置下拉时长、弹窗/通知/说明等（全部走 ui_only 或安全位置）
extra_manual = {
    "Details:": "详情：",
    "Unknown": "未知",
    "Finalizing...": "正在完成……",
    "Select": "选择",
    "Cut": "剪切",
    "Paste": "粘贴",
    "Info": "信息",
    "Undo": "撤销",
    "Redo": "重做",
    "Copy As": "复制为",
    "Code": "代码",
    "Connected:": "已连接：",
    "Created:": "创建时间：",
    "Created: ": "创建时间：",
    "Downloading... ": "正在下载…… ",
    " Downloading...": " 正在下载……",
    " Pushing...": " 正在推送……",
    " Loading...": " 正在加载……",
    "Loading... ": "正在加载…… ",
    "Example: ": "示例：",
    "Inference": "推理",
    "Model: ": "模型：",
    "Normal": "正常",
    "OK": "确定",
    "Results:": "结果：",
    "Select All": "全选",
    "Share": "分享",
    "Total: ": "总计：",
    "Processor: ": "处理器：",
    "Context: ": "上下文：",
    "Current: ": "当前：",
    "Current:": "当前：",
    "Engine:": "引擎：",
    "Downloads:": "下载：",
    "Duration: ": "耗时：",
    "Filters:": "筛选条件：",
    "Find": "查找",
    "Find and Replace": "查找和替换",
    "Hide": "隐藏",
    "Hide Disabled": "隐藏已禁用项",
    "In-message files": "消息内文件",
    "Invalid": "无效",
    "MCP Name": "MCP 名称",
    "Model:": "模型：",
    "More Actions...": "更多操作……",
    "Networks:": "网络：",
    "Online:": "在线：",
    "Open Link": "打开链接",
    "Peers:": "节点：",
    "Presets": "预设",
    "Press ": "按 ",
    "Processed: ": "已处理：",
    "Recording...": "正在录音……",
    "Requesting...": "正在请求……",
    "Resolving...": "正在解析……",
    "Revision:": "版本：",
    "Samples: ": "样本数：",
    "Status:": "状态：",
    "Stop server ": "停止服务器 ",
    "Task Completed": "任务已完成",
    "Task Failed": "任务失败",
    "Theme: ": "主题：",
    "Thinking...": "正在思考……",
    "Type: ": "类型：",
    "Add MCP Server": "添加 MCP 服务器",
    "Agent": "智能体",
    "Any incoming policy": "任意入站策略",
    "Any outgoing policy": "任意出站策略",
    "Baseline access: this token allows general access to LM Studio API when authentication is turned on.": "基础访问权限：启用身份验证后，此令牌允许对 LM Studio API 进行常规访问。",
    "Be mindful: MCPs are useful, but they can be dangerous": "请注意：MCP 功能强大，但也可能带来风险",
    "Click or drag to show more above": "点击或拖动以显示上方更多内容",
    "Click or drag to show more below": "点击或拖动以显示下方更多内容",
    "Collapse section": "收起分组",
    "Expand section": "展开分组",
    "Create Tools Provider": "创建工具提供方",
    "Dictation Disconnected": "语音输入已断开",
    "One permission unlocks it": "只需一项权限即可解锁",
    "List, edit permissions, revoke": "查看、编辑权限或撤销",
    "A MCP server with the same name already exists. Adding this will overwrite the existing MCP server.": "同名 MCP 服务器已存在。添加此项将覆盖现有的 MCP 服务器。",
    " MCP servers can run arbitrary code on your computer. Please make sure you trust the source of this MCP. If you don't trust it, click Cancel.": " MCP 服务器可能在您的计算机上运行任意代码。请确保您信任此 MCP 的来源。如果不信任，请点击取消。",
    "Give LM Studio Accessibility access so the global shortcut can send the transcript into the app you are currently using.": "请授予 LM Studio 辅助功能权限，以便全局快捷键将转写文本发送到您当前使用的应用。",
    "Stop transcription or wait for it to finish first.": "请停止转写或等待转写完成。",
    "In API requests made to the server, provide the token in the": "向服务器发送 API 请求时，请在以下位置提供令牌：",
    "and follow the steps to enable LM Link in the app.": "并按照步骤在应用中启用 LM Link。",
    "with your the actual API token you created.": "替换为您创建的实际 API 令牌。",
    "function to process the user prompt before it goes to the LLM": "在发送给大模型之前处理用户提示词的函数",
    "{0} minutes (Last used)": "{0} 分钟（上次使用）",
    "1 minute": "1 分钟",
    "5 minutes": "5 分钟",
    "10 minutes": "10 分钟",
    "15 minutes": "15 分钟",
    "30 minutes": "30 分钟",
    "60 minutes": "60 分钟",
    "Go to Definition": "转到定义",
    "Go to References": "转到引用",
    "Rename Symbol": "重命名符号",
    "Format Document": "格式化文档",
    "Delete Line": "删除行",
    "Copy Line Down": "向下复制行",
    "Copy Line Up": "向上复制行",
}
for s, z in extra_manual.items():
    if s in exact:
        continue  # 已有更宽权限
    # 仅当在 all_ui 里确实处于 ui/name_prop 才加入，或 extra_manual 明确可信
    ui_only[s] = z

# 确保 exact 与 ui_only 不冲突
for k in list(ui_only.keys()):
    if k in exact:
        del ui_only[k]

# 第二轮实测巡检补充：设置各分组标题、REST API 文档导航、状态徽章与标签
extra_manual_2 = {
    "User Interface": "界面",
    "General Settings": "常规设置",
    "Models Directory": "模型目录",
    "App Info": "应用信息",
    "Developer Mode": "开发者模式",
    "Model Loading Guardrails": "模型加载保护",
    "On-Demand Loading and Model TTL": "按需加载与模型 TTL",
    "Experimental Settings": "实验性设置",
    "Runtime Settings": "运行时设置",
    "Chat Style": "对话样式",
    "Conversation Auto-Naming": "对话自动命名",
    "Only loads when manually confirmed with Alt/Option.": "仅在按住 Alt/Option 手动确认时加载。",
    "Always allows loading, even if it may cause instability or crashes.": "始终允许加载，即使可能导致不稳定或崩溃。",
    "Image Input": "图像输入",
    "Block": "分块",
    "Bubble": "气泡",
    "Overview": "概览",
    "Quickstart": "快速上手",
    "Stateful Chats": "有状态对话",
    "Streaming events": "流式事件",
    "Chat with a model": "与模型对话",
    "List your models": "列出您的模型",
    "Load a model": "加载模型",
    "Download a model": "下载模型",
    "Unload a model": "卸载模型",
    "Get download status": "获取下载状态",
    "Chat Completions": "对话补全",
    "Completions (Legacy)": "补全（旧版）",
    "Decisions": "决策",
    "Embeddings": "嵌入",
    "List Models": "列出模型",
    "Responses": "响应",
    "OpenAI Compatibility": "OpenAI 兼容性",
    "OpenAI-compatible": "OpenAI 兼容",
    "Anthropic Compatibility": "Anthropic 兼容性",
    "Anthropic-compatible": "Anthropic 兼容",
    "Complete Download": "完成下载",
    "Messages": "消息",
    "Tools and Function Calling": "工具与函数调用",
    "Structured Output": "结构化输出",
    "Vision": "视觉",
    "Reasoning": "推理",
    "Highlights": "亮点",
    "Sources:": "来源：",
    "More from meta": "更多来自 Meta",
    "More from Meta": "更多来自 Meta",
    "General intelligence": "通用智能",
    "Efficient reasoning": "高效推理",
    "Agentic coding": "智能体编程",
    "Flexible thinking control": "灵活的思考控制",
    "Long context": "长上下文",
    "Vision and tool use": "视觉与工具调用",
    "NEW": "新",
    "Stopped": "已停止",
    "Running": "运行中",
    "Loading options...": "正在加载选项……",
    "No options found": "未找到选项",
    "Just now": "刚刚",
    "Less than 1 minute ago": "不到 1 分钟前",
    "1 min ago": "1 分钟前",
    "1 hour ago": "1 小时前",
    "1 day ago": "1 天前",
}
# 构建 i18n_extra（深合并到 zh_CN 各命名空间）并校验插值/组件标签
def set_nested(d, path_list, val):
    cur = d
    for k in path_list[:-1]:
        cur = cur.setdefault(k, {})
    cur[path_list[-1]] = val

def placeholders(s):
    return set(re.findall(r'\{\{[^}]+\}\}', s)), set(re.findall(r'<[A-Za-z][A-Za-z0-9]*\s*/?>', s))

i18n_extra = {}
bad_ph = []
for ns, path_list, idx in missing_spec:
    z = merged_idx.get(idx)
    if not z:
        continue
    en_val = todo[idx]
    pe, pl = placeholders(en_val)
    ze, zl = placeholders(z)
    if pe != ze or pl != zl:
        bad_ph.append((ns, path_list, en_val, z))
        continue
    set_nested(i18n_extra.setdefault(ns, {}), path_list, z)

if bad_ph:
    print("警告：以下词条因插值/标签不一致被跳过：", bad_ph)

i18n_override = {
    "sidebar": {
        "runtimes": "运行时"
    }
}

strings = {**ui_only, **exact}
# 额外保险：过滤掉纯 CSS 工具类组合、路径与 ns:key
for k in list(strings.keys()):
    s = k.strip()
    if re.match(r'^([a-z0-9\[\]\/.\:%-]+\s+){1,}[a-z0-9\[\]\/.\:%-]+$', s) and not re.search(r'[A-Z]', s) and '.' not in s:
        # 全小写多词组合且非纯自然短句则谨慎保留（其中一些确实是 label，运行时只换 ui 位置，故仅排除明显的 Tailwind 类）
        if re.search(r'\b(?:flex|w-|h-|p-|m-|text-|bg-|border|rounded|gap-|min-w|max-w)', s):
            del strings[k]

strings.update(extra_manual_2)

data = {
    "version": "1.0.1",
    "strings": strings,
    "i18n_extra": i18n_extra,
    "i18n_override": i18n_override,
}

out_path = os.path.join(OUT_DIR, "zh-CN.json")
json.dump(data, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print(f"词典已生成: {out_path}")
print(f"  exact: {len(exact)} 条")
print(f"  ui_only: {len(ui_only)} 条")
print(f"  i18n_extra 命名空间: { {k: len(v) for k, v in i18n_extra.items()} }")

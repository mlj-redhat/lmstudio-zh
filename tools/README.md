# tools/ 词典构建与提取管线

普通用户**不需要**运行本目录脚本，仓库根目录已附带现成的 `zh-CN.json`（1,841 条硬编码映射 + 官方 `zh_CN` 语言包补全/修正）。

## 1. 直接从现有数据重建词典（可离线复现）

```bash
python tools/build_dict.py
```

脚本读取本目录内的 `batches/tr_*.json`（译文表，以索引为键）和词条统计中间数据，输出到 `tools/dist/zh-CN.json`。该结果与根目录 `zh-CN.json` 完全一致；确认无误后可复制覆盖根目录 `zh-CN.json`。

## 2. 适配新版本 LM Studio（从本机安装重新提取原文）

本仓库**不分发** LM Studio 官方语言包导出文件（`i18n_dump/official_en.json`、`i18n_dump/official_zh_CN.json`）或任何官方 JS 资源。如需适配新版本：

1. 用 LM Studio 内置 Node 运行语言包提取脚本，从本机安装生成 `i18n_dump/`（已在 `.gitignore` 中忽略）：
   ```bash
   "<LM Studio安装目录>\resources\app\.webpack\bin\node.exe" tools/extract_locales.js "<LM Studio安装目录>"
   ```
   也可以先用系统 Node 执行：`node tools/extract_locales.js "D:\Apps\LM Studio"`（不传参数时会尝试常见安装路径）。
2. 依次运行本目录中的候选提取与扫描脚本（`scan_all_ui.py` -> `filter_ui2.py` -> `extract_candidates.py` / `prepare_todo.py` 等），重新生成中间统计文件。
3. 补充或修改 `batches/tr_*.json` 译文后执行 `python tools/build_dict.py`。

## 安全替换原则

`rules.py` 中的上下文分类是防止误伤代码逻辑的关键：补丁默认只替换明确 UI 属性位置（`ui`、`name_prop`）及人工逐一核实过的少量 `general` 白名单词，绝不替换函数比较、枚举映射等危险位置的字符串。修改规则时请保持这一约束。

# lmstudio-zh — LM Studio 简体中文汉化工具

为 **LM Studio Windows 桌面客户端**提供简体中文界面的非官方汉化工具。
直接对客户端本地的明文前端 JS 资源做**上下文安全替换 + 官方中文语言包补全**，不修改 `LM Studio.exe` 或任何 `.dll` 二进制文件，官方 Authenticode 数字签名保持 `Valid`，兼容开启 **Smart App Control** 的 Windows 11 系统。

> 非官方社区项目，与 LM Studio 官方无隶属或背书关系。LM Studio 名称与商标归其各自所有者所有。

## 特性

- **持久生效**：汉化写入本地渲染层 `.js` 资源文件，打一次补丁后，**双击桌面原版图标打开也是中文**。
- **不动二进制与签名**：只修改纯文本 JS，内置 `node.exe --check` 全量语法校验通过后才原子写回，失败自动不写坏文件。
- **官方语言包补全 + 硬编码翻译**：合并补全官方 `zh_CN` 缺失的词条、修正生硬误译（如把 `Runtime` 误译的“运行时间”修正为“运行时”），并翻译 1,841 条未接入 i18n 的硬编码界面文案（覆盖侧边栏、模型服务、REST API 文档菜单、模型库、设置全部分页等）。
- **安全上下文分类**：只替换 UI 属性位置及核实过的白名单词条，不误改快捷键表或内部枚举常量。
- **幂等与一键还原**：首次运行自动备份全部 190 个原版 JS（含 SHA256 清单）到 `%APPDATA%\LMStudioZh\backup`；重打前自动恢复原版，还原时逐字节校验哈希。

## 环境要求

- Windows 10 / Windows 11（64 位）
- 已安装 LM Studio 桌面客户端（在 `0.4.32` 版本实测通过）
- **Python 3.10 或更高版本**（推荐从 [python.org](https://www.python.org/downloads/) 安装，安装时勾选 **Add python.exe to PATH**，自带 tkinter；**普通用户日常使用本工具无需安装 Node.js**，脚本会自动使用 LM Studio 自带的 Node 做语法校验）

## 快速开始

1. 下载本仓库（`Code` -> `Download ZIP`，或 Releases 页面压缩包）并解压到任意目录。
2. 双击 **`启动汉化工具.cmd`** 打开图形管理界面，点击 **“一键汉化并启动 LM Studio”**。
   - 也可以直接双击 **`直接启动中文LMStudio.cmd`** 静默打补丁并启动。
3. 打补丁后，以后无论双击**原版 LM Studio 图标**还是桌面 **`LM Studio（中文）`** 快捷方式，打开都是中文界面（快捷方式带有自修复逻辑：若 LM Studio 升级覆盖了补丁，会自动重新打补丁）。

### 一键还原官方原版

- 方式一：在图形界面点击“一键还原官方原版”。
- 方式二：双击 **`一键还原原版.cmd`**。
- 工具会从备份恢复全部原版 `.js`、还原语言设置并复核 SHA256，然后重启官方客户端。

### 命令行参数

```bash
python app_main.py                      # 打开图形管理界面
python app_main.py --launch             # 确保补丁生效并启动 LM Studio（用于快捷方式）
python app_main.py --apply              # 应用补丁并重启客户端
python app_main.py --restore --launch   # 还原原版并启动官方英文客户端
```

## 保留英文的部分（刻意不翻）

- 模型库搜索返回的**远端模型名称、模型简介与 README 正文**：来自服务器数据，翻译会导致内容与仓库页面不一致。
- 推理引擎（llama.cpp / MLX 等）包自带的元数据说明。
- 个别与代码逻辑存在相等性比较的特殊字段（如 `Bypass Memory Load Warnings`，强改标题会破坏对应功能判断，已在代码层面规避）。

## 开发与贡献

- 修改翻译：编辑根目录 `zh-CN.json`（`strings` 为硬编码映射，`i18n_extra` 为语言包补全，`i18n_override` 为官方译文覆盖），或在 GUI 中点击“编辑汉化词典”。
- 重新构建词典与适配新版本：见 [`tools/README.md`](tools/README.md)。本仓库**不包含** LM Studio 官方语言包导出文件或官方 JS bundle，提取脚本可从你本机安装的客户端生成所需输入（已被 `.gitignore` 排除）。
- 欢迎提交 Issue 反馈新版本（语言包结构变动、新增未汉化页面等）或提交 Pull Request 补充词条。

## 免责声明

本工具按“现状”免费提供，仅供学习交流。修改本地应用资源存在一定风险（尽管工具已做完整备份与语法校验），请在重要工作前自行评估。LM Studio 官方升级可能会覆盖补丁，使用快捷方式启动时会自动检测并重打。

## 许可证

本项目代码与中文译文采用 [MIT License](LICENSE) 开源。LM Studio 官方软件及其资源版权归 LM Studio 团队所有，本仓库不分发任何官方二进制或完整资源文件。

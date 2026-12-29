"""
LM Studio 汉化补丁核心模块：
1. 备份原始 renderer/*.js（按版本目录 + SHA256 清单）到 %APPDATA%\\LMStudioZh\\backup
2. 合并 4100.js 内 zh_CN 语言包缺失键及覆盖项（深合并 JSON.parse('...') 模块）
3. 对全部非语言包 renderer/*.js 做精确上下文判定后的 UI 字符串替换（仅 ui / name_prop 位置）
4. 所有修改后的文件先经内置 node.exe --check 语法校验通过才原子写回
5. 重打前先恢复原版备份保证幂等；支持一键完整还原
"""
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from js_lexer import scan_js_strings, encode_js_string
from rules import classify_token, ALLOWED_UI_POSITIONS
from sys_utils import (
    config_dir, load_config, save_config, stop_lmstudio_processes,
    is_lmstudio_running, ensure_zh_language, lmstudio_settings_path, CREATE_NO_WINDOW,
)

PATCHED_MARKER = "/*LM_ZH_PATCHED*/"


def renderer_dir(lm_dir):
    return Path(lm_dir) / "resources" / "app" / ".webpack" / "renderer"


def node_exe_path(lm_dir):
    return Path(lm_dir) / "resources" / "app" / ".webpack" / "bin" / "node.exe"


def get_lmstudio_version(lm_dir):
    pkg = Path(lm_dir) / "resources" / "app" / "package.json"
    if pkg.is_file():
        try:
            return json.loads(pkg.read_text(encoding="utf-8")).get("version", "0.0.0")
        except Exception:
            pass
    return "unknown"


def _sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _safe_ver_dir(ver):
    return re.sub(r'[^A-Za-z0-9._+-]', '_', ver)


def get_backup_dir(lm_dir):
    return config_dir() / "backup" / _safe_ver_dir(get_lmstudio_version(lm_dir))


def load_manifest(lm_dir=None):
    if lm_dir is not None:
        mf = get_backup_dir(lm_dir) / "manifest.json"
        if mf.is_file():
            try:
                return json.loads(mf.read_text(encoding="utf-8"))
            except Exception:
                return None
        return None
    root = config_dir() / "backup"
    if root.is_dir():
        manifests = sorted(root.glob("*/manifest.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for mf in manifests:
            try:
                return json.loads(mf.read_text(encoding="utf-8"))
            except Exception:
                continue
    return None


def ensure_backup(lm_dir, force=False):
    """首次备份全部 renderer/*.js 原始字节与 SHA256，并记录初始语言设置"""
    bdir = get_backup_dir(lm_dir)
    mf_path = bdir / "manifest.json"
    if mf_path.is_file() and not force:
        try:
            mf = json.loads(mf_path.read_text(encoding="utf-8"))
            if mf.get("files"):
                return mf
        except Exception:
            pass

    rd = renderer_dir(lm_dir)
    if not (rd / "main_window.js").is_file():
        raise RuntimeError(f"未找到 LM Studio 界面资源目录：{rd}")

    files_dst = bdir / "renderer"
    files_dst.mkdir(parents=True, exist_ok=True)
    manifest_files = {}
    for f in sorted(rd.glob("*.js")):
        data = f.read_bytes()
        shutil.copyfile(f, files_dst / f.name)
        manifest_files[f.name] = _sha256_bytes(data)

    old_lang = None
    sp = lmstudio_settings_path()
    if sp.is_file():
        try:
            old_lang = json.loads(sp.read_text(encoding="utf-8")).get("language")
        except Exception:
            pass

    manifest = {
        "app_version": get_lmstudio_version(lm_dir),
        "lm_dir": str(Path(lm_dir).resolve()),
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "original_language": old_lang,
        "files": manifest_files,
    }
    mf_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def restore_backup_files(lm_dir, mf=None):
    """从备份恢复全部原始 renderer JS 文件（恢复到磁盘原始哈希）"""
    mf = mf or load_manifest(lm_dir)
    if not mf:
        raise RuntimeError("没有找到可用的原版备份，无法还原。")
    bdir = get_backup_dir(lm_dir)
    if not (bdir / "manifest.json").is_file():
        # 兼容跨版本找到的最新备份目录
        root = config_dir() / "backup"
        cands = sorted(root.glob("*/manifest.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not cands:
            raise RuntimeError("备份目录为空，无法还原。")
        bdir = cands[0].parent
    rd = renderer_dir(lm_dir)
    restored = 0
    for name, sha in mf["files"].items():
        src = bdir / "renderer" / name
        if not src.is_file():
            raise RuntimeError(f"备份文件缺失：{src}")
        data = src.read_bytes()
        if _sha256_bytes(data) != sha:
            raise RuntimeError(f"备份文件校验失败（SHA256 不一致）：{src}")
        dst = rd / name
        tmp = rd / (name + ".restore_tmp")
        tmp.write_bytes(data)
        os.replace(tmp, dst)
        restored += 1
    return restored, mf


def is_currently_patched(lm_dir):
    """快速判断磁盘上是否仍是已打补丁状态（LM Studio 自动更新覆盖文件后返回 False）"""
    st_file = config_dir() / "state.json"
    if not st_file.is_file():
        return False
    try:
        st = json.loads(st_file.read_text(encoding="utf-8"))
        if not st.get("patched"):
            return False
        mf = load_manifest(lm_dir)
        if not mf:
            return False
        probe = st.get("probe_files", {})
        rd = renderer_dir(lm_dir)
        for name, patched_sha in probe.items():
            f = rd / name
            if not f.is_file() or _sha256_file(f) != patched_sha:
                return False
        return True
    except Exception:
        return False


def _deep_merge(dst, src):
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _deep_merge(dst[k], v)
        else:
            dst[k] = v


def _extract_zh_module_map(code):
    """从 4100.js 解析 ChineseCNStrings 的命名空间->模块ID 映射"""
    m_exp = re.search(r'\.ChineseCNStrings\s*=\s*([A-Za-z_$][\w$]*)\s*;', code)
    if not m_exp:
        raise RuntimeError("在 4100.js 中未找到 ChineseCNStrings 导出标识。")
    var_name = re.escape(m_exp.group(1))
    # 找到 const <var_name>={chat:xx.default,...}
    m_obj = None
    for m in re.finditer(var_name + r'\s*=\s*\{', code[:m_exp.end()]):
        m_obj = m
    if m_obj is None:
        raise RuntimeError("未找到中文语言包映射对象定义。")
    obj_open = m_obj.end() - 1
    obj_close = code.find("}", obj_open)
    obj_body = code[obj_open:obj_close + 1]
    alias_pairs = re.findall(r'(\w+):([A-Za-z_$][\w$]*)\.default', obj_body)
    # 中文别名定义在对象之前的窗口内（webpack 各语言别名变量互不重复）
    win = code[max(0, obj_open - 30000):obj_open]
    ns_mid = {}
    for ns, alias in alias_pairs:
        pat = r'\b' + re.escape(alias) + r'\s*=\s*[A-Za-z_$][\w$]*\(\s*[A-Za-z_$][\w$]*\(\s*(\d+)\s*\)\s*\)'
        matches = list(re.finditer(pat, win))
        if matches:
            ns_mid[ns] = matches[-1].group(1)
    if len(ns_mid) < 8:
        raise RuntimeError(f"解析中文语言包模块映射不完整（仅 {len(ns_mid)} 个命名空间），已中止以保证安全。")
    return ns_mid


def patch_locale_bundle(code, i18n_extra, i18n_override):
    """合并 4100.js 中 zh_CN 各 JSON.parse 语言包模块，返回 (新代码, 增补/覆盖键数, 模块ID列表)"""
    ns_mid = _extract_zh_module_map(code)
    targets = {}
    for ns in set(list(i18n_extra.keys()) + list(i18n_override.keys())):
        if ns in ns_mid and (i18n_extra.get(ns) or i18n_override.get(ns)):
            targets[ns_mid[ns]] = (ns, i18n_extra.get(ns, {}), i18n_override.get(ns, {}))

    replacements = []  # (start, end, new_literal)
    changed_keys = 0
    for mid, (ns, extra, override) in targets.items():
        # 确认模块 ID 仅被引用一次（不与其他语言共享 JSON 模块）
        t_refs = len(re.findall(r'\bt\(' + re.escape(mid) + r'\)', code))
        if t_refs != 1:
            raise RuntimeError(f"语言模块 {mid} 被引用 {t_refs} 次，疑似共享模块，已中止以保护其他语言。")
        m_mod = re.search(r'(?<!\d)' + re.escape(mid) + r'\s*:\s*', code)
        if not m_mod:
            raise RuntimeError(f"未找到语言模块定义：{mid}")
        jp = code.find("JSON.parse(", m_mod.end(), m_mod.end() + 400)
        if jp == -1:
            raise RuntimeError(f"语言模块 {mid} 非预期 JSON.parse 格式。")
        sub = code[jp:jp + 1500000]
        str_tok = None
        for tok in scan_js_strings(sub):
            if tok["kind"] == "string":
                str_tok = tok
                break
        if str_tok is None:
            raise RuntimeError(f"语言模块 {mid} 未找到 JSON 字符串字面量。")
        s_start = jp + str_tok["start"]
        s_end = jp + str_tok["end"]
        obj = json.loads(str_tok["value"])
        before_dump = json.dumps(obj, ensure_ascii=False, sort_keys=True)
        _deep_merge(obj, extra)
        _deep_merge(obj, override)
        after_dump = json.dumps(obj, ensure_ascii=False, sort_keys=True)
        if before_dump != after_dump:
            new_payload = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
            replacements.append((s_start, s_end, encode_js_string(new_payload, str_tok["quote"])))
            changed_keys += 1

    for s, e, rep in sorted(replacements, key=lambda x: x[0], reverse=True):
        code = code[:s] + rep + code[e:]
    return code, changed_keys, sorted(targets.keys())


def _find_docs_ranges(code):
    """定位 main_window.js 内英文文档文章模块区间，避免修改文档示例标题/内部键"""
    positions = [m.start() for m in re.finditer(r'(?:articles:\[\{route:|type:"article",route:)', code)]
    if not positions:
        return []
    first, last = positions[0], positions[-1]
    before = code[max(0, first - 200000):first]
    hm = None
    for m in re.finditer(r'[,\{](\d+):\s*\(', before):
        hm = m
    start_bound = max(0, first - 200000) + hm.start() if hm else max(0, first - 10000)
    after = code[last:last + 500000]
    ends = [m.start() for m in re.finditer(r'\},\d+:\s*\(', after)]
    end_bound = last + ends[0] + 1 if ends else min(len(code), last + 100000)
    return [(start_bound, end_bound)]


def _check_js_file(node_exe, tmp_dir, fname, content):
    tmp_path = Path(tmp_dir) / fname
    tmp_path.write_bytes(content)
    try:
        r = subprocess.run(
            [str(node_exe), "--check", str(tmp_path)],
            capture_output=True, text=True, timeout=120, creationflags=CREATE_NO_WINDOW,
        )
        if r.returncode != 0:
            return fname, False, (r.stderr or r.stdout or "node --check failed")[:400]
        return fname, True, ""
    except Exception as e:
        return fname, False, str(e)
    finally:
        try:
            tmp_path.unlink()
        except OSError:
            pass


def load_dictionary(custom_path=None):
    p = Path(custom_path) if custom_path else Path(__file__).resolve().parent / "zh-CN.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    # 兼容早期 exact/ui_only 结构
    strings = data.get("strings") or {**data.get("ui_only", {}), **data.get("exact", {})}
    return {
        "path": p,
        "strings": strings,
        "i18n_extra": data.get("i18n_extra", {}),
        "i18n_override": data.get("i18n_override", {}),
    }


def apply_patch(lm_dir, restart=False, progress_cb=None):
    def prog(pct, msg):
        if progress_cb:
            progress_cb(pct, msg)

    lm_dir = Path(lm_dir)
    rd = renderer_dir(lm_dir)
    node_exe = node_exe_path(lm_dir)
    if not node_exe.is_file():
        raise RuntimeError(f"未找到内置 node.exe：{node_exe}")
    if not (rd / "4100.js").is_file():
        raise RuntimeError(f"未找到语言包文件：{rd / '4100.js'}（版本结构可能已变化）")

    was_running = is_lmstudio_running()
    if was_running:
        prog(2, "正在关闭运行中的 LM Studio...")
        if not stop_lmstudio_processes():
            raise RuntimeError("无法关闭正在运行的 LM Studio，请手动退出后重试。")
        time.sleep(0.6)

    # 1. 备份并从原版恢复，保证重打幂等
    prog(5, "正在检查并准备原版备份...")
    mf = ensure_backup(lm_dir)
    restore_backup_files(lm_dir, mf)

    # 2. 加载词典
    dic = load_dictionary()
    strings = dic["strings"]

    # 3. 补丁 4100.js 中文语言包
    prog(12, "正在补全官方 zh_CN 语言包缺失词条...")
    f4100 = rd / "4100.js"
    orig_4100 = f4100.read_text(encoding="utf-8")
    new_4100, touched_modules, mod_ids = patch_locale_bundle(orig_4100, dic["i18n_extra"], dic["i18n_override"])
    # 加入补丁标记，便于外部确认（放在文件末尾注释，不影响语法）
    locale_changed = new_4100 != orig_4100

    # 4. 硬编码 UI 字符串替换
    prog(20, "正在扫描全部界面 JS 文件中的硬编码英文文案...")
    candidate_files = []
    for f in sorted(rd.glob("*.js")):
        if f.name == "4100.js":
            continue
        code = f.read_text(encoding="utf-8")
        if "classicLocalizationResources" in code[:400000]:
            continue
        candidate_files.append((f, code))

    pending = {}  # fname -> bytes
    edit_stats = {}
    total_to_check = len(candidate_files)

    tmp_check_dir = config_dir() / "tmp_check"
    tmp_check_dir.mkdir(parents=True, exist_ok=True)

    # 已人工逐一核对 general 上下文均为界面文案的特定词条（如状态徽章、返回时间串）
    curated_general = {
        "Stopped", "Running", "Loading options...", "No options found",
        "Just now", "Less than 1 minute ago", "1 min ago", "1 hour ago", "1 day ago",
        "Download", "Complete Download",
    }
    # 模板字符串静态片段精确翻译（不含首尾反引号）
    template_part_map = {
        " mins ago": " 分钟前",
        " hours ago": " 小时前",
        " days ago": " 天前",
    }

    def process_one(item):
        f, code = item
        toks = scan_js_strings(code)
        edits = []
        for tok in toks:
            kind = tok["kind"]
            if kind == "template_part":
                tpz = template_part_map.get(tok["value"])
                if tpz and tpz != tok["value"]:
                    enc = tpz.replace("\\", "\\\\").replace("`", "\\`").replace("${", "\\${")
                    edits.append((tok["start"], tok["end"], enc))
                continue
            if kind not in ("string", "template_quasi"):
                continue
            val = tok["value"]
            z = strings.get(val)
            if z is None or z == val:
                continue
            cat = classify_token(code, tok)
            curated_default = val in ("OpenAI-compatible", "Anthropic-compatible") and cat == "danger_default_enum"
            if cat in ALLOWED_UI_POSITIONS or (val in curated_general and cat == "general") or curated_default:
                edits.append((tok["start"], tok["end"], encode_js_string(z, tok["quote"])))
        new_code = code
        for s, e, rep in reversed(edits):
            new_code = new_code[:s] + rep + new_code[e:]

        # 特定已核实上下文的片段精确替换（如 children 数组内被内联图标 className 截断窗口的标签）
        targeted_snippets = [
            ('"Auto-latch onto generating message"', '"自动跟随生成中的消息"'),
            ('?"Vision":null', '?"视觉":null'),
            ('?"Reasoning":null', '?"推理":null'),
        ]
        n_snip = 0
        for old_snip, new_snip in targeted_snippets:
            cnt = new_code.count(old_snip)
            if cnt > 0:
                new_code = new_code.replace(old_snip, new_snip)
                n_snip += cnt

        total_n = len(edits) + n_snip
        if total_n == 0:
            return f.name, None, 0
        new_code = new_code + "\n" + PATCHED_MARKER + "\n"
        b = new_code.encode("utf-8")
        # 先做语法检查，通过后返回
        _, ok, err = _check_js_file(str(node_exe), tmp_check_dir, f.name, b)
        if not ok:
            return f.name, None, -1  # -1 表示语法检查失败
        return f.name, b, total_n

    done_count = 0
    syntax_failures = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(process_one, item) for item in candidate_files]
        for fut in concurrent.futures.as_completed(futures):
            fname, b, n = fut.result()
            done_count += 1
            if b is not None and n > 0:
                pending[fname] = b
                edit_stats[fname] = n
            elif n == -1:
                syntax_failures.append(fname)
            if done_count % 10 == 0 or done_count == len(candidate_files):
                pct = 20 + int(done_count / max(1, len(candidate_files)) * 60)
                prog(pct, f"已扫描 {done_count}/{len(candidate_files)} 个文件，待写入 {len(pending)} 个...")

    # 5. 写入修改后的文件（原子替换）
    prog(82, "正在写入汉化后的界面资源文件...")
    if locale_changed or not pending:
        b_loc = (new_4100 + "\n" + PATCHED_MARKER + "\n").encode("utf-8")
        _, ok_l, err_l = _check_js_file(str(node_exe), tmp_check_dir, "4100.js", b_loc)
        if not ok_l:
            raise RuntimeError(f"语言包补丁语法校验失败：{err_l}")
        tmp_real = rd / "4100.js.lmzh_new"
        tmp_real.write_bytes(b_loc)
        os.replace(tmp_real, f4100)
        edit_stats["4100.js"] = f"i18n:{touched_modules}"

    for name, b in pending.items():
        dst = rd / name
        tmp = rd / (name + ".lmzh_new")
        tmp.write_bytes(b)
        os.replace(tmp, dst)

    # 清理临时检查目录残留（若有）
    try:
        for p in tmp_check_dir.glob("*"):
            p.unlink(missing_ok=True)
    except OSError:
        pass

    # 6. 确保配置语言为 zh_CN
    prog(90, "正在确认客户端语言设置为简体中文...")
    old_lang = ensure_zh_language()

    probe_names = list(pending.keys())[:3] + ["4100.js"]
    probe = {n: _sha256_file(rd / n) for n in probe_names}
    state = {
        "patched": True,
        "version": get_lmstudio_version(lm_dir),
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_string_edits": sum(v for v in edit_stats.values() if isinstance(v, int)),
        "modified_files": sorted(edit_stats.keys()),
        "probe_files": probe,
    }
    (config_dir() / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    cfg = load_config()
    cfg["lmstudio_dir"] = str(lm_dir.resolve())
    save_config(cfg)

    if restart or was_running:
        prog(96, "正在启动中文 LM Studio...")
        from sys_utils import launch_lmstudio
        launch_lmstudio(lm_dir)

    prog(100, "汉化完成。")
    return {
        "total_string_edits": state["total_string_edits"],
        "modified_files_count": len(edit_stats),
        "i18n_modules_touched": touched_modules,
        "syntax_failures": syntax_failures,
        "old_language": old_lang,
        "launched": bool(restart or was_running),
    }


def restore_original(lm_dir, relaunch=True, progress_cb=None):
    def prog(pct, msg):
        if progress_cb:
            progress_cb(pct, msg)

    prog(5, "正在关闭 LM Studio...")
    stop_lmstudio_processes()
    time.sleep(0.5)
    prog(20, "正在从备份恢复原版界面文件...")
    restored, mf = restore_backup_files(lm_dir)

    # 恢复原始语言设置（若备份时记录过）
    old_lang = mf.get("original_language")
    if old_lang:
        sp = lmstudio_settings_path()
        try:
            data = json.loads(sp.read_text(encoding="utf-8")) if sp.is_file() else {}
            data["language"] = old_lang
            sp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    # 复核哈希确保全部与原版一致
    prog(75, "正在校验还原后的文件哈希...")
    rd = renderer_dir(lm_dir)
    mismatches = [n for n, sha in mf["files"].items() if _sha256_file(rd / n) != sha]
    (config_dir() / "state.json").write_text(json.dumps({"patched": False, "time": time.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False, indent=2), encoding="utf-8")

    if relaunch:
        prog(90, "正在启动官方原版 LM Studio...")
        from sys_utils import launch_lmstudio
        launch_lmstudio(lm_dir)
    prog(100, "还原完成。")
    return {"restored_files": restored, "hash_mismatches": mismatches, "relaunched": relaunch}

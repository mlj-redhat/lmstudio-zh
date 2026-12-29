"""
LM Studio 汉化工具 —— 主入口
支持运行模式：
  1. 无参数：打开图形管理界面（GUI）
  2. --launch：静默模式，确保磁盘汉化补丁生效后启动 LM Studio（供桌面中文快捷方式使用）
  3. --apply：命令行直接打补丁并启动中文客户端
  4. --restore：命令行还原官方原版文件（可配合 --launch 启动）
"""
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

from sys_utils import (
    find_lmstudio_dir, is_lmstudio_running, stop_lmstudio_processes,
    launch_lmstudio, create_desktop_shortcut, config_dir, load_config, save_config,
)
import patcher


def _show_error_box(title, msg):
    try:
        u32 = ctypes.windll.user32
        if hasattr(u32, "MessageBoxTimeoutW"):
            u32.MessageBoxTimeoutW(0, f"{title}\n\n{msg}", "LM Studio 汉化工具", 0x10, 0, 20000)
        else:
            u32.MessageBoxW(0, f"{title}\n\n{msg}", "LM Studio 汉化工具", 0x10)
    except Exception:
        pass


def run_silent_launch():
    """确保补丁在磁盘生效（若 LM Studio 更新覆盖了文件则自动重打），然后正常启动客户端"""
    try:
        lm_dir = find_lmstudio_dir()
        if not lm_dir:
            raise RuntimeError("未找到 LM Studio 安装目录，请先运行一次汉化管理界面手动指定路径。")
        if not patcher.is_currently_patched(lm_dir):
            patcher.apply_patch(lm_dir, restart=False)
        else:
            from sys_utils import ensure_zh_language
            ensure_zh_language()
        if not is_lmstudio_running():
            launch_lmstudio(lm_dir)
        else:
            # 客户端已在运行：再启动一次会由 Electron 单实例机制把已有窗口带到前台
            launch_lmstudio(lm_dir)
        with open(config_dir() / "launch.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} 已通过中文快捷方式启动 LM Studio\n")
        return 0
    except Exception as e:
        err = f"{e}\n{traceback.format_exc()}"
        try:
            (config_dir() / "launch_error.log").write_text(err, encoding="utf-8")
        except Exception:
            pass
        _show_error_box("LM Studio 中文启动失败", str(e))
        return 1


def start_gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext

    root = tk.Tk()
    root.title("LM Studio 汉化工具")
    root.geometry("760x680")
    root.minsize(740, 660)
    root.configure(bg="#F3F5F9")

    try:
        app_dir = Path(__file__).resolve().parent
        if (app_dir / "app.ico").is_file():
            root.iconbitmap(str(app_dir / "app.ico"))
    except Exception:
        pass

    font_title = ("Microsoft YaHei UI", 18, "bold")
    font_sub = ("Microsoft YaHei UI", 10)
    font_h2 = ("Microsoft YaHei UI", 11, "bold")
    font_body = ("Microsoft YaHei UI", 10)
    font_btn = ("Microsoft YaHei UI", 12, "bold")

    header = tk.Frame(root, bg="#1E3A8A", height=96)
    header.pack(fill="x")
    header.pack_propagate(False)
    tk.Label(header, text="LM Studio 汉化工具", font=font_title, fg="white", bg="#1E3A8A").place(x=28, y=16)
    tk.Label(header, text="全面补全官方中文  ·  覆盖硬编码新界面文案  ·  不改动主程序，数字签名完好", font=font_sub, fg="#DBEAFE", bg="#1E3A8A").place(x=30, y=58)

    card = tk.Frame(root, bg="white", highlightbackground="#E2E8F0", highlightthickness=1)
    card.pack(fill="x", padx=22, pady=(18, 10))

    tk.Label(card, text="客户端信息", font=font_h2, fg="#0F172A", bg="white").grid(row=0, column=0, columnspan=3, sticky="w", padx=18, pady=(12, 8))

    tk.Label(card, text="安装目录：", font=font_body, fg="#475569", bg="white").grid(row=1, column=0, sticky="w", padx=(18, 4), pady=4)
    dir_var = tk.StringVar(value=str(find_lmstudio_dir() or ""))
    dir_entry = tk.Entry(card, textvariable=dir_var, font=font_body, state="readonly", bg="#F8FAFC", fg="#0F172A", relief="flat", width=56)
    dir_entry.grid(row=1, column=1, sticky="w", pady=4)

    def browse_dir():
        d = filedialog.askdirectory(title="选择 LM Studio 安装目录（包含 LM Studio.exe 的文件夹）")
        if not d:
            return
        from sys_utils import _valid_lmstudio_dir
        v = _valid_lmstudio_dir(d)
        if not v:
            messagebox.showerror("目录无效", "所选目录下没有找到 LM Studio.exe 或 resources\\app 结构，请选择正确的安装目录。")
            return
        dir_var.set(str(v))
        cfg = load_config()
        cfg["lmstudio_dir"] = str(v)
        save_config(cfg)
        refresh_info()

    tk.Button(card, text="更改目录", font=font_body, command=browse_dir, bg="#EEF2FF", fg="#1D4ED8", activebackground="#DBEAFE", relief="flat", padx=10, pady=2, cursor="hand2").grid(row=1, column=2, padx=(8, 18), pady=4)

    tk.Label(card, text="版本 / 状态：", font=font_body, fg="#475569", bg="white").grid(row=2, column=0, sticky="w", padx=(18, 4), pady=(4, 12))
    status_var = tk.StringVar(value="检测中...")
    tk.Label(card, textvariable=status_var, font=font_body, fg="#0F172A", bg="white", anchor="w").grid(row=2, column=1, columnspan=2, sticky="w", pady=(4, 12))

    def refresh_info():
        d_str = dir_var.get()
        if not d_str or not Path(d_str).is_dir():
            found = find_lmstudio_dir()
            d_str = str(found or "")
            dir_var.set(d_str)
        if d_str and Path(d_str).is_dir():
            ver = patcher.get_lmstudio_version(d_str)
            running = "运行中" if is_lmstudio_running() else "未运行"
            zh_state = "已应用汉化" if patcher.is_currently_patched(d_str) else "未打补丁（或已被更新覆盖）"
            status_var.set(f"版本 v{ver}   |   客户端：{running}   |   {zh_state}")
        else:
            status_var.set("未检测到 LM Studio，请点击“更改目录”手动选择")

    refresh_info()

    def auto_refresh():
        if not busy_flag["busy"]:
            refresh_info()
        root.after(5000, auto_refresh)

    lbl_row = tk.Frame(root, bg="#F3F5F9")
    lbl_row.pack(fill="x", padx=24, pady=(4, 4))
    tk.Label(lbl_row, text="运行日志", font=font_h2, fg="#0F172A", bg="#F3F5F9").pack(side="left")
    progress_var = tk.StringVar(value="就绪")
    tk.Label(lbl_row, textvariable=progress_var, font=font_sub, fg="#2563EB", bg="#F3F5F9").pack(side="right")

    log_frame = tk.Frame(root, bg="white", highlightbackground="#E2E8F0", highlightthickness=1)
    log_frame.pack(fill="both", expand=True, padx=22, pady=(0, 12))
    log_text = scrolledtext.ScrolledText(log_frame, font=("Microsoft YaHei UI", 9), bg="#F8FAFC", fg="#334155", relief="flat", height=8, state="disabled", wrap="word")
    log_text.pack(fill="both", expand=True, padx=10, pady=8)

    def log(msg):
        def _append():
            log_text.configure(state="normal")
            log_text.insert("end", f"[{time.strftime('%H:%M:%S')}] {msg}\n")
            log_text.see("end")
            log_text.configure(state="disabled")
        if threading.current_thread() is threading.main_thread():
            _append()
        else:
            root.after(0, _append)

    ops = tk.Frame(root, bg="#F3F5F9")
    ops.pack(fill="x", padx=22, pady=(0, 14))

    busy_flag = {"busy": False}
    btns = []

    def set_busy(b):
        busy_flag["busy"] = b
        st = "disabled" if b else "normal"
        for btn in btns:
            btn.configure(state=st)

    def get_dir_or_warn():
        d = Path(dir_var.get()) if dir_var.get() else find_lmstudio_dir()
        if not d or not (d / "LM Studio.exe").is_file():
            messagebox.showerror("找不到客户端", "请先点击“更改目录”指定 LM Studio 安装位置。")
            return None
        return d

    def do_patch():
        if busy_flag["busy"]:
            return
        d = get_dir_or_warn()
        if not d:
            return
        if is_lmstudio_running() and not messagebox.askyesno("重启以应用中文", "LM Studio 当前正在运行。应用界面汉化需要关闭并重启客户端窗口。\n\n是否立即执行？"):
            return
        set_busy(True)
        progress_var.set("正在打汉化补丁...")

        def worker():
            try:
                stats = patcher.apply_patch(
                    str(d), restart=True,
                    progress_cb=lambda pct, msg: root.after(0, lambda m=msg, p=pct: (progress_var.set(f"{m} ({p}%)"))),
                )
                log(f"汉化完成并启动！共替换硬编码文案 {stats['total_string_edits']} 处，更新 {stats['i18n_modules_touched']} 个语言模块，修改 {stats['modified_files_count']} 个文件。")
                if stats["syntax_failures"]:
                    log(f"注意：有 {len(stats['syntax_failures'])} 个文件未通过语法自检已自动跳过：{', '.join(stats['syntax_failures'])}")
                root.after(0, lambda: messagebox.showinfo("汉化成功", "LM Studio 已以中文界面启动！\n\n汉化已持久写入界面资源，之后直接双击桌面“LM Studio（中文）”或原版图标都可显示中文。"))
            except Exception as e:
                log(f"汉化失败：{e}")
                log(traceback.format_exc().splitlines()[-1])
                root.after(0, lambda err=str(e): messagebox.showerror("汉化失败", f"操作失败：\n\n{err}"))
            finally:
                root.after(0, lambda: (set_busy(False), progress_var.set("就绪"), refresh_info()))

        threading.Thread(target=worker, daemon=True).start()

    def do_restore():
        if busy_flag["busy"]:
            return
        d = get_dir_or_warn()
        if not d:
            return
        if not messagebox.askyesno("还原官方原版", "将从原版备份恢复全部官方英文 JS 文件并重启 LM Studio。\n\n是否继续？"):
            return
        set_busy(True)

        def worker():
            try:
                res = patcher.restore_original(str(d), relaunch=True, progress_cb=lambda p, m: root.after(0, lambda mm=m: progress_var.set(mm)))
                log(f"已还原 {res['restored_files']} 个原版文件，SHA256 校验不一致数：{len(res['hash_mismatches'])}。")
                root.after(0, lambda: messagebox.showinfo("已还原", "已成功还原为官方原版界面并重新启动。"))
            except Exception as e:
                log(f"还原失败：{e}")
                root.after(0, lambda err=str(e): messagebox.showerror("还原失败", str(err)))
            finally:
                root.after(0, lambda: (set_busy(False), progress_var.set("就绪"), refresh_info()))

        threading.Thread(target=worker, daemon=True).start()

    btn_main = tk.Button(ops, text="一键汉化并启动 LM Studio", font=font_btn, command=do_patch, bg="#2563EB", fg="white", activebackground="#1D4ED8", activeforeground="white", relief="flat", height=2, cursor="hand2")
    btn_main.pack(fill="x")

    row2 = tk.Frame(ops, bg="#F3F5F9")
    row2.pack(fill="x", pady=(10, 6))
    btn_restore = tk.Button(row2, text="一键还原官方原版", font=font_body, command=do_restore, bg="white", fg="#B91C1C", relief="solid", bd=1, padx=10, pady=5, cursor="hand2")
    btn_restore.pack(side="left", padx=(0, 8))

    def do_shortcut():
        try:
            d = get_dir_or_warn() or Path.cwd()
            lnk = create_desktop_shortcut(d)
            log(f"已创建桌面快捷方式：{lnk}")
            messagebox.showinfo("成功", f"已在桌面创建：{lnk.name}\n\n以后双击它可自动检查汉化状态（若客户端更新覆盖了补丁会自动重打）并启动中文界面。")
        except Exception as e:
            messagebox.showerror("创建失败", str(e))

    btn_shortcut = tk.Button(row2, text="创建桌面中文快捷方式", font=font_body, command=do_shortcut, bg="white", fg="#1D4ED8", relief="solid", bd=1, padx=10, pady=5, cursor="hand2")
    btn_shortcut.pack(side="left", padx=(0, 8))

    def edit_dict():
        p = Path(__file__).resolve().parent / "zh-CN.json"
        os.startfile(str(p))
        log("已打开词典 zh-CN.json。修改其中的 strings 键值保存后，重新点击“一键汉化并启动”即可生效。")

    btn_dict = tk.Button(row2, text="编辑汉化词典", font=font_body, command=edit_dict, bg="white", fg="#334155", relief="solid", bd=1, padx=10, pady=5, cursor="hand2")
    btn_dict.pack(side="left")

    btns.extend([btn_main, btn_restore, btn_shortcut, btn_dict])

    tk.Label(ops, text="提示：汉化落盘后持久有效，也可以直接双击官方原版 LM Studio 快捷方式启动中文界面。", font=font_sub, fg="#64748B", bg="#F3F5F9").pack(anchor="w", pady=(6, 0))

    log("本工具只修改 LM Studio 界面资源中的纯文本 JS 文件（硬编码文案 + 官方中文语言包补全）。")
    log("不会改动 LM Studio.exe 与任何二进制文件，官方数字签名保持 Valid，兼容 Windows 智能应用控制 (SAC)。")
    root.after(5000, auto_refresh)
    root.mainloop()


if __name__ == "__main__":
    import os
    if "--launch" in sys.argv:
        sys.exit(run_silent_launch())
    elif "--apply" in sys.argv:
        d = find_lmstudio_dir()
        if not d:
            print("未找到 LM Studio 安装目录")
            sys.exit(1)
        s = patcher.apply_patch(str(d), restart=True)
        print("汉化完成:", json.dumps(s, ensure_ascii=False))
    elif "--restore" in sys.argv:
        d = find_lmstudio_dir()
        if not d:
            print("未找到 LM Studio 安装目录")
            sys.exit(1)
        r = patcher.restore_original(str(d), relaunch="--launch" in sys.argv)
        print("已还原:", json.dumps(r, ensure_ascii=False))
    else:
        start_gui()

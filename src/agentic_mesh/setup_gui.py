"""Optional native project setup. CLI installations never import Tk."""

import json
import locale
from pathlib import Path
from queue import Empty, Queue
from threading import Thread

from .install import CLIENTS, MODES, configure


def run(command, args, *, project=None, client="codex", mode="auto"):
    try:
        import tkinter as tk
        from tkinter import filedialog, ttk
    except (ImportError, OSError) as exc:
        raise _headless(client, mode) from exc
    try:
        window = tk.Tk()
    except (tk.TclError, OSError) as exc:
        raise _headless(client, mode) from exc

    chinese = (locale.getlocale()[0] or "").lower().startswith("zh")

    def tr(en, zh):
        return zh if chinese else en

    window.title(tr("Mesh Repair MCP · Project setup", "Mesh Repair MCP · 项目安装"))
    window.columnconfigure(0, weight=1)
    window.resizable(True, False)
    frame = ttk.Frame(window, padding=20)
    frame.grid(sticky="ew")
    frame.columnconfigure(0, weight=1)
    project_path = tk.StringVar(value=str(project or Path.cwd()))
    selection = tk.StringVar(value=mode)
    ttk.Label(frame, text=tr("Project folder", "项目文件夹")).grid(row=0, sticky="w")
    folder = ttk.Entry(frame, textvariable=project_path, width=54)
    folder.grid(row=1, sticky="ew", pady=5)

    def browse():
        chosen = filedialog.askdirectory(
            parent=window, mustexist=True, initialdir=project_path.get()
        )
        if chosen:
            project_path.set(chosen)

    pick = ttk.Button(frame, text=tr("Choose…", "选择…"), command=browse)
    pick.grid(row=1, column=1, padx=(8, 0))
    ttk.Label(frame, text=tr("Client", "客户端")).grid(row=2, sticky="w")
    clients = ttk.Combobox(
        frame, state="readonly", values=("Codex", "Claude Code", "Cursor", "VS Code")
    )
    clients.current(tuple(CLIENTS).index(client))
    clients.grid(row=3, sticky="ew", pady=5)
    controls = [folder, pick, clients]
    modes = ttk.LabelFrame(frame, text=tr("Tools", "工具范围"), padding=10)
    modes.grid(row=4, columnspan=2, sticky="ew", pady=8)
    labels = (
        tr(
            "Automatic · Check and repair a copy with a report",
            "自动 · 检查、修复副本并生成报告",
        ),
        tr("CAD · Check, fix, compare and deliver", "CAD · 检查、修复、比较和交付"),
        tr("Core · Auto and CAD together", "核心 · 自动修复与 CAD 验收"),
        tr("GLB · Inspect and clean a static scene", "GLB · 检查并清理静态场景"),
        tr(
            "Full · All tools except Python execution",
            "完整 · 启用除执行 Python 脚本以外的所有工具",
        ),
    )
    for value, label in zip(MODES, labels):
        radio = ttk.Radiobutton(modes, text=label, variable=selection, value=value)
        if value == "core" and args[:1] == ["mesh-repair-mcp@0.6.0"]:
            continue
        radio.pack(anchor="w", pady=2)
        controls.append(radio)

    status = tk.Text(frame, height=7, width=58, wrap="word", state="disabled")
    status.grid(row=5, columnspan=2, sticky="ew", pady=(0, 10))
    replies = Queue()
    busy = False

    def show(message):
        status.configure(state="normal")
        status.delete("1.0", "end")
        status.insert("1.0", message)
        status.configure(state="disabled")

    def destination(*_):
        path = Path(project_path.get()) / tuple(CLIENTS.values())[clients.current()]
        show(
            tr(
                "Only this project's client configuration will change.",
                "只修改当前项目的客户端配置。",
            )
            + f"\n{path}\n"
            + tr(
                "Test files are temporary. Sessions stay under ~/.mesh-repair-workspace.",
                "测试文件自动清理。会话保存在 ~/.mesh-repair-workspace。",
            )
        )

    def poll():
        nonlocal busy
        try:
            result = replies.get_nowait()
        except Empty:
            window.after(100, poll)
            return
        busy = False
        for widget in controls:
            widget.state(["!disabled"])
        if isinstance(result, Exception):
            show(tr("Setup stopped. ", "操作已停止。") + str(result))
        elif "probe" in result:
            probe = result["probe"]
            if probe.get("glb_verified"):
                checks = tr("Textured GLB repair and readback passed.", "带贴图 GLB 修复及回读通过。")
            else:
                offset = probe["measured_spacing"]
                nominal = probe["nominal_spacing"]
                checks = tr(
                    f"{offset:.2f} mm rejected · {nominal:.2f} mm accepted",
                    f"{offset:.2f} mm 已检出偏差 · {nominal:.2f} mm 符合要求",
                )
                if probe.get("export_verified"):
                    checks += tr(
                        "\nRepair and STL readback passed.", "\n修复及 STL 回读通过。"
                    )
            title = (
                tr("Installed", "已安装")
                if result["status"] == "installed"
                else tr("Already installed", "已安装，配置无变更")
            )
            steps = {
                "codex": "在 Codex 信任并打开此项目，输入 /mcp 检查。",
                "claude": "在 Claude Code 中批准项目服务，输入 /mcp 检查。",
                "cursor": "在 Cursor 打开项目，在 Tools & MCP 中启用服务。",
                "vscode": "在 VS Code 打开项目，运行 MCP: List Servers 并启动服务。",
            }
            next_step = tr(result["next_step"], steps[result["client"]])
            count = len(probe["tools"])
            show(
                f"{title} · {count} {tr('tools', '个工具')}\n{checks}\n{next_step}\n{result['path']}"
            )
        elif "entry" in result:
            plan = (
                tr("Preview · Would install", "预览 · 准备安装")
                if result["planned"] == "installed"
                else tr("Preview · No changes", "预览 · 配置无变更")
            )
            show(
                f"{plan}\n{result['path']}\n"
                + json.dumps(result["entry"], ensure_ascii=False)
            )
        else:
            outcome = (
                tr("Removed", "已移除")
                if result["status"] == "removed"
                else tr("No project entry found", "项目中没有相应配置")
            )
            show(
                f"{outcome} · {result['path']}\n"
                + tr("Saved sessions kept.", "原有会话已保留。")
            )

    def start(action):
        nonlocal busy
        if busy:
            return
        if not project_path.get().strip():
            show(tr("Choose a project folder.", "请先选择项目文件夹。"))
            return
        selected = tuple(CLIENTS)[clients.current()]
        path = Path(project_path.get())
        chosen = selection.get()

        def worker():
            try:
                result = configure(
                    selected,
                    path,
                    command,
                    args,
                    mode=chosen,
                    dry_run=action == "preview",
                    remove=action == "remove",
                )
            except Exception as exc:
                result = exc
            replies.put(result)

        busy = True
        for widget in controls:
            widget.state(["disabled"])
        show(tr("Checking the project configuration…", "正在检查项目配置…"))
        Thread(target=worker, daemon=True).start()
        window.after(100, poll)

    buttons = ttk.Frame(frame)
    buttons.grid(row=6, columnspan=2, sticky="ew")
    for action, title in (
        ("preview", tr("Preview", "预览")),
        ("remove", tr("Remove", "移除")),
        ("install", tr("Test and install", "测试并安装")),
    ):
        button = ttk.Button(buttons, text=title, command=lambda a=action: start(a))
        primary = action == "install"
        button.pack(side="right" if primary else "left", padx=3)
        if primary:
            button.configure(default="active")
        controls.append(button)
    project_path.trace_add("write", destination)
    selection.trace_add("write", destination)
    clients.bind("<<ComboboxSelected>>", destination)
    destination()
    window.protocol(
        "WM_DELETE_WINDOW", lambda: window.bell() if busy else window.destroy()
    )
    window.mainloop()
    return 0


def _headless(client, mode):
    return ValueError(
        "A desktop display and Python with Tk are required for the setup window. "
        f"From your project directory run mesh-repair setup {client} --mode {mode} "
        "or add a client name to your original setup command to use the terminal."
    )

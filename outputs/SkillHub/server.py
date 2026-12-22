"""Skill Hub 本机浏览器服务，提供技能预览、整包替换、分发和回滚。"""
import base64
import winreg
import hashlib
import http.client
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from hub import Hub, CLIENTS, CONFIG_CLIENTS, manifest, identity, linked, skill_name, valid, client_ready, enable_map, toggle_plan, toggle_execute, pause_plan, pause_execute, workbuddy_overrides
from library import plan, execute, agents_selection
from storage import check_library
from transfer import matrix_view, matrix_plan, matrix_execute, choices, preview_transfer, transfer
from prompts import listing, legacy, save_prompts
from update import check as check_update, prepare as prepare_update, apply as apply_update

# 固定回环地址只供当前电脑的浏览器访问，不在局域网公开。
HOST, PORT = "127.0.0.1", 18761
# 启动器通过协议版本判断是否复用服务，避免新版网页操作旧服务。
APP_ID = "skillhub-local-v13"
# 程序版本号，与 GitHub Release 标签对应，用于前端展示和检查更新。
VERSION = "1.9.0"
BASE = Path(__file__).resolve().parent
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/transfer.js": ("transfer.js","text/javascript"),
         "/library.js": ("library.js","text/javascript"),
         "/update.js": ("update.js","text/javascript"),
         "/editor.js": ("editor.js", "text/javascript"), "/editor.css": ("editor.css", "text/css"),
         "/style.css": ("style.css", "text/css")}


# 当前用户登录项，只管理本程序生成的命令，不接收网页传来的路径。
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "Skill Hub"


def startup_command():
    """固定无窗口解释器与本机入口，登录时不打开网页。"""
    python = Path(sys.executable).with_name("pythonw.exe")
    script = BASE / "Skill Hub.pyw"
    return f'"{python}" -B -X utf8 "{script}" --background --login'


def startup_setting(data):
    """读取或显式切换当前用户登录项，保护同名外部启动项和其他安装位置。"""
    write = "enabled" in data
    if set(data) - {"enabled"} or write and type(data["enabled"]) is not bool:
        raise ValueError("开机启动参数无效。")
    command = startup_command()
    if write and data["enabled"]:
        if len(command.encode("utf-16le")) > 518:
            raise ValueError("启动路径过长，请移到较短的固定路径。")
        if not Path(sys.executable).with_name("pythonw.exe").is_file() or not (BASE/"Skill Hub.pyw").is_file():
            raise ValueError("找不到 pythonw.exe 或 Skill Hub.pyw。")
    access = winreg.KEY_QUERY_VALUE | (winreg.KEY_SET_VALUE if write else 0)
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, access)
    except FileNotFoundError:
        if not data.get("enabled"):
            return {"enabled":False}
        key = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, access)
    with key:
        try:
            existing = winreg.QueryValueEx(key, RUN_NAME)
        except FileNotFoundError:
            existing = None
        if existing is not None and existing != (command, winreg.REG_SZ):
            raise ValueError("同名启动项指向其他位置，已保留原设置。请先在原安装位置关闭自启。")
        if write and data["enabled"] != bool(existing):
            if data["enabled"]:
                winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, command)
            else:
                winreg.DeleteValue(key, RUN_NAME)
            state = startup_setting({})
            if state["enabled"] != data["enabled"]:
                raise RuntimeError("启动项核验失败，请刷新。")
            return state
        return {"enabled":bool(existing)}


# 从 assets/icon.ico 的 64 像素图层内嵌，兼容旧版更新器的固定文件清单。
BRAND_PNG = base64.b64decode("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")


def choose_folder(library=False):
    """在独立进程调起 Windows 文件夹选择框，网页不能自行指定任意磁盘路径。"""
    python = Path(sys.executable).with_name("python.exe")
    result = subprocess.run([str(python), "-B", "-X", "utf8", str(BASE / "server.py"), "--folder", "library" if library else "skill"],
                            capture_output=True, timeout=300, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode != 0:
        lines = result.stderr.decode("utf-8", "replace").strip().splitlines()
        message = lines[-1] if lines and "缺少组件" in lines[-1] else ""
        raise RuntimeError(message or "无法打开文件夹选择框，请确认启动 Skill Hub 的 Python 包含 Tcl/Tk。")
    return result.stdout.decode("utf-8").strip()


def select_native():
    """仅在用户点击导入后显示本机文件夹选择器。"""
    try:
        import tkinter as tk
        from tkinter import filedialog
    except ImportError as exc:
        raise ImportError("缺少组件 tkinter") from exc
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    chosen = filedialog.askdirectory(parent=root, title="选择公共技能目录（空目录或已核验副本）" if "library" in sys.argv else "选择包含 SKILL.md 的完整技能文件夹", mustexist=True)
    root.destroy()
    print(chosen)


def metadata(path):
    """提取说明、声明版本和入口文件日期。没有版本时留空。"""
    file = path / "SKILL.md"
    header = file.read_text(encoding="utf-8-sig", errors="replace")[:12000].split("\n---", 1)[0]
    def field(key):
        m = re.search("(?m)^" + key + r":[ \t]*(.+)$", header)
        return m[1].strip().strip("'\"")[:480] if m else ""
    return {"description": field("description"), "version": field("version"),
            "date": datetime.fromtimestamp(file.stat().st_mtime).strftime("%Y-%m-%d")}


def origin(path):
    """展示真实文件来源，区分其他管理器与本地实体目录。"""
    if not identity(path):
        return ""
    if not linked(path):
        return "本地目录"
    raw = os.readlink(path).lower()
    if ".cc-switch" in raw:
        return "CC Switch"
    if ".agents" in raw:
        return "Agents"
    return "外部链接"


class Manager:
    """维护预览版本和一次性导入凭据，所有变更在本机串行执行。"""
    def __init__(self, hub):
        self.hub = hub
        self.pending = None
        self.proposal = None
        self.update_pending = None

    def pending_library(self):
        """对比拟用目录与国内版的技能名称，预览不创建目录，也不判定同名包内容一致。"""
        hub = self.hub
        scan = {name:"待复制" for name in Hub(hub.home,"cn").scan()} if identity(hub.cn) else {}
        root = check_library(hub.home,hub.library,hub.roots)
        if root == hub.roots["agents"]:
            scan = {n:"待复制" for n in agents_selection(hub, scan)}
        if root.is_dir():
            for folder in root.iterdir():
                if hub.skips("cn",folder.name):
                    continue
                if folder.name.startswith(".") or (linked(folder) and root != hub.roots["agents"]) or not folder.is_dir():
                    continue
                entry = folder / "SKILL.md"
                if not identity(entry) or linked(entry) or not entry.is_file():
                    continue
                name = valid(folder.name)
                scan[name] = "同名待核验" if name in scan else "仅拟用目录"
        return scan

    def snapshot(self):
        """绑定预览状态、目录身份及入口修改时间，防止旧页面误操作。"""
        pending = self.hub.target == "library" and not self.hub.independent
        scan = self.pending_library() if pending else self.hub.scan()
        stamp = [self.hub.target, str(self.hub.master), str(self.hub.dest), scan, self.hub.ignored]
        for name in scan:
            for root in (self.hub.master, self.hub.dest):
                if pending and root == self.hub.dest and scan[name] == "待复制":
                    continue
                folder = root / name
                if identity(folder):
                    stamp.append((identity(folder), (folder / "SKILL.md").stat().st_mtime_ns))
        signature = hashlib.sha256(json.dumps(stamp).encode()).hexdigest()
        return scan, signature

    def history(self):
        """只向页面返回恢复所需的摘要，不发送原始文件或日志。"""
        return [{"id": p.name, "title": d["title"], "status": d["status"], "kind": d.get("kind","skill"),
                 "date": datetime.strptime(p.name[:15], "%Y%m%d-%H%M%S").strftime("%Y-%m-%d %H:%M:%S"),
                 "names": sorted({item["name"] for item in d["items"]+d.get("settings",[]) if item["root"]!="store"})}
                for p, d in self.hub.records()]

    def view(self):
        """按当前客户端呈现来源及与主库的差异。"""
        rows = []
        scan, revision = self.snapshot()
        enable_mode, enable_error, state_map = None, "", {}
        overrides = {}
        if self.hub.target in CLIENTS:
            enable_mode = "config" if self.hub.target in CONFIG_CLIENTS else "folder"
            try:
                if self.hub.target in ("cn","intl"):
                    overrides = workbuddy_overrides(self.hub.home,self.hub.target)
                state_map = enable_map(self.hub.home, self.hub.target, scan)
            except (ValueError, OSError) as exc:
                enable_error = str(exc)
        for name, status in scan.items():
            a, b = self.hub.master / name, self.hub.dest / name
            if self.hub.target == "library" and not self.hub.independent:
                # 所选目录尚未接管，明确区分现有文件和将从国内版补齐的文件。
                root = a if status == "待复制" else b
                rows.append(dict(name=name, status=status, cn=origin(a), consumers=[],
                                 intl="待复制" if root == a else "已有目录", present=None, enabled=None, **metadata(root)))
                continue
            root = b if status in ("仅国际版", "本端独有", "外部托管", "本端同名") else a
            if status=="已暂存":
                root=self.hub.pause_paths(self.hub.target,name,True)[0]
            consumers = self.hub.consumers(name,self.hub.master) if a.is_dir() else []
            # 当前客户端目录中是否存在该技能；启用状态读取客户端自身配置，目录不存在时视为未启用。
            present = status == "原生共享" or (b / "SKILL.md").is_file()
            native = [key for key in CLIENTS if self.hub.native(key) and client_ready(self.hub.home,key)
                      and not identity(self.hub.roots[key]/name)] if a.is_dir() else []
            if native and self.hub.source_view and status == "待分发":
                status = "已共享"
            enabled = (present and state_map.get(name, True)) if self.hub.target in CLIENTS else None
            rows.append(dict(name=name, status=status, cn=origin(a), consumers=consumers + native, native=native,
                             intl="原生共享" if status=="原生共享" else "主库联接" if status=="已共享" and not self.hub.source_view else origin(b),
                             present=present if self.hub.target in CLIENTS else None,
                             enabled=enabled, manual=overrides.get(name)=="user-invocable-only", **metadata(root)))
        return {"rows": rows, "revision": revision, "history": self.history(),
                "enableMode": enable_mode, "enableError": enable_error,
                # 客户端清单随本机初始化状态返回，前端只展示已存在的平台。
                "clients":[{"id":key,"label":CLIENTS[key][0],"ready":client_ready(self.hub.home,key),
                            "path":"~/" + CLIENTS[key][1] + "/skills"} for key in CLIENTS],
                "masterClient":next((key for key in CLIENTS if self.hub.roots[key] == self.hub.master), None),
                "agentsRoot":self.hub.library==self.hub.roots["agents"],
                "noSource":not self.hub.independent and not identity(self.hub.cn),
                "ignored":self.hub.ignored.get(self.hub.comparison_client,[]),
                "independent":self.hub.independent, "library":str(self.hub.library), "target":self.hub.target,
                "destination": str(self.hub.library) if self.hub.target=="library" else "~/" + CLIENTS[self.hub.target][1] + "/skills"}

    def prepare(self, selected, scan, revision):
        """先比较完整技能包，明确列出将从活动目录移走的文件。"""
        self.pending = None
        chosen = choose_folder()
        if not chosen:
            return {"cancelled": True}
        folder = Path(chosen).resolve(strict=True)
        name = skill_name(folder)
        if self.hub.skips(self.hub.target,name) or (not self.hub.independent and self.hub.skips("cn",name)):
            raise ValueError("本端或国内版主库已忽略此技能，请先恢复比对。")
        if scan.get(name)=="已暂存":
            raise ValueError("请先恢复暂存的本端技能。")
        if selected and selected != name:
            raise ValueError(f"所选技能为 {name}，与当前条目 {selected} 不一致。")
        if name.lower() in {x.lower() for x in scan} and name not in scan:
            raise ValueError("技能名称大小写不一致。")
        if any(folder.is_relative_to(h) or h.is_relative_to(folder) for h in
               (self.hub.history,self.hub.previous_history,self.hub.library/".skillhub")):
            raise ValueError("不能将历史目录或它的上级目录作为来源。")
        old = (self.hub.dest if scan.get(name) in ("仅国际版","本端独有") else self.hub.master) / name
        if name in scan and old.samefile(folder):
            raise ValueError("请从另一个文件夹选择新版，当前目录已经在使用。")
        new_files = manifest(folder)
        old_files = manifest(old) if name in scan else {}
        ticket = secrets.token_hex(20)
        self.pending = (ticket, time.monotonic(), revision, name, folder, new_files, old, old_files)
        return dict(ticket=ticket, name=name, count=len(new_files), source=str(folder),
                    added=len(new_files.keys()-old_files.keys()),
                    changed=sum(old_files[k]!=new_files[k] for k in old_files.keys() & new_files.keys()),
                    removed=sorted(old_files.keys()-new_files.keys()), **metadata(folder))

    def propose(self, data):
        """生成仅本次会话可提交的变更，路径只来自默认位置或系统选择框。"""
        self.proposal=None
        op=data.get("op")
        names=data.get("names")
        destination=None
        if op=="matrix":
            targets=data.get("targets")
            info=matrix_plan(self.hub,names,targets)
            token=secrets.token_hex(24)
            self.proposal=(token,time.monotonic(),self.hub.target,op,names,targets,info["signature"])
            changes=[{k:r[k] for k in ("key","name","replace","mode")} for r in info["changes"]]
            return {"ticket":token,"changes":changes,"skips":info["skips"]}
        if op=="transfer":
            name, targets=data.get("name"),data.get("targets")
            collect=data.get("collect",False)
            info=preview_transfer(self.hub,name,targets,collect)
            token=secrets.token_hex(24)
            self.proposal=(token,time.monotonic(),self.hub.target,op,name,targets,info["signature"],collect)
            return {"ticket":token,"mode":info["mode"],"recipients":info["recipients"]}
        if op=="adopt":
            key=data.get("client")
            info=plan(self.hub,op,client=key)
            token=secrets.token_hex(24)
            self.proposal=(token,time.monotonic(),self.hub.target,op,key,info["signature"],None,key)
            return {"ticket":token,"names":info["names"],"counts":info["counts"],"skipped":info["skipped"],
                    "destination":info["destination"],"fromPath":info["fromPath"],"external":info["external"],
                    "adopt":info["adopt"]}
        if op=="pause":
            name,resume=data.get("name"),data.get("enabled")
            signature=pause_plan(self.hub,name,resume)
            token=secrets.token_hex(24)
            self.proposal=(token,time.monotonic(),self.hub.target,op,name,signature,resume)
            return {"ticket":token}
        if op in ("toggle","activate"):
            name, enabled = data.get("name"), data.get("enabled")
            info=toggle_plan(self.hub,name,enabled,op=="activate")
            token=secrets.token_hex(24)
            self.proposal=(token,time.monotonic(),self.hub.target,op,name,info["signature"],None,enabled)
            return {"ticket":token,"name":info["name"],"enabled":info["enabled"],
                    "before":info["before"],"configPath":info["configPath"]}
        if op=="migrate":
            if data.get("pick"):
                selected=choose_folder(library=True)
                if not selected:
                    return {"cancelled":True}
                destination=Path(selected)
            else:
                destination=self.hub.roots["agents"] if self.hub.independent else self.hub.library
        info=plan(self.hub,op,names,destination)
        token=secrets.token_hex(24)
        self.proposal=(token,time.monotonic(),self.hub.target,op,names,info["signature"],destination)
        return {"ticket":token, "names":info["names"], "counts":info["counts"], "skipped":info["skipped"],
                "destination":str(destination or self.hub.dest),"external":info["external"],
                "agents":info["agents"] is not None,
                "reuse":[n for n,v in (info["agents"] or {}).items() if v[2]],
                "fromPath":str(self.hub.master)}

    def update_action(self, route, data):
        """检查 GitHub 发布并下载校验、替换程序文件；替换成功后由服务重启生效。"""
        if route == "/api/update/check":
            return check_update(VERSION)
        if route == "/api/update/prepare":
            self.update_pending = None
            public, self.update_pending = prepare_update(self.hub.home, VERSION)
            return public
        if route == "/api/update/apply":
            pending, self.update_pending = self.update_pending, None
            latest = self.hub.latest()
            if latest and latest[1]["status"] != "done":
                raise ValueError("请先在操作历史恢复未完成的批次，再更新程序。")
            return apply_update(self.hub.home, BASE, pending, data.get("ticket"), data.get("version"))
        raise ValueError("未知操作。")

    def action(self, route, data):
        """执行已经预览的操作，不接受浏览器提供的文件路径或命令。"""
        if route == "/api/startup":
            return startup_setting(data)
        target=data.get("target","intl") if route in (
            "/api/list","/api/matrix","/api/share","/api/choose","/api/install","/api/plan","/api/execute","/api/targets","/api/ignore") else "intl"
        if target=="auto" and route=="/api/list":
            target="library"
        self.hub=Hub(self.hub.home,target)
        if route.startswith("/api/update/"):
            return self.update_action(route, data)
        if route=="/api/execute":
            proposal,self.proposal=self.proposal,None
            if not proposal or proposal[0]!=data.get("ticket") or time.monotonic()-proposal[1]>900 or proposal[2]!=target:
                raise ValueError("操作预览已失效，请重新确认。")
            if proposal[3]=="matrix":
                return matrix_execute(self.hub,*proposal[4:])
            if proposal[3]=="transfer":
                return transfer(self.hub,*proposal[4:])
            if proposal[3]=="pause":
                return pause_execute(self.hub,*proposal[4:])
            if proposal[3] in ("toggle","activate"):
                return toggle_execute(self.hub,proposal[4],proposal[5],proposal[7],proposal[3]=="activate")
            return execute(self.hub,*proposal[3:])
        if route == "/api/prompts":
            return listing(self.hub)
        if route == "/api/legacy":
            return legacy(self.hub)
        if route == "/api/save-prompts":
            return save_prompts(self.hub, data)
        if route == "/api/matrix":
            return dict(matrix_view(self.hub),revision=self.snapshot()[1])
        if route == "/api/list":
            return self.view()
        if route == "/api/history":
            return {"history": self.history()}
        if route == "/api/undo":
            last = self.hub.latest()
            if not last or last[0].name != data.get("id"):
                raise ValueError("历史已变化，请刷新。")
            self.hub.undo(last[0])
            return {"message": "已回滚该批次。"}
        # 拟用目录只能预览和发起迁移，禁止误把尚在供给技能的国内版当作公共库写入。
        if target=="library" and not self.hub.independent and route!="/api/ignore" and not (route=="/api/plan" and data.get("op") in ("migrate","adopt")):
            raise ValueError("请先启用公共库，再管理公共目录中的技能。")
        scan, revision = self.snapshot()
        if revision != data.get("revision"):
            raise ValueError("技能目录已变化，请刷新清单后重试。")
        if route=="/api/ignore":
            return self.hub.set_ignored(data.get("names"),data.get("ignore"),scan)
        if route=="/api/plan":
            return self.propose(data)
        if route=="/api/targets":
            return {"options":choices(self.hub,data.get("name"))}
        key = data.get("name")
        if key is not None and (not isinstance(key, str) or valid(key) not in scan):
            raise ValueError("请重新选择技能。")
        if route == "/api/choose":
            return self.prepare(key, scan, revision)
        if route == "/api/install":
            if not self.pending:
                raise ValueError("请重新选择技能包。")
            ticket, start, rev, name, folder, files, old, original = self.pending
            self.pending = None
            if ticket != data.get("ticket") or rev != revision or time.monotonic()-start > 900:
                raise ValueError("导入预览已过期，请重新选择技能包。")
            def verify(staged):
                if manifest(staged) != files or (original and manifest(old) != original):
                    raise ValueError("文件已发生变化，已取消替换，请重新预览。")
            self.hub.apply(scan, name, folder, verify_copy=verify)
            return {"message": f"{name} 已整包安装并核验共享关系。"}
        if route == "/api/share" and (key or data.get("all") is True):
            count = self.hub.apply(scan, key)
            return {"message": f"已处理并核验 {count} 个技能。"}
        raise ValueError("未知操作。")


class LocalServer(ThreadingHTTPServer):
    """仅提供固定的静态文件及受会话令牌保护的本机接口。"""
    daemon_threads = False
    allow_reuse_address = False

    def __init__(self, port, hub, preview=False):
        super().__init__((HOST, port), Handler)
        self.host = f"{HOST}:{self.server_port}"
        self.token = secrets.token_hex(32)
        self.guard = threading.Lock()
        self.manager = Manager(hub)
        self.preview = preview
        # 每次启动的公开实例标识只供浏览器判断是否已经切换进程。
        self.instance = secrets.token_hex(12)
        self.closing = False
        self.restart = False


class Handler(BaseHTTPRequestHandler):
    """校验 Host、同源请求及随机令牌，避免其他站点调用写入接口。"""
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def send(self, body, status=200, mime="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        """仅向固定回环主机提供页面和服务识别信息。"""
        if self.headers.get("Host") != self.server.host:
            return self.send({},403)
        if self.path == "/health":
            return self.send({"app":APP_ID,"version":VERSION,"instance":self.server.instance})
        if self.path == "/favicon.ico":
            return self.send(BRAND_PNG, mime="image/png")
        if self.path not in FILES:
            return self.send({},404)
        file, mime = FILES[self.path]
        content = (BASE / file).read_bytes()
        if self.path == "/":
            content = content.replace(b"__SESSION__", self.server.token.encode()).replace(b"__VERSION__", VERSION.encode())
        self.send(content, mime=mime)

    def do_POST(self):
        """限制请求体、跨站访问和并发变更，失败时只返回必要信息。"""
        srv = self.server
        if (self.headers.get("Host") != srv.host or self.headers.get("Origin") != "http://"+srv.host
            or self.headers.get("X-Skill-Hub") != srv.token or self.headers.get_content_type()!="application/json"):
            return self.send({"error":"页面会话无效，请重新加载。"},403)
        try:
            size = int(self.headers.get("Content-Length", "-1"))
            limit = 2 * 1024 * 1024 if self.path == "/api/save-prompts" else 65536
            if not 0 <= size <= limit or self.headers.get("Transfer-Encoding"):
                return self.send({},413)
            data = json.loads(self.rfile.read(size))
            if not isinstance(data,dict):
                return self.send({},400)
            restarting = False
            if not srv.guard.acquire(False):
                return self.send({"error":"有操作正在执行，请稍后重试。"},409)
            try:
                if srv.closing:
                    return self.send({"error":"服务正在退出，请稍后重新打开。"},409)
                if self.path in ("/api/stop","/api/restart"):
                    if self.path == "/api/restart" and srv.preview:
                        return self.send({"error":"只读预览不支持重启。"},403)
                    # 与写入共用互斥锁，退出过程中不允许其他标签页发起新操作。
                    srv.restart = self.path == "/api/restart"
                    srv.closing = True
                    try:
                        self.send({"message":"服务正在重启" if srv.restart else "服务已停止","instance":srv.instance})
                    finally:
                        threading.Thread(target=srv.shutdown, daemon=True).start()
                    return
                if srv.preview and self.path not in ("/api/list","/api/matrix","/api/history","/api/prompts","/api/legacy"):
                    return self.send({"error":"当前为只读预览，请启动本机管理服务。"},403)
                result = srv.manager.action(self.path, data)
                result["preview"] = srv.preview
                if self.path == "/api/update/apply":
                    # 程序文件已替换，发送结果后退出，由 main() 启动新版本进程。
                    srv.restart = True
                    srv.closing = True
                    restarting = True
            finally:
                srv.guard.release()
            if restarting:
                try:
                    self.send(result)
                finally:
                    threading.Thread(target=srv.shutdown, daemon=True).start()
                return
            self.send(result)
        except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
            self.send({"error":str(exc)},400)
        except Exception:
            self.send({"error":"处理失败，请刷新清单并检查操作历史。"},500)


def existing_service(port):
    """复用同版本服务。旧协议或不同版本请求正常退出，繁忙时不打断操作。"""
    def request(path, token=None):
        conn = http.client.HTTPConnection(HOST, port, timeout=3)
        try:
            if token is None:
                conn.request("GET", path)
            else:
                conn.request("POST", path, b"{}", {"Content-Type":"application/json",
                             "Origin":f"http://{HOST}:{port}", "X-Skill-Hub":token})
            response = conn.getresponse()
            if response.status != 200:
                raise ValueError("服务正在处理其他请求或端口被占用。")
            return response.read(65536)
        finally:
            conn.close()
    health = json.loads(request("/health"))
    app, version = health.get("app"), health.get("version")
    if app == APP_ID and version == VERSION:
        return True
    # 旧协议或同协议旧版本（磁盘文件已更新但旧进程仍在运行）都需要交接退出。
    if app != APP_ID and app not in ("skillhub-local-v1","skillhub-local-v2","skillhub-local-v3","skillhub-local-v4","skillhub-local-v5","skillhub-local-v6","skillhub-local-v7","skillhub-local-v8","skillhub-local-v9","skillhub-local-v10","skillhub-local-v11","skillhub-local-v12"):
        raise ValueError("未知本机服务。")
    page = request("/")
    match = re.search(rb'<meta name="session" content="([0-9a-f]{64})">', page)
    if not match or b"<title>Skill Hub" not in page:
        raise ValueError("旧版页面校验失败。")
    request("/api/stop", match[1].decode("ascii"))
    return False


def start_server(port, preview):
    """首次启动绑定本机端口，升级时等待旧监听器正常释放。"""
    hub = Hub()
    try:
        return LocalServer(port, hub, preview)
    except OSError:
        if existing_service(port):
            return None
    for attempt in range(25):
        time.sleep(0.2)
        try:
            return LocalServer(port, Hub(), preview)
        except OSError:
            if attempt == 24:
                raise


def restart_background():
    """旧进程释放监听端口后，用本机解释器重新载入程序，不再打开额外标签页。"""
    subprocess.Popen([sys.executable, "-B", "-X", "utf8", str(BASE / "Skill Hub.pyw"), "--background"],
                     cwd=BASE, creationflags=subprocess.CREATE_NO_WINDOW)


def main():
    """启动本机服务，重复启动时复用已运行的实例。"""
    if "--folder" in sys.argv:
        try:
            select_native()
        except ImportError:
            print("缺少组件 tkinter，无法打开文件夹选择框。请使用包含 Tcl/Tk 的完整版 Python 启动 Skill Hub。", file=sys.stderr)
            raise SystemExit(1)
        return
    if "--check" in sys.argv:
        print("Skills:",len(Manager(Hub(target="library")).view()["rows"]))
        return
    preview = "--preview" in sys.argv
    background = "--background" in sys.argv
    port = PORT+1 if preview else PORT
    url = f"http://{HOST}:{port}/"
    try:
        server = start_server(port, preview)
    except (OSError, ValueError, http.client.HTTPException) as exc:
        if "--login" in sys.argv:
            raise
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, f"启动本机服务失败（端口 {port}）。\n{exc}","Skill Hub",16)
        return
    if server is None:
        if not background:
            webbrowser.open(url)
        return
    with server:
        if not preview and not background:
            webbrowser.open(url)
        server.serve_forever()
    if server.restart:
        restart_background()


if __name__ == "__main__":
    main()

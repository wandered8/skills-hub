"""本地 Skill 主库、国际版目录联接和可恢复的变更记录。"""
import hashlib
import json
import os
import re
import shutil
import stat
import time
import uuid
from storage import read_location, check_library
from contextlib import contextmanager
from pathlib import Path

# 只管理根目录下的单个技能，保留 WorkBuddy 自身的迁移文件。
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}")
TX = re.compile(r"\d{8}-\d{6}-\d{19}-[a-f0-9]{10}")
# 固定客户端及其用户目录，网页只传标识，不接收路径。
CLIENTS = {
    "cn": ("WorkBuddy 国内版", ".workbuddy", "app/app-config.json"),
    "intl": ("WorkBuddy 国际版", ".workbuddy-ai", "app/app-config.json"),
    "opencode": ("OpenCode", ".config/opencode", "AGENTS.md"),
    "dsh": ("DeepSeek Harness", ".dsh", "AGENTS.md"),
    "agy": ("Antigravity", ".gemini/config", "GEMINI.md"),
    "codex": ("Codex", ".codex", "AGENTS.md"),
    "claude": ("Claude Code", ".claude", "CLAUDE.md"),
}


def safe_path(home, path):
    """限定在个人目录内，禁止通过上层目录联接或硬链接写入其他应用。"""
    current = home
    for part in path.relative_to(home).parts:
        current /= part
        if identity(current) and (linked(current) or (current.is_file() and current.stat().st_nlink != 1)):
            raise ValueError(f"拒绝操作重定向或多重链接路径：{current}")


def client_ready(home, key):
    """判断客户端技能目录是否已初始化，仅用于动态展示可处理的平台，不创建目录。"""
    if key not in CLIENTS:
        raise ValueError("不支持的客户端。")
    root = home / CLIENTS[key][1] / "skills"
    try:
        safe_path(home, root)
        return root.is_dir()
    except (ValueError, OSError):
        return False


def valid(name):
    """阻止路径穿越、保留设备名及不明确的 Windows 文件名。"""
    if not NAME.fullmatch(name) or name.endswith(".") or os.path.isreserved(name):
        raise ValueError(f"不支持的技能目录名：{name}")
    return name


def linked(p):
    """识别目录联接和其他重解析点，禁止将其当作普通目录递归处理。"""
    return bool(p.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def identity(p):
    """用目录自身的文件编号识别并发替换，避免跟随联接修改外部源。"""
    try:
        s = p.lstat()
    except FileNotFoundError:
        return None
    if not s.st_ino:
        raise OSError(f"无法识别目录：{p}")
    return [s.st_dev, s.st_ino]


def skill_name(folder):
    """从技能说明的 YAML 头读取名称，拒绝无效或缺失的入口。"""
    file = folder / "SKILL.md"
    if not file.is_file() or linked(file) or file.stat().st_size > 8 * 1024 ** 2:
        raise ValueError(f"找不到有效的 SKILL.md：{folder}")
    text = file.read_text(encoding="utf-8-sig")
    parts = re.split(r"(?m)^---[ \t]*$", text, maxsplit=2)
    if len(parts) != 3 or parts[0].strip():
        raise ValueError(f"SKILL.md 缺少 YAML 头：{folder.name}")
    names = re.findall(r"""(?m)^name:[ \t]*['"]?([A-Za-z0-9_.-]+)['"]?[ \t]*(?:#.*)?$""", parts[1])
    if len(names) != 1:
        raise ValueError(f"请在 SKILL.md 头部填写唯一的 name：{folder.name}")
    return valid(names[0])


def make_link(target, link):
    """用 Windows 目录联接实现共享，创建失败时仅清理本次产生的空目录。"""
    import _winapi
    if identity(link) is not None:
        raise FileExistsError(link)
    try:
        _winapi.CreateJunction(str(target), str(link))
    except OSError:
        if identity(link) and not linked(link):
            try:
                link.rmdir()
            except OSError:
                pass
        raise


def points_to(link, target):
    """比较联接的直接目标，避免钉钉等二级联接绕过主库。"""
    if not link.is_junction():
        return False
    raw = os.readlink(link).removeprefix("\\\\?\\").removeprefix("\\??\\")
    return Path(raw) == target


def stage_share(target, new):
    """在历史目录预建联接并校验真实文件，权限不足时保留接收端原状。"""
    make_link(target, new)
    if not points_to(new, target) or not (new / "SKILL.md").samefile(target / "SKILL.md"):
        raise RuntimeError(f"链接验证失败：{target.name}")


def long_path(path):
    """在 Windows 长路径策略关闭时，仍能处理历史批次中的深层资源文件。"""
    absolute = str(path.absolute())
    if absolute.startswith("\\\\"):
        return path
    return Path("\\\\?\\" + absolute)


def manifest(root):
    """逐文件计算摘要，预览整包差异，并在正式替换前核对暂存内容。"""
    root = long_path(root)
    result = {}
    def fail(exc):
        raise exc
    for parent, dirs, files in os.walk(root, onerror=fail):
        for name in dirs + files:
            file = Path(parent) / name
            if linked(file):
                raise ValueError(f"技能内部存在链接，无法安全比较：{file.name}")
        for name in files:
            file = Path(parent) / name
            with file.open("rb") as f:
                result[file.relative_to(root).as_posix()] = hashlib.file_digest(f, "sha256").hexdigest()
    return result


def copy_skill(src, dest):
    """导入完整技能包，不跟随包内链接，也不执行技能脚本。"""
    def check(folder, names):
        for name in names:
            p = Path(folder) / name
            if linked(p):
                raise ValueError(f"导入包包含链接，请先改为普通文件：{p}")
        return []
    shutil.copytree(long_path(src), long_path(dest), ignore=check)
    if skill_name(src) != skill_name(dest):
        raise RuntimeError("导入期间技能名称发生变化。")


class Hub:
    """统一管理独立主库和各客户端分发目录，迁移前兼容国内版源目录。"""
    def __init__(self, home=None, target="intl"):
        self.home = home = Path(home or Path.home()).absolute()
        if not isinstance(target, str) or target not in (*CLIENTS, "library"):
            raise ValueError("不支持的分发目标。")
        self.target = target
        # 主库和接收端，均不包含应用内置技能和插件目录。
        self.roots = {k: home / cfg[1] / "skills" for k, cfg in CLIENTS.items()}
        self.cn, self.intl = self.roots["cn"], self.roots["intl"]
        # 独立库和历史目录位于同一卷，切换目录时无需跨盘搬运。
        self.store = home / "AppData" / "Local" / "SkillHub"
        self.library, self.independent = read_location(home,self.store,self.roots)
        self.history = self.store / "history"
        self.previous_history = self.intl.parent / "skill-hub-history"
        self.roots.update(library=self.library, store=self.store)
        self.dest = self.roots[target]
        # 忽略规则跟随客户端，换盘、启用或回滚公共库时仍可恢复比对。
        self.ignore_file = self.store / "ignored.json"
        self.ignored = self.read_ignored()

    def read_ignored(self):
        """读取各端独立的忽略清单，遇到无效配置时停止，防止对齐误覆盖。"""
        safe_path(self.home, self.ignore_file)
        if not identity(self.ignore_file):
            return {}
        data = json.loads(self.ignore_file.read_text(encoding="utf8"))
        if not isinstance(data, dict):
            raise ValueError("忽略清单格式异常，请检查 ignored.json。")
        for key, names in data.items():
            if key not in CLIENTS or not isinstance(names, list) or any(
                    not isinstance(name, str) or not valid(name) for name in names):
                raise ValueError("忽略清单含无效客户端或技能名。")
        return data

    @property
    def comparison_client(self):
        """启用前公共库预览沿用国内版规则，已启用的公共库本身没有忽略项。"""
        if self.target == "library":
            return None if self.independent else "cn"
        return self.target

    def skips(self, client, name):
        """按 Windows 文件名规则匹配指定客户端，不影响其他客户端的同名技能。"""
        return any(n.casefold() == name.casefold() for n in self.ignored.get(client, ()))

    def set_ignored(self, names, ignore, scan):
        """在写锁内原子更新当前客户端规则，只修改偏好，不移动技能和联接。"""
        key = self.comparison_client
        if (not key or not isinstance(ignore, bool) or not isinstance(names, list) or not names
                or any(not isinstance(n, str) or not valid(n) for n in names)):
            raise ValueError("请选择当前客户端要忽略或恢复的技能。")
        current = set(self.ignored.get(key, []))
        selected = set(names)
        if ignore:
            if any(n not in scan or scan[n] == "仅拟用目录" for n in selected):
                raise ValueError("只能忽略当前比对清单中的技能。")
            current.update(selected)
        elif selected <= current:
            current.difference_update(selected)
        else:
            raise ValueError("忽略清单发生变化，请刷新。")
        data = dict(self.ignored)
        data[key] = sorted(current)
        with self.lock():
            temp = self.store / ("ignored-" + uuid.uuid4().hex + ".tmp")
            with temp.open("x", encoding="utf8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            temp.replace(self.ignore_file)
            self.ignored = data
        return {"message":CLIENTS[key][0]+(" 已忽略 " if ignore else " 已恢复比对 ")+str(len(selected))+" 项。"}

    @property
    def master(self):
        """迁移成功后更新与分发均从独立库取源。"""
        return self.library if self.independent else self.cn

    @property
    def source_view(self):
        """国内版在迁移前以源目录视图展示，禁止对自身创建联接。"""
        return self.dest == self.master


    def batch(self):
        """创建技能和提示词共用的、按时间排序的本地恢复目录。"""
        folder = self.history / (time.strftime("%Y%m%d-%H%M%S-") + str(time.time_ns()) + "-" + uuid.uuid4().hex[:10])
        folder.mkdir()
        return folder

    def check_roots(self):
        """仅对已存在且彼此独立的普通目录进行分发。"""
        safe_path(self.home, self.history)
        if not self.independent and self.target == "library":
            raise ValueError("请先启用公共技能目录。")
        for root in (self.master, self.dest):
            if root==self.library:
                check_library(self.home,root,self.roots)
            else:
                safe_path(self.home, root)
            if not root.is_dir():
                raise RuntimeError(f"请确认该目录存在且未被整体重定向：{root}")
        if not self.source_view and self.master.samefile(self.dest):
            raise RuntimeError("客户端与主库不能指向相同的目录。")

    def scan(self):
        """生成只读预览，跳过无关目录，标记有冲突的同名目录。"""
        self.check_roots()
        sets = []
        master = self.master
        for root in ([master] if self.source_view else [master, self.dest]):
            names = set()
            for p in root.iterdir():
                if self.skips(self.target, p.name):
                    continue
                if p.name.startswith(".") or not p.is_dir() or not (p / "SKILL.md").is_file():
                    continue
                valid(p.name)
                if root == master:
                    if master == self.library and linked(p):
                        raise ValueError(f"独立库不接受外部联接：{p.name}")
                    if skill_name(p) != p.name:
                        raise ValueError(f"主库目录名与技能 name 不一致：{p.name}")
                    resolved = p.resolve(strict=True)
                    if (not self.source_view and resolved.is_relative_to(self.dest)) or resolved.is_relative_to(self.history):
                        raise ValueError(f"发现循环引用风险：{p.name}")
                names.add(p.name)
            sets.append(names)
        cn, intl = sets[0], sets[-1]
        result = {}
        for name in sorted(cn | intl):
            src, dst = master / name, self.dest / name
            if self.source_view:
                state = "已共享" if self.consumers(name, master) else ("待分发" if self.independent else "本端独有")
            elif name not in cn:
                state = "仅国际版" if self.target == "intl" and master == self.cn else "本端独有"
            elif name not in intl:
                if identity(dst):
                    raise RuntimeError(f"同名位置被非技能文件或损坏的链接占用：{dst}")
                state = "待分发"
            elif points_to(dst, src):
                state = "已共享"
            else:
                state = "待替换"
            result[name] = state
        if len(result) != len({x.lower() for x in result}):
            raise ValueError("检测到仅大小写不同的目录，已停止。")
        return result

    def consumers(self, name, master):
        """列出直接联接此主库条目的受管客户端，保留独立同名副本。"""
        valid(name)
        return [key for key in CLIENTS if self.roots[key] != master
                and points_to(self.roots[key] / name, master / name)]

    def records(self):
        """按时间倒序读取批次记录，供历史页与回滚逻辑共用。"""
        folders = []
        for root in (self.history, self.previous_history):
            if identity(root):
                safe_path(self.home, root)
                folders.extend(root.iterdir())
        for folder in sorted(folders, key=lambda f:f.name, reverse=True):
            if not TX.fullmatch(folder.name) or linked(folder):
                continue
            file = folder / "record.json"
            if file.is_file() and not linked(file):
                yield folder, json.loads(file.read_text(encoding="utf8"))

    def latest(self):
        """仅撤销最近一个未回滚的批次。"""
        return next(((path, data) for path, data in self.records() if data["status"] != "undone"), None)

    @contextmanager
    def lock(self):
        """串行化多个窗口发起的写操作，进程退出时由系统释放锁。"""
        import msvcrt
        safe_path(self.home, self.history)
        self.history.mkdir(parents=True, exist_ok=True)
        safe_path(self.home, self.history / "hub.lock")
        with (self.history / "hub.lock").open("a+b") as lock:
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise RuntimeError("另一个管理窗口正在操作，请稍后重试。") from exc
            try:
                if read_location(self.home,self.store,self.roots) != (self.library,self.independent):
                    raise RuntimeError("公共库位置已改变，请刷新。")
                if self.read_ignored() != self.ignored:
                    raise RuntimeError("忽略清单已改变，请刷新。")
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)

    @staticmethod
    def save(folder, data):
        """每次移动前原子写入恢复记录，支持中断后继续回滚。"""
        temp = folder / "record.tmp"
        with temp.open("w", encoding="utf8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        temp.replace(folder / "record.json")

    def paths(self, folder, item):
        """从受限的技能名和目标类别构造活动、备份及暂存路径。"""
        key, name = item["root"], valid(item["name"])
        if key not in self.roots or (key=="store" and name!="active"):
            raise ValueError("历史记录中的客户端已失效。")
        if key == "library":
            # 主库可能与客户端不在同一卷，主库整包的暂存和归档都留在主库所在盘。
            if not self.independent or not TX.fullmatch(folder.name):
                raise ValueError("主库未绑定或批次异常。")
            check_library(self.home,self.library,self.roots)
            folder = self.library / ".skillhub" / folder.name
            safe_path(self.library,folder)
        else:
            safe_path(self.home, self.roots[key])
        active = self.roots[key] / name
        return active, folder / ("old-" + key) / name, folder / ("new-" + key) / name

    def restore(self, folder, data):
        """逆序撤销已应用的步骤，保留被撤回的版本，拒绝覆盖外部更换的目录。"""
        steps = []
        for item in reversed(data["items"]):
            active, old, new = self.paths(folder, item)
            for parent in (old.parent, new.parent):
                if linked(parent):
                    raise RuntimeError(f"历史目录异常：{parent}")
            live, prior, staged = identity(active), identity(old), identity(new)
            before, after = item["before"], item["after"]
            if live == before and prior is None and staged == after:
                continue
            if prior != before or not ((live == after and staged is None) or
                                       (live is None and staged == after)):
                raise RuntimeError(f"目录已被外部更换，请先检查：{active}")
            steps.append((active, old, new, live, prior))
        data["status"] = "restoring"
        self.save(folder, data)
        for active, old, new, live, prior in steps:
            if live:
                active.rename(new)
            if prior:
                old.rename(active)
        data["status"] = "undone"
        self.save(folder, data)

    def undo(self, expected):
        """仅回滚用户刚确认的最新批次，避免撤销错位。"""
        with self.lock():
            latest = self.latest()
            if not latest or latest[0] != expected:
                raise RuntimeError("历史记录已变化，请刷新。")
            if latest[1].get("library") and Path(latest[1]["library"]) != self.library:
                raise RuntimeError("当前公共库与该批次不一致，拒绝恢复。")
            if latest[1].get("kind") == "prompt":
                from prompts import restore_prompts
                restore_prompts(self, *latest)
            else:
                self.restore(*latest)

    def apply(self, preview, selected=None, source=None, verify_copy=None):
        """按预览执行完整接入、单项分发或文件夹导入，失败时自动恢复。"""
        with self.lock():
            latest = self.latest()
            if latest and latest[1]["status"] != "done":
                raise RuntimeError("上次操作未完成，请先点击回滚。")
            current = self.scan()
            master = self.master
            if current != preview:
                raise RuntimeError("技能清单已变化，请刷新后重新确认。")
            if self.source_view and not source:
                raise ValueError("请切换到具体客户端再分发。")
            if not any(v not in ("仅国际版", "本端独有") for v in current.values()) and not source:
                raise RuntimeError("主库为空，不执行分发。")
            jobs = []
            if source:
                source = Path(source).resolve(strict=True)
                if any(h.is_relative_to(source) or source.is_relative_to(h) for h in (self.history,self.previous_history,self.library/".skillhub")):
                    raise ValueError("不能从历史目录或其上级目录导入。")
                if skill_name(source) != selected:
                    raise ValueError("所选文件夹中的技能名称与目标不符。")
                if not self.independent and self.skips("cn",selected):
                    raise ValueError("国内版主库已忽略此技能，请先恢复比对。")
                if not self.source_view and identity(master / selected) and current.get(selected) in (None, "仅国际版", "本端独有"):
                    raise ValueError("主库同名位置已被占用。")
                jobs.append(("library" if master==self.library else "cn", selected, "copy"))
            if selected is not None:
                valid(selected)
                if self.skips(self.target, selected):
                    raise ValueError("本端已忽略此技能，请先恢复比对。")
                if not source and selected not in current:
                    raise ValueError("未找到所选技能。")
            for name in ([selected] if selected else current):
                state = current.get(name)
                if state == "本端独有" and not source:
                    continue
                if not self.source_view and state != "已共享":
                    if not state and identity(self.dest / name):
                        raise ValueError("目标同名位置已被占用。")
                    action = "archive" if state == "仅国际版" and not source else "link"
                    jobs.append((self.target, name, action))
            if not jobs:
                return 0
            title = ("导入更新 " if source else "单项处理 ") + selected if selected else "全量分发"
            title = ("独立主库" if self.target=="library" else CLIENTS[self.target][0]) + " · " + title
            folder = self.batch()
            for key in {job[0] for job in jobs}:
                for prefix in ("new-", "old-"):
                    parent = self.paths(folder,{"root":key,"name":"check"})[1 if prefix=="old-" else 2].parent
                    parent.mkdir(parents=True)
            data = {"title": title, "status": "pending", "items": []}
            if self.independent:
                data["library"] = str(self.library)
            self.save(folder, data)
            try:
                # 首次整批对齐前，先验证全部联接，失败时不会动任何已安装技能。
                if not source:
                    for key, name, action in jobs:
                        if action == "link":
                            stage_share(master / name, folder / ("new-" + key) / name)
                for key, name, action in jobs:
                    item = {"root": key, "name": name}
                    active, old, new = self.paths(folder, item)
                    before = identity(active)
                    if before and not (active / "SKILL.md").is_file():
                        raise ValueError(f"目标已变化：{active}")
                    if action == "copy":
                        copy_skill(source, new)
                        if verify_copy:
                            verify_copy(new)
                    elif action == "link" and source:
                        stage_share(master / name, new)
                    item.update(before=before, after=identity(new))
                    data["items"].append(item)
                    self.save(folder, data)
                    if identity(active) != before:
                        raise RuntimeError(f"操作期间目录发生变化：{name}")
                    if before:
                        active.rename(old)
                    if item["after"]:
                        new.rename(active)
                result = self.scan()
                for key, name, action in jobs:
                    if self.source_view:
                        if name not in result or skill_name(master / name) != name:
                            raise RuntimeError(f"主库核验失败：{name}")
                    elif action == "archive":
                        if name in result:
                            raise RuntimeError(f"归档验证失败：{name}")
                    elif result.get(name) != "已共享" or not (master / name / "SKILL.md").samefile(self.dest / name / "SKILL.md"):
                        raise RuntimeError(f"共享验证失败：{name}")
                data["status"] = "done"
                self.save(folder, data)
                return len({name for _, name, _ in jobs})
            except Exception:
                self.restore(folder, data)
                raise

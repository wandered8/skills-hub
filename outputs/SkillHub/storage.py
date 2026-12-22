"""公共技能目录的本地路径校验、跨盘复制和完整性核对。"""
import ctypes
import os
import secrets
from pathlib import Path


def default_library(home):
    """新用户从个人目录开始，已启用的公共库仍以 location.txt 的记录为准。"""
    return home / ".agents" / "skills"


def check_library(home, path, roots):
    """限定本地普通目录，避免将系统、工具或其上级目录用作公共库；允许已受管客户端的技能目录作为主库。"""
    from hub import CLIENTS, safe_path
    if not path.is_absolute() or len(path.drive)!=2 or ".." in path.parts or path.parent==path:
        raise ValueError("请选择本机磁盘下的独立文件夹。")
    if ctypes.windll.kernel32.GetDriveTypeW(path.anchor) != 3:
        raise ValueError("请选择本机固定磁盘上的文件夹。")
    safe_path(Path(path.anchor), path)
    if path.exists() and not path.is_dir():
        raise ValueError("公共库位置已被同名文件占用。")
    # 设为客户端主库后，公共库位置就是该客户端的技能目录，不再与客户端目录互斥。
    if path != home/".agents"/"skills" and path not in {root for key, root in roots.items() if key in CLIENTS}:
        blocked = [root.parent for key,root in roots.items() if key not in ("store","library")]
        blocked += [home/".codex", home/".agents", home/".cc-switch",home/"AppData/Local/SkillHub",
                    home/".opencode",home/".claude",Path(__file__).resolve().parent]
        blocked += [Path(os.environ[k]) for k in ("SystemRoot","ProgramFiles","ProgramFiles(x86)") if k in os.environ]
        if any(path.is_relative_to(p) or p.is_relative_to(path) for p in blocked):
            raise ValueError("请使用独立文件夹，避免与客户端、系统或应用目录交叉。")
    return path


def read_location(home,store,roots):
    """从已提交的目录设置加载主库。已绑定的盘符离线时禁止退回旧主库。"""
    from hub import safe_path, identity
    active = store/"active"
    file = active/"location.txt"
    safe_path(home,file)
    if not identity(active):
        return default_library(home),False
    path = check_library(home,Path(file.read_text(encoding="utf8")),roots)
    return path,True


def check_destination(root, names, skipped=()):
    """只接受同名普通包。忽略项保留现有副本，仍核对目录和入口的安全性。"""
    from hub import linked, skill_name
    if not root.exists():
        return
    allowed=set(names).union(skipped)
    for p in root.iterdir():
        if p.name in (".skillhub","desktop.ini") and not linked(p):
            continue
        if p.name not in allowed or linked(p) or not p.is_dir():
            raise ValueError(f"目标目录含无关项目或链接：{p.name}。请使用空文件夹。")
        if p.name in skipped and skill_name(p)!=p.name:
            raise ValueError(f"拟用目录中的忽略项入口无效：{p.name}。请核对后重试。")


def seed_library(src, dest, names, report=None, skipped=()):
    """逐包复制、比较所有文件的 SHA-256，核验后只发布新目录。中断后可继续。"""
    from hub import copy_skill, manifest, identity, skill_name, safe_path
    check_destination(dest,names,skipped)
    dest.mkdir(parents=True,exist_ok=True)
    count=0
    for i,name in enumerate(names):
        original=(src/name).resolve(strict=True)
        if original.is_relative_to(dest) or dest.is_relative_to(original):
            raise ValueError(f"检测到源和目标目录嵌套：{name}")
        if skill_name(original)!=name:
            raise ValueError(f"技能名与目录不一致：{name}")
        target=dest/name
        safe_path(dest,target)
        exists=identity(target) is not None
        # 暂存区避开活动技能列表，意外中断后可重新执行，不会覆盖不完整的包。
        candidate=target if exists else dest/".skillhub"/("pending-"+secrets.token_hex(6))
        if not exists:
            safe_path(dest,candidate.parent)
            candidate.parent.mkdir(exist_ok=True)
            copy_skill(original,candidate)
        source_files=manifest(original)
        if source_files!=manifest(candidate):
            raise ValueError(f"目标包与源内容不一致，未覆盖：{name}。请核对差异或改选空目录。首次启用时也可在国内版忽略此项。")
        if not exists:
            candidate.rename(target)
        count+=len(source_files)
        if report:
            report(i+1,len(names),name)
    return count

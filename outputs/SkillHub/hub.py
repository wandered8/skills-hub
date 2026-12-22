"""本地 Skill 主库、国际版目录联接和可恢复的变更记录。"""
import hashlib
import json
import os
import re
import shutil
import stat
import time
import tomllib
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


# 这些客户端原生扫描用户级公共目录，无需再次联接。
NATIVE_CLIENTS = frozenset(("codex", "agy", "opencode", "dsh"))


def safe_path(home, path):
    """限定在个人目录内，禁止通过上层目录联接或硬链接写入其他应用。"""
    current = home
    for part in path.relative_to(home).parts:
        current /= part
        if identity(current) and (linked(current) or (current.is_file() and current.stat().st_nlink != 1)):
            raise ValueError(f"拒绝操作重定向或多重链接路径：{current}")


# 支持独立启用配置的客户端：WorkBuddy 写入 settings.json 的 skillOverrides，Codex 写入 config.toml 的 [[skills.config]]。
CONFIG_CLIENTS = ("cn", "intl", "codex")
# WorkBuddy 将技能关闭自动调用/停用时写入的覆盖值。
WORKBUDDY_DISABLED = ("user-invocable-only", "off", "name-only")
CODEX_HEADER = re.compile(r"^\s*\[\[\s*skills\.config\s*\]\]\s*(?:#.*)?$")
CODEX_TABLE = re.compile(r"^\s*\[")


def workbuddy_settings_path(home, key):
    """定位 WorkBuddy 国内版或国际版的用户 settings.json，并校验路径安全。"""
    directory = ".workbuddy-ai" if key == "intl" else ".workbuddy"
    path = home / directory / "settings.json"
    safe_path(home, path)
    return path


def codex_config_path(home):
    """定位 Codex 用户配置文件 config.toml。"""
    path = home / ".codex" / "config.toml"
    safe_path(home, path)
    return path


def normalize_skill_path(value):
    """按 Windows 规则归一化配置中的技能入口路径，兼容扩展路径前缀与大小写。"""
    text = str(value).strip()
    if text.startswith("\\\\?\\"):
        text = text[4:]
    return os.path.normcase(os.path.normpath(text))


def codex_skill_path(home, name):
    """返回 Codex 配置中该技能对应的 SKILL.md 入口路径。"""
    local = home / ".codex" / "skills" / name / "SKILL.md"
    shared = home / ".agents" / "skills" / name / "SKILL.md"
    return shared if not local.is_file() and shared.is_file() else local


def codex_skill_key(home, name):
    """返回归一化后的 Codex 技能入口键，用于匹配 [[skills.config]]。"""
    return normalize_skill_path(codex_skill_path(home, name))


def read_settings_json(path):
    """读取 JSON 配置并保留原始字节用于写前并发校验。"""
    if not identity(path):
        return None, {}
    raw = path.read_bytes()
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError(f"设置文件格式异常：{path.name}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"设置文件格式异常：{path.name}")
    return raw, data


def workbuddy_overrides(home, key):
    """读取 WorkBuddy settings.json 中的 skillOverrides 字符串映射。"""
    path = workbuddy_settings_path(home, key)
    _, data = read_settings_json(path)
    overrides = data.get("skillOverrides")
    if overrides is None:
        return {}
    if not isinstance(overrides, dict):
        raise ValueError("WorkBuddy skillOverrides 配置格式异常。")
    return {name: value for name, value in overrides.items()
            if isinstance(name, str) and isinstance(value, str)}


def codex_blocks(lines):
    """按行定位 [[skills.config]] 块及其 path、enabled 位置，保留其他配置原样。"""
    blocks = []
    index = 0
    while index < len(lines):
        if CODEX_HEADER.match(lines[index].rstrip("\r\n")):
            start = index
            index += 1
            path_value = None
            path_line = None
            enabled = True
            enabled_line = None
            while index < len(lines) and not CODEX_TABLE.match(lines[index].rstrip("\r\n")):
                body = lines[index].rstrip("\r\n")
                if path_line is None:
                    match = re.match(r"""^\s*path\s*=\s*('(?:[^']*)'|"(?:[^"\\]|\\.)*")\s*(?:#.*)?$""", body)
                    if match:
                        try:
                            path_value = tomllib.loads("v = " + match.group(1))["v"]
                        except (tomllib.TOMLDecodeError, KeyError):
                            path_value = None
                        path_line = index
                if enabled_line is None:
                    match = re.match(r"^\s*enabled\s*=\s*(true|false)\s*(?:#.*)?$", body)
                    if match:
                        enabled = match.group(1) == "true"
                        enabled_line = index
                index += 1
            blocks.append(dict(start=start, end=index, path=path_value, path_line=path_line,
                               enabled=enabled, enabled_line=enabled_line))
        else:
            index += 1
    return blocks


def codex_skill_entries(home):
    """读取 Codex config.toml 中 [[skills.config]] 的启用状态，未登记视为启用。"""
    path = codex_config_path(home)
    if not identity(path):
        return {}
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ValueError("Codex config.toml 格式异常，无法读取技能启用状态。") from exc
    skills = data.get("skills")
    if skills is None:
        return {}
    if not isinstance(skills, dict):
        raise ValueError("Codex skills 配置格式异常。")
    config = skills.get("config")
    if config is None:
        return {}
    if not isinstance(config, list):
        raise ValueError("Codex skills.config 配置格式异常。")
    result = {}
    for item in config:
        if not isinstance(item, dict):
            continue
        path_value = item.get("path")
        if not isinstance(path_value, str) or not path_value.strip():
            continue
        result[normalize_skill_path(path_value)] = item.get("enabled") is not False
    return result


def toml_string(value):
    """生成 TOML 字符串，普通 Windows 路径沿用 Codex 的单引号字面量写法。"""
    if "'" not in value and "\n" not in value and "\r" not in value:
        return "'" + value + "'"
    return json.dumps(value, ensure_ascii=False)


def write_config(path, home, original, content):
    """同目录临时文件原子写入客户端配置，写入前核对内容未被外部修改。"""
    tmp = path.with_name(".skill-hub-" + uuid.uuid4().hex + ".tmp")
    try:
        safe_path(home, tmp)
        with tmp.open("xb") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        safe_path(home, path)
        if original is None:
            if identity(path) is not None:
                raise ValueError("配置文件已变化，请刷新后重试。")
            tmp.rename(path)
        else:
            if path.read_bytes() != original:
                raise ValueError("配置文件已被外部程序修改，请退出客户端后重试。")
            tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def enable_map(home, key, names):
    """一次读取客户端配置，返回各技能是否启用；不支持独立开关的客户端按目录存在视为启用。"""
    names = list(names)
    if key in ("cn", "intl"):
        overrides = workbuddy_overrides(home, key)
        return {name: overrides.get(name) not in WORKBUDDY_DISABLED for name in names}
    if key == "codex":
        entries = codex_skill_entries(home)
        return {name: entries.get(codex_skill_key(home, name), True) for name in names}
    return {name: True for name in names}


def read_skill_enabled(home, key, name):
    """读取单个技能在客户端配置中的启用状态，不检查技能目录是否存在。"""
    if key in ("cn", "intl"):
        return workbuddy_overrides(home, key).get(name) not in WORKBUDDY_DISABLED
    if key == "codex":
        return codex_skill_entries(home).get(codex_skill_key(home, name), True)
    raise ValueError("当前客户端没有独立的技能启用配置。")


def workbuddy_override_value(home, key, name):
    """返回 WorkBuddy skillOverrides 中该技能的原始覆盖值，未设置时为 None。"""
    return workbuddy_overrides(home, key).get(name)


def set_workbuddy_value(home, key, name, value):
    """按原始覆盖值写回 WorkBuddy skillOverrides；None 表示移除覆盖项。"""
    path = workbuddy_settings_path(home, key)
    raw, data = read_settings_json(path)
    if raw is None:
        if value is None:
            return False
        data = {}
        overrides = {}
    else:
        overrides = data.get("skillOverrides")
        if overrides is None:
            overrides = {}
        if not isinstance(overrides, dict):
            raise ValueError("WorkBuddy skillOverrides 配置格式异常。")
    if overrides.get(name) == value and (name in overrides) == (value is not None):
        return False
    if value is None:
        overrides.pop(name, None)
    else:
        overrides[name] = value
    if overrides:
        data["skillOverrides"] = overrides
    else:
        data.pop("skillOverrides", None)
    content = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if raw and raw.startswith(b"\xef\xbb\xbf"):
        content = b"\xef\xbb\xbf" + content
    write_config(path, home, raw, content)
    return True


def set_workbuddy_enabled(home, key, name, enabled):
    """写入 WorkBuddy skillOverrides：停用写入 user-invocable-only，启用移除覆盖项。"""
    before_value = workbuddy_override_value(home, key, name)
    before = before_value not in WORKBUDDY_DISABLED
    if before == enabled:
        path = workbuddy_settings_path(home, key)
        return False, before, "~/" + path.relative_to(home).as_posix()
    set_workbuddy_value(home, key, name, None if enabled else "user-invocable-only")
    path = workbuddy_settings_path(home, key)
    return True, before, "~/" + path.relative_to(home).as_posix()


def set_codex_enabled(home, name, enabled):
    """更新 Codex config.toml 中该技能的 enabled 值；停用缺项时追加配置块。"""
    path = codex_config_path(home)
    display = "~/.codex/config.toml"
    raw = path.read_bytes() if identity(path) else None
    text = raw.decode("utf-8-sig") if raw is not None else ""
    lines = text.splitlines(keepends=True)
    target = codex_skill_key(home, name)
    block = next((item for item in codex_blocks(lines)
                  if item["path"] is not None and normalize_skill_path(item["path"]) == target), None)
    before = block["enabled"] if block else True
    if before == enabled:
        return False, before, display
    if block is None:
        entry = "[[skills.config]]\npath = " + toml_string(str(codex_skill_path(home, name))) + "\nenabled = false\n"
        if text and not text.endswith("\n"):
            text += "\n"
        if text:
            text += "\n"
        text += entry
    else:
        index = block["enabled_line"]
        if index is not None:
            line = lines[index]
            newline = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
            body = line[:-len(newline)] if newline else line
            match = re.match(r"^(\s*enabled\s*=\s*)(true|false)(\s*(?:#.*)?)$", body)
            value = "true" if enabled else "false"
            body = match.group(1) + value + match.group(3) if match else re.match(r"^\s*", body).group(0) + "enabled = " + value
            lines[index] = body + newline
        else:
            insert_at = block["path_line"] + 1 if block["path_line"] is not None else block["end"]
            lines.insert(insert_at, "enabled = " + ("true" if enabled else "false") + "\n")
        text = "".join(lines)
    try:
        parsed = tomllib.loads(text)
        skills = parsed.get("skills") if isinstance(parsed, dict) else None
        entries = skills.get("config") if isinstance(skills, dict) else None
        matched = any(isinstance(item, dict) and isinstance(item.get("path"), str)
                      and normalize_skill_path(item["path"]) == target
                      and (item.get("enabled") is not False) == enabled
                      for item in (entries if isinstance(entries, list) else []))
    except (tomllib.TOMLDecodeError, KeyError):
        matched = False
    if not matched:
        raise RuntimeError("Codex 配置更新校验失败，未写入。")
    content = text.encode("utf-8")
    if raw and raw.startswith(b"\xef\xbb\xbf"):
        content = b"\xef\xbb\xbf" + content
    write_config(path, home, raw, content)
    return True, before, display


def set_skill_enabled(home, key, name, enabled):
    """按客户端类型写入启用配置，返回是否变化、变更前状态与配置展示路径。"""
    if key in ("cn", "intl"):
        return set_workbuddy_enabled(home, key, name, enabled)
    if key == "codex":
        return set_codex_enabled(home, name, enabled)
    raise ValueError("当前客户端没有独立的技能启用配置。")


def toggle_plan(hub, name, enabled, distribute=False):
    """生成启用/停用预览：未安装时仅显式分发并启用可创建联接，返回配置路径与签名。"""
    if hub.target not in CONFIG_CLIENTS:
        raise ValueError("当前客户端没有独立的技能启用配置。")
    if not isinstance(name, str) or not isinstance(enabled, bool):
        raise ValueError("请选择要启用或停用的技能。")
    valid(name)
    scan = hub.scan()
    if name not in scan:
        raise ValueError("未找到所选技能。")
    missing = scan[name] != "原生共享" and not (hub.dest / name / "SKILL.md").is_file()
    if distribute and (not enabled or not missing or scan[name]!="待分发" or hub.source_view or identity(hub.dest/name)):
        raise ValueError("分发范围变化，请重新确认。")
    if missing and not distribute:
        raise ValueError("该技能尚未分发到当前客户端，请先分发后再启用。")
    before = read_skill_enabled(hub.home, hub.target, name)
    if before == enabled and not distribute:
        raise ValueError("技能启用状态没有变化，请刷新。")
    before_value = workbuddy_override_value(hub.home, hub.target, name) if hub.target in ("cn", "intl") else None
    path = codex_config_path(hub.home) if hub.target == "codex" else workbuddy_settings_path(hub.home, hub.target)
    raw = path.read_bytes() if identity(path) else None
    signature = hashlib.sha256(json.dumps(
        [hub.target, name, enabled, before, distribute, str(hub.master), package_stamp(hub.master/name) if distribute else identity(hub.master/name), identity(hub.dest/name), hashlib.sha256(raw).hexdigest() if raw is not None else None]
    ).encode()).hexdigest()
    return {"signature": signature, "name": name, "enabled": enabled, "before": before,
            "beforeValue": before_value, "configPath": "~/" + path.relative_to(hub.home).as_posix()}


def toggle_execute(hub, name, signature, enabled, distribute=False):
    """需要时先建立联接，再切换配置，两步共用同一份恢复记录。"""
    from library import prepare_item, publish
    with hub.lock():
        latest = hub.latest()
        if latest and latest[1]["status"] != "done":
            raise ValueError("请先在操作历史恢复未完成的批次。")
        preview = toggle_plan(hub,name,enabled,distribute)
        if not signature or preview["signature"] != signature:
            raise ValueError("启用状态或配置已变化，请刷新后重新确认。")
        label = CLIENTS[hub.target][0]
        action = "分发并启用" if distribute else "启用" if enabled else "停用"
        folder = hub.batch()
        item = dict(root=hub.target,name=name,before=preview["before"],after=enabled,
                    beforeValue=preview["beforeValue"],afterValue=None if enabled else "user-invocable-only")
        record = dict(title=f"{action}技能 · {label} · {name}",kind="enable",status="pending",
                      settings=[],items=[])
        hub.save(folder, record)
        try:
            if distribute:
                link,stage=prepare_item(hub,folder,hub.target,name)
                if link["before"]:
                    raise ValueError("目标已被占用，请刷新。")
                stage_share(hub.master/name,stage)
                if toggle_plan(hub,name,enabled,True)["signature"]!=signature:
                    raise ValueError("配置或目标已变化，取消启用。")
                publish(hub,folder,record,[link])
            if enabled!=preview["before"]:
                # 在准备联接阶段不登记配置变更，避免失败时撤销其他程序的修改。
                if read_skill_enabled(hub.home,hub.target,name)!=preview["before"] or (
                        hub.target in ("cn","intl") and workbuddy_override_value(hub.home,hub.target,name)!=preview["beforeValue"]):
                    raise ValueError("配置在写入前发生变化，已取消操作。")
                record["settings"]=[item]
                hub.save(folder,record)
                changed, before, _ = set_skill_enabled(hub.home, hub.target, name, enabled)
                if not changed or before != preview["before"]:
                    raise RuntimeError("启用配置在写入前发生变化，请刷新。")
            if read_skill_enabled(hub.home, hub.target, name) != enabled:
                raise RuntimeError("启用状态写入后核验失败。")
            record["status"] = "done"
            hub.save(folder, record)
        except Exception:
            restore_enable(hub,folder,record)
            raise
        return {"message":f"已{action} {name}（{label}），可在操作历史回滚。"}


def restore_enable(hub, folder, record):
    """使用覆盖项原值检查冲突，兼容旧记录，合并恢复配置与新增联接。"""
    steps = []
    for item in reversed(record.get("settings",record["items"])):
        key,name=item["root"],item["name"]
        if key in ("cn","intl") and "beforeValue" in item:
            current=workbuddy_override_value(hub.home,key,name)
            before=item["beforeValue"]
            after=item.get("afterValue",None if item["after"] else "user-invocable-only")
        else:
            current=read_skill_enabled(hub.home,key,name)
            before,after=item["before"],item["after"]
        if current == before:
            continue
        if current != after:
            raise ValueError("技能启用配置有外部修改，已保留现场。")
        steps.append(item)
    if "settings" in record:
        hub.restore(folder,record,check_only=True)
    record["status"]="restoring"
    hub.save(folder, record)
    for item in steps:
        key,name=item["root"],item["name"]
        if key in ("cn","intl") and "beforeValue" in item:
            set_workbuddy_value(hub.home,key,name,item["beforeValue"])
            if workbuddy_override_value(hub.home,key,name)!=item["beforeValue"]:
                raise RuntimeError("恢复原始覆盖值失败。")
        else:
            set_skill_enabled(hub.home,key,name,item["before"])
        if read_skill_enabled(hub.home,key,name)!=item["before"]:
            raise RuntimeError("技能启用状态恢复后核验失败。")
    if "settings" in record:
        hub.restore(folder,record)
    else:
        record["status"]="undone"
        hub.save(folder,record)


def pause_plan(hub, name, resume):
    """目录型客户端将独立技能临时移出扫描范围，保留原包用于恢复。"""
    if hub.target not in CLIENTS or hub.source_view or hub.target in CONFIG_CLIENTS or not isinstance(resume,bool):
        raise ValueError("此客户端不支持目录暂存。")
    if not isinstance(name,str) or hub.scan().get(valid(name)) not in (("已暂存",) if resume else ("待替换","本端独有")):
        raise ValueError("本地技能状态已变化，请刷新。")
    src,dst=hub.pause_paths(hub.target,name,resume)
    if not identity(src) or identity(dst):
        raise ValueError("技能位置发生变化或目标已被占用。")
    return hashlib.sha256(json.dumps([str(src),str(dst),identity(src),manifest(src)],sort_keys=True).encode()).hexdigest()


def move_paused(hub, folder, record, undo=False):
    """按目录身份移动独立包或恢复其原位，不覆盖外部同名目录。"""
    item=record["items"][0]
    src,dst=hub.pause_paths(item["root"],item["name"],record["resume"]!=undo)
    if identity(src)==item["id"] and not identity(dst):
        dst.parent.mkdir(parents=True,exist_ok=True)
        src.rename(dst)
    if identity(src) or identity(dst)!=item["id"]:
        raise ValueError("原路径已被占用或暂存包已被更换。")
    record["status"]="undone" if undo else "done"
    hub.save(folder,record)


def pause_execute(hub, name, signature, resume):
    """暂存和恢复操作分别记录为可逆批次。"""
    with hub.lock():
        latest=hub.latest()
        if latest and latest[1]["status"]!="done":
            raise ValueError("请先恢复未完成的操作。")
        src,_=hub.pause_paths(hub.target,name,resume)
        prior=identity(src)
        if signature!=pause_plan(hub,name,resume):
            raise ValueError("独立技能已变化，请刷新。")
        folder=hub.batch()
        title=("恢复" if resume else "暂存")+"独立技能 · "+CLIENTS[hub.target][0]+" · "+name
        record=dict(kind="pause",resume=resume,title=title,status="pending",
                    items=[dict(root=hub.target,name=name,id=prior)])
        hub.save(folder,record)
        try:
            move_paused(hub,folder,record)
        except Exception:
            move_paused(hub,folder,record,True)
            raise
        return {"message":title+"，可在操作历史回滚。"}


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


def package_stamp(path):
    """用目录身份和整包文件摘要绑定预览内容，目录缺失时返回空值。"""
    info=identity(path)
    if not info:
        return None
    return [info,hashlib.sha256(json.dumps(manifest(path),sort_keys=True).encode()).hexdigest()]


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
        self.roots.update(library=self.library, store=self.store, agents=home/".agents"/"skills")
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
        """主库所在的客户端使用源目录视图，禁止向自身分发联接。"""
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

    def pause_paths(self,key,name,resume):
        """固定暂存根目录，仅在客户端与同盘用户存储之间移动条目本身。"""
        if key not in CLIENTS or key in CONFIG_CLIENTS or self.roots[key]==self.master:
            raise ValueError("不能移动主库或配置型客户端。")
        parked=self.store/"disabled"/key/valid(name)
        active=self.roots[key]/name
        for path in (parked,active):
            safe_path(self.home,path.parent)
        return (parked,active) if resume else (active,parked)

    def paused_names(self,key):
        """扫描客户端暂存区，独立包停用后仍保留开关入口。"""
        if key not in CLIENTS or key in CONFIG_CLIENTS:
            return set()
        root=self.store/"disabled"/key
        safe_path(self.home,root)
        return {valid(p.name) for p in root.iterdir()} if root.is_dir() else set()

    def native(self, key):
        """识别由公共目录直接供给的客户端，保留旧主库的联接行为。"""
        return self.master == self.roots["agents"] and key in NATIVE_CLIENTS

    def protected(self, path):
        """公共模式下保留第三方联接，禁止对齐覆盖其安装入口。"""
        return (self.master == self.roots["agents"] and identity(path) and linked(path)
                and not points_to(path, self.master/path.name))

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
                    if master == self.library and master != self.roots["agents"] and linked(p):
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
            if self.protected(dst):
                state = "外部托管"
            elif self.source_view:
                state = "已共享" if self.consumers(name, master) else ("待分发" if self.independent else "本端独有")
            elif name not in cn:
                state = "仅国际版" if self.target == "intl" and master == self.cn else "本端独有"
            elif self.native(self.target) and not identity(dst):
                state = "原生共享"
            elif self.native(self.target) or (master == self.roots["agents"] and name in intl and not points_to(dst,src)):
                state = "本端同名"
            elif name not in intl:
                if identity(dst):
                    raise RuntimeError(f"同名位置被非技能文件或损坏的链接占用：{dst}")
                state = "待分发"
            elif points_to(dst, src):
                state = "已共享"
            else:
                state = "待替换"
            result[name] = state
        for name in self.paused_names(self.target):
            if not self.skips(self.target,name):
                if identity(self.dest/name):
                    raise ValueError(f"已暂存技能与客户端同名目录冲突，请先核对：{name}")
                result[name]="已暂存"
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
            # 公共扫描目录内不存放历史副本，以免客户端递归发现旧技能。
            if self.library != self.roots["agents"]:
                folder = self.library / ".skillhub" / folder.name
                safe_path(self.library,folder)
        else:
            safe_path(self.home, self.roots[key])
        active = self.roots[key] / name
        return active, folder / ("old-" + key) / name, folder / ("new-" + key) / name

    def restore(self, folder, data, check_only=False):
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
        if check_only:
            return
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
            record = latest[1]
            if record.get("library") and Path(record["library"]) != self.library and not self.interrupted_adoption(record,expected):
                raise RuntimeError("当前公共库与该批次不一致，拒绝恢复。")
            if latest[1].get("kind") == "prompt":
                from prompts import restore_prompts
                restore_prompts(self, *latest)
            elif record.get("kind")=="pause":
                move_paused(self,expected,record,True)
            elif latest[1].get("kind") == "enable":
                restore_enable(self, *latest)
            else:
                self.restore(*latest)

    def interrupted_adoption(self, record, folder):
        """仅允许未完成的切库批次在原绑定或绑定改名的间隙恢复，拒绝第三方换库。"""
        if record.get("kind")!="adopt" or record["status"] not in ("pending","restoring"):
            return False
        if "previousLibrary" not in record or any(i["root"]=="library" for i in record["items"]):
            return False
        active = identity(self.store/"active")
        if (self.library == Path(record["previousLibrary"]) and self.independent == record["previousIndependent"]
                and active == record["previousBinding"]):
            return True
        binding = next((i for i in record["items"] if i["root"]=="store"),None)
        return bool(binding and not active and binding["before"] and
                    identity(self.paths(folder,binding)[1]) == binding["before"] == record["previousBinding"])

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
                if state in ("外部托管", "本端同名") or (source and self.protected(master/name)):
                    if selected:
                        raise ValueError("请保留外部托管或本端同名技能。")
                    continue
                if self.native(self.target):
                    if source and identity(self.dest/name):
                        raise ValueError("请先核对本端独立技能。")
                    continue
                if state == "已暂存":
                    if selected:
                        raise ValueError("请先恢复已暂存的本端技能。")
                    continue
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
                    if self.source_view or self.native(self.target):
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

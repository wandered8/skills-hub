"""管理用户级提示词的读取、批量写入、并发校验和历史恢复。"""
import hashlib
import json
import os
import secrets
from hub import CLIENTS, identity, safe_path

# WorkBuddy 个性化面板按 UTF-16 码元限制输入，两版上限一致。
WB_LIMIT = 1500
# 限制网页一次处理的单份 Markdown 大小，避免误载入异常文件。
MAX_BYTES = 1024 * 1024


def digest(value):
    """区分不存在、空字符串和非空提示词，供保存与撤销时检查冲突。"""
    return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()


def location(home, key):
    """只允许更新已核验的用户级入口，禁止网页指定路径。"""
    if not isinstance(key, str) or key not in CLIENTS:
        raise ValueError("不支持的提示词目标。")
    _, directory, filename = CLIENTS[key]
    path = home / (".gemini" if key == "agy" else directory) / filename
    safe_path(home, path)
    if not path.parent.is_dir():
        raise ValueError(f"{CLIENTS[key][0]} 尚未初始化用户目录。")
    return path


def read_prompt(home, key):
    """只提取自定义提示词，保留其他设置用于安全回写，绝不返回整份配置给前端。"""
    path = location(home, key)
    raw = path.read_bytes() if identity(path) else None
    config = None
    if key in ("cn", "intl"):
        if not raw:
            raise ValueError("请先打开 WorkBuddy 初始化个性化设置。")
        config = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(config, dict) or not isinstance(config.get("personalization", {}), dict):
            raise ValueError("WorkBuddy 个性化配置格式异常。")
        text = config.get("personalization", {}).get("customPrompt")
    else:
        text = raw.decode("utf-8-sig") if raw is not None else None
    if text is not None and (not isinstance(text, str) or len(text.encode()) > MAX_BYTES):
        raise ValueError("提示词格式异常或超过 1 MiB。")
    return path, raw, config, text


def prompt_ready(home, key):
    """判断客户端提示词目录是否已初始化，仅用于动态展示，不创建目录。"""
    try:
        location(home, key)
    except (ValueError, OSError):
        return False
    return True


def listing(hub):
    """独立展示每个客户端的生效文件和可编辑状态，旧版 OpenCode 仅供显式导入。"""
    rows = []
    for key, (label, _, _) in CLIENTS.items():
        item = dict(id=key, label=label, limit=WB_LIMIT if key in ("cn","intl") else None,
                    ready=prompt_ready(hub.home, key))
        try:
            path, _, config, text = read_prompt(hub.home, key)
            source = "~/" + path.relative_to(hub.home).as_posix()
            if config is not None:
                source += " · personalization.customPrompt"
            item.update(path=source, text=text or "", exists=text is not None, revision=digest(text))
        except (ValueError, OSError) as exc:
            item.update(error=str(exc), text="", path="暂不可用")
        rows.append(item)
    return {"clients": rows}


def legacy(hub):
    """按需读取旧版 OpenCode 说明作为草稿，不移动原文件。"""
    path = hub.home / ".opencode" / "AGENTS.md"
    safe_path(hub.home, path)
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError("未找到可用的旧版 OpenCode 提示词。")
    return {"text": path.read_text(encoding="utf-8-sig")}


def write_prompt(home, key, expected, value):
    """保留 WorkBuddy 的其他字段，使用同目录临时文件原子替换，避免写入半份内容。"""
    path, raw, config, old = read_prompt(home, key)
    if digest(old) != expected:
        raise ValueError(f"{CLIENTS[key][0]} 的提示词已变化，请重新加载后再操作。")
    if config is not None:
        prefs = config.setdefault("personalization", {})
        if value is None:
            prefs.pop("customPrompt", None)
        else:
            prefs["customPrompt"] = value
        content = json.dumps(config, ensure_ascii=False, indent=2).encode()
    elif value is None:
        # 仅在撤销本工具新建、且内容仍匹配的 Markdown 文件时删除。
        if path.read_bytes() != raw:
            raise ValueError("提示词文件已更改，已停止回滚。")
        path.unlink()
        return
    else:
        content = value.encode()
    if raw and raw.startswith(b"\xef\xbb\xbf"):
        content = b"\xef\xbb\xbf" + content
    tmp = path.with_name(".skill-hub-" + secrets.token_hex(12) + ".tmp")
    try:
        with tmp.open("xb") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        safe_path(home, path)
        if raw is None:
            tmp.rename(path)
        else:
            if path.read_bytes() != raw:
                raise ValueError("配置已被外部程序修改，已停止保存。")
            tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def restore_prompts(hub, folder, record):
    """逆序恢复提示词，保护用户在管理器外做的后续编辑，允许中断后继续恢复。"""
    steps = []
    for item in reversed(record["items"]):
        key = item["root"]
        current = digest(read_prompt(hub.home, key)[3])
        if current == item["before"]:
            continue
        if current != item["after"] or digest(item["original"]) != item["before"]:
            raise ValueError(f"{CLIENTS[key][0]} 提示词有外部修改，已保留现场。")
        steps.append(item)
    record["status"] = "restoring"
    hub.save(folder, record)
    for item in steps:
        write_prompt(hub.home, item["root"], item["after"], item["original"])
    record["status"] = "undone"
    hub.save(folder, record)


def save_prompts(hub, data):
    """全量校验选中目标后备份并写入，任何失败均尝试恢复该批次。"""
    targets, text = data.get("targets"), data.get("text")
    if not isinstance(targets, dict) or not targets or not isinstance(text, str):
        raise ValueError("请选择客户端并填写提示词。")
    if not text.strip() or "\x00" in text or len(text.encode()) > MAX_BYTES:
        raise ValueError("提示词不能为空、包含空字符或超过 1 MiB。")
    if targets.keys() & {"cn","intl"} and len(text.encode("utf-16-le")) // 2 > WB_LIMIT:
        raise ValueError("WorkBuddy 提示词不能超过 1,500 个字符，请精简或取消该目标。")
    with hub.lock():
        latest = hub.latest()
        if latest and latest[1]["status"] != "done":
            raise ValueError("请先回滚未完成的操作。")
        items = []
        for key, revision in targets.items():
            old = read_prompt(hub.home, key)[3]
            if revision != digest(old):
                raise ValueError(f"{CLIENTS[key][0]} 已被修改，请重新加载提示词。")
            if old != text:
                items.append(dict(root=key, name=CLIENTS[key][0], original=old,
                                  before=revision, after=digest(text)))
        if not items:
            return {"message":"所选提示词没有变化。"}
        folder = hub.batch()
        record = dict(kind="prompt", title="更新全局提示词", status="pending", items=items)
        hub.save(folder, record)
        try:
            for item in items:
                write_prompt(hub.home, item["root"], item["before"], text)
            for item in items:
                if read_prompt(hub.home, item["root"])[3] != text:
                    raise ValueError("提示词写入后核对失败。")
            record["status"] = "done"
            hub.save(folder, record)
        except Exception:
            restore_prompts(hub, folder, record)
            raise
        return {"message": f"已更新并校验 {len(items)} 个客户端的提示词。"}

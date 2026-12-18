"""把指定客户端的独有技能整包同步给用户勾选的客户端。"""
import hashlib
import json

from hub import CLIENTS, copy_skill, identity, linked, manifest, points_to, safe_path, skill_name, stage_share, valid
from library import prepare_item, publish


def check_source(hub, name):
    """只允许从主库视图或客户端独有包发起同步，拒绝歧义来源。"""
    if not isinstance(name, str):
        raise ValueError("请先选择一个技能。")
    valid(name)
    state = hub.scan().get(name)
    if not state or not hub.source_view and state not in ("本端独有", "仅国际版"):
        raise ValueError("只能同步当前客户端独有的技能或主库条目。")
    src = hub.dest / name
    if skill_name(src) != name:
        raise ValueError("技能名称与目录不一致，请先核对 SKILL.md。")
    if not hub.source_view and identity(hub.master / name):
        raise ValueError("主库存在同名位置，请先核对文件。")
    return src


def choices(hub, name):
    """只展示允许接收该技能的客户端，标记既有联接、同名项和异常目录。"""
    source = check_source(hub, name)
    options = []
    for key, (label, _, _) in CLIENTS.items():
        if key == hub.target or hub.roots[key] == hub.master:
            continue
        root = hub.roots[key]
        path = root / name
        if hub.skips(key,name):
            options.append(dict(id=key,label=label,state="已忽略",enabled=False))
            continue
        try:
            safe_path(hub.home, root)
            if not root.is_dir():
                state = "未初始化"
            elif identity(path) is None:
                state = "新增"
            elif points_to(path, source):
                state = "已共享"
            elif not (path / "SKILL.md").is_file() or skill_name(path) != name:
                state = "目录冲突"
            else:
                state = "替换同名项"
        except (ValueError, OSError):
            state = "目录不可用"
        options.append(dict(id=key, label=label, state=state, enabled=state in ("新增", "替换同名项")))
    return options


def fingerprint(path):
    """核对目录身份及整包内容，发现确认后有外部变更时停止。"""
    info = identity(path)
    if not info:
        return None
    digest = hashlib.sha256(json.dumps(manifest(path), sort_keys=True).encode()).hexdigest()
    return [info, digest]


def preview_transfer(hub, name, targets, collect=False):
    """收录与分发独立选择，仅收录时不要求其他接收端。"""
    if not isinstance(collect,bool) or (collect and (not hub.independent or hub.source_view)):
        raise ValueError("请先启用公共库，再收录客户端独有的技能。")
    if (not isinstance(targets, list) or (not targets and not collect) or len(targets) > len(CLIENTS)
            or any(not isinstance(k, str) or k not in CLIENTS or k == hub.target or hub.roots[k] == hub.master for k in targets)
            or len(set(targets)) != len(targets)):
        raise ValueError("请选择一个或多个其他客户端。")
    available = {item["id"]:item for item in choices(hub, name)}
    if any(not available[k]["enabled"] for k in targets):
        raise ValueError("目标不可用、已经共享或同名路径异常，请重新选择。")
    # 主库直接分发，独有包可选择加入公共库或仅复制一次。
    mode = "share" if hub.source_view else "promote" if collect else "copy"
    source = hub.dest / name
    stamps = {k:fingerprint(hub.roots[k] / name) for k in [hub.target, *targets]}
    if any((source.resolve().is_relative_to(hub.roots[k]/name) or
            (hub.roots[k]/name).is_relative_to(source.resolve())) for k in targets):
        raise ValueError("来源与目标目录存在嵌套或反向联接，请先检查。")
    summary = [available[k] for k in targets]
    digest = hashlib.sha256(json.dumps([str(hub.master),name,mode,summary,stamps],sort_keys=True).encode()).hexdigest()
    return dict(mode=mode, recipients=summary, stamps=stamps, signature=digest)


def transfer(hub, name, targets, signature, collect=False):
    """在同一历史批次中同步技能，任一目标失败时还原全部已提交的条目。"""
    with hub.lock():
        last = hub.latest()
        if last and last[1]["status"] != "done":
            raise ValueError("请先恢复未完成的操作。")
        plan = preview_transfer(hub,name,targets,collect)
        if signature != plan["signature"]:
            raise ValueError("源包或目标已变化，请重新预览。")
        mode, stamps = plan["mode"],plan["stamps"]
        src = hub.dest / name
        origin = CLIENTS[hub.target][0] if hub.target in CLIENTS else "公共库"
        recipients = "、".join((["公共库"] if collect else [])+[CLIENTS[k][0] for k in targets])
        folder = hub.batch()
        record = dict(kind="transfer",status="pending",items=[],title=f"同步 {name} · {origin} → {recipients}")
        if hub.independent:
            record["library"]=str(hub.library)
        hub.save(folder,record)
        try:
            if mode == "promote":
                first, new = prepare_item(hub,folder,"library",name)
                if first["before"] is not None:
                    raise ValueError("公共库已存在同名技能。")
                copy_skill(src.resolve(strict=True),new)
                if fingerprint(new)[1] != stamps[hub.target][1]:
                    raise ValueError("同步期间源包发生变化。")
                publish(hub,folder,record,[first])
            actions = []
            for key in ([hub.target]+targets if mode=="promote" else targets):
                item,new = prepare_item(hub,folder,key,name)
                if item["before"] != (stamps[key][0] if stamps[key] else None):
                    raise ValueError("目标目录已变化。")
                if mode=="copy":
                    copy_skill(src.resolve(strict=True),new)
                    if fingerprint(new)[1] != stamps[hub.target][1]:
                        raise ValueError("整包复制核验失败。")
                else:
                    stage_share(hub.master/name,new)
                actions.append(item)
            for key,stamp in stamps.items():
                if fingerprint(hub.roots[key]/name) != stamp:
                    raise ValueError("文件已被外部修改，请重新预览。")
            publish(hub,folder,record,actions)
            for item in actions:
                path=hub.roots[item["root"]]/name
                if mode=="copy":
                    ok=not linked(path) and fingerprint(path)[1]==stamps[hub.target][1]
                else:
                    ok=points_to(path,hub.master/name) and (path/"SKILL.md").samefile(hub.master/name/"SKILL.md")
                if not ok:
                    raise RuntimeError("同步后核验失败。")
            record["status"]="done"
            hub.save(folder,record)
        except Exception:
            hub.restore(folder,record)
            raise
        return {"message":f"已将 {name} 同步到{recipients}，可在操作历史回滚。"}

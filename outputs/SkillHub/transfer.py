"""把指定客户端的独有技能整包同步给用户勾选的客户端。"""
import hashlib
import json

from hub import client_ready, enable_map, workbuddy_overrides, CLIENTS, copy_skill, identity, linked, package_stamp as fingerprint, points_to, safe_path, skill_name, stage_share, valid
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
        if any(n.casefold()==name.casefold() for n in hub.paused_names(key)):
            options.append(dict(id=key,label=label,state="已暂存",enabled=False))
            continue
        if hub.skips(key,name):
            options.append(dict(id=key,label=label,state="已忽略",enabled=False))
            continue
        try:
            safe_path(hub.home, root)
            if hub.native(key) and hub.source_view:
                state = "原生共享"
            elif hub.master == hub.roots["agents"] and identity(path) and not linked(path):
                state = "本端同名"
            elif hub.protected(path):
                state = "外部托管"
            elif not root.is_dir():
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
    if collect and any(hub.native(k) and identity(hub.roots[k]/name) for k in targets):
        raise ValueError("原生客户端已有同名技能，请取消勾选该客户端。")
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
                    if not hub.native(key):
                        stage_share(hub.master/name,new)
                actions.append(item)
            for key,stamp in stamps.items():
                if fingerprint(hub.roots[key]/name) != stamp:
                    raise ValueError("文件已被外部修改，请重新预览。")
            publish(hub,folder,record,actions)
            for item in actions:
                path=hub.roots[item["root"]]/name
                if mode!="copy" and hub.native(item["root"]):
                    ok=not identity(path) and (hub.master/name/"SKILL.md").is_file()
                elif mode=="copy":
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

def matrix_view(hub):
    """按公共技能和已初始化客户端列出实际来源、配置状态和分发资格。"""
    if hub.target!="library" or not hub.independent:
        raise ValueError("请先启用公共库。")
    names=sorted(hub.scan())
    clients=[]
    for key,(label,_,_) in CLIENTS.items():
        if not client_ready(hub.home,key):
            continue
        root=hub.roots[key]
        master=root==hub.master
        cells={}
        paused={n.casefold() for n in hub.paused_names(key)}
        try:
            enabled=enable_map(hub.home,key,names)
            overrides=workbuddy_overrides(hub.home,key) if key in ("cn","intl") else {}
        except (ValueError,OSError):
            enabled,overrides={},{}
        for name in names:
            path=root/name
            try:
                if hub.skips(key,name):
                    state="已忽略"
                elif name.casefold() in paused:
                    state="已暂存"
                elif master:
                    state="主库"
                elif hub.protected(path):
                    state="外部托管"
                elif hub.native(key):
                    state="本端同名" if identity(path) else "原生共享"
                elif not identity(path):
                    state="未安装"
                elif points_to(path,hub.master/name):
                    state="已共享"
                elif hub.master == hub.roots["agents"]:
                    state="本端同名"
                elif (path/"SKILL.md").is_file() and skill_name(path)==name:
                    state="独立副本"
                else:
                    state="目录冲突"
            except (ValueError,OSError):
                state="目录冲突"
            mode="" if enabled.get(name) else ("状态未知" if name not in enabled else
                "仅手动" if overrides.get(name)=="user-invocable-only" else "已停用")
            cells[name]={"state":state,"mode":mode}
        clients.append(dict(id=key,label=label,master=master,cells=cells))
    return dict(names=names,clients=clients)


def matrix_plan(hub,names,targets):
    """计算勾选范围的实际变更，逐项绑定源包和现有独立副本，其他单元格只读跳过。"""
    if any(not isinstance(items,list) or not items or any(not isinstance(x,str) for x in items)
           or len(items)!=len(set(items)) for items in (names,targets)):
        raise ValueError("请勾选技能和接收客户端。")
    view=matrix_view(hub)
    clients={c["id"]:c for c in view["clients"] if not c["master"]}
    if not set(names)<=set(view["names"]) or not set(targets)<=clients.keys():
        raise ValueError("技能或目标已变化，请刷新矩阵。")
    changes,skips,sources=[],[],{}
    for key in targets:
        for name in names:
            cell=clients[key]["cells"][name]
            state=cell["state"]
            if state not in ("未安装","独立副本"):
                skips.append([key,name,state])
                continue
            src=hub.master/name
            dst=hub.roots[key]/name
            if name not in sources:
                sources[name]=fingerprint(src)
            changes.append(dict(key=key,name=name,replace=state=="独立副本",mode=cell["mode"],
                                prior=fingerprint(dst)))
    if not changes:
        raise ValueError("没有可分发的项目。已共享、已忽略、已暂存和冲突项均跳过。")
    signature=hashlib.sha256(json.dumps([str(hub.master),sources,changes,skips],sort_keys=True).encode()).hexdigest()
    return dict(signature=signature,changes=changes,skips=skips,sources=sources)


def matrix_execute(hub,names,targets,signature):
    """将多技能、多客户端联接作为一批提交，任一步失败则按原目录身份整批恢复。"""
    with hub.lock():
        latest=hub.latest()
        if latest and latest[1]["status"]!="done":
            raise ValueError("请先恢复未完成的操作。")
        plan=matrix_plan(hub,names,targets)
        if plan["signature"]!=signature:
            raise ValueError("技能内容或接收范围已变化，请刷新矩阵重新确认。")
        folder=hub.batch()
        changes=plan["changes"]
        title=f"矩阵分发 · {len(plan['sources'])} 个技能 · {len(changes)} 处联接"
        record=dict(kind="matrix",status="pending",items=[],title=title,library=str(hub.library))
        hub.save(folder,record)
        items=[]
        try:
            for row in changes:
                item,stage=prepare_item(hub,folder,row["key"],row["name"])
                if item["before"]!=(row["prior"][0] if row["prior"] else None):
                    raise ValueError("接收目录已变化，取消分发。")
                stage_share(hub.master/row["name"],stage)
                items.append(item)
            if matrix_plan(hub,names,targets)["signature"]!=signature:
                raise ValueError("联接准备期间技能已变化，取消分发。")
            publish(hub,folder,record,items)
            for item in items:
                path=hub.roots[item["root"]]/item["name"]
                source=hub.master/item["name"]
                if not points_to(path,source) or not (path/"SKILL.md").samefile(source/"SKILL.md"):
                    raise RuntimeError(f"分发核验失败：{item['name']}")
            record["status"]="done"
            hub.save(folder,record)
        except Exception:
            hub.restore(folder,record)
            raise
        return {"message":title+"，已核验，可整批回滚。"}

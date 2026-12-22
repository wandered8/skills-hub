"""独立主库的迁移与可恢复删除，所有变更沿用 Skill Hub 的批次日志。"""
import hashlib
import json
from collections import Counter

from hub import NATIVE_CLIENTS, CLIENTS, package_stamp, copy_skill, identity, linked, manifest, points_to, safe_path, skill_name, stage_share, valid
from storage import check_library, check_destination, seed_library


def inventory(hub, names, migration):
    """记录主库和受管目录中每个技能的直接位置，避免确认后范围变化。"""
    for key in CLIENTS:
        safe_path(hub.home, hub.roots[key])
    master = hub.master
    rows = []
    for name in names:
        valid(name)
        destinations = []
        stamp = []
        for key in (*CLIENTS, "library"):
            if key == "library" and not hub.independent:
                continue
            path = hub.roots[key] / name
            info = identity(path)
            if not info:
                continue
            entry = path / "SKILL.md"
            stamp.append([key, info, entry.stat().st_mtime_ns if entry.is_file() else None])
            if key not in CLIENTS:
                continue
            if (migration and hub.roots[key] == master) or points_to(path, master / name):
                destinations.append(key)
        rows.append({"name":name, "clients":destinations, "stamp":stamp})
    return rows


def master_names(hub):
    """列出当前主库可迁移的技能名；启用公共库前跳过国内版忽略项。"""
    names, skipped = [], []
    if not hub.independent and not identity(hub.cn):
        return names, skipped
    for p in hub.master.iterdir():
        if p.name.startswith(".") or not p.is_dir() or not (p/"SKILL.md").is_file():
            continue
        if not hub.independent and hub.skips("cn",p.name):
            skipped.append(p.name)
        else:
            names.append(p.name)
    names.sort()
    skipped.sort()
    return names, skipped


def adopt_plan(hub, client):
    """检查目标客户端能否成为主库，列出保留、替换、补入、独有和重新联接的范围。"""
    if not isinstance(client, str) or client not in CLIENTS:
        raise ValueError("请选择要设为主库的客户端。")
    destination = hub.roots[client]
    master = hub.master
    if destination == master:
        raise ValueError(f"{CLIENTS[client][0]} 已经是当前主库。")
    if hub.independent:
        check_library(hub.home, hub.library, hub.roots)
    else:
        safe_path(hub.home, hub.cn)
    safe_path(hub.home, destination)
    if not destination.is_dir():
        raise ValueError(f"{CLIENTS[client][0]} 的技能目录不存在，请先启动一次该客户端。")
    if hub.paused_names(client):
        raise ValueError("请先恢复该客户端暂存的独立技能，再将其设为主库。")
    for key in CLIENTS:
        safe_path(hub.home,hub.roots[key])
    names, skipped = master_names(hub)
    for name in names:
        if skill_name(master/name) != valid(name) or (hub.independent and linked(master/name)):
            raise ValueError(f"请核对主库技能名称和来源：{name}")
    present = {}
    for p in destination.iterdir():
        if p.name.startswith(".") or not p.is_dir() or not (p/"SKILL.md").is_file():
            continue
        name = valid(p.name)
        if skill_name(p) != name:
            raise ValueError(f"技能目录名与 SKILL.md 不一致：{name}")
        present[name] = p
    wanted = set(names)
    # 预览绑定实际文件内容和目录身份，防止同一分类下的包被静默替换。
    source_stamps = {n:package_stamp(master/n) for n in names}
    # 直接联接读取的就是源包，复用同一轮摘要，同时保留联接自身身份。
    target_stamps = {n:([identity(p),source_stamps[n][1]] if n in source_stamps and points_to(p,master/n)
                        else package_stamp(p)) for n,p in present.items()}
    keep, replace, add = [], [], []
    for name in names:
        p = present.get(name)
        if p is None:
            if identity(destination/name):
                raise ValueError(f"目标同名位置不是有效技能或大小写不一致，请先核对：{name}")
            add.append(name)
        elif linked(p) or target_stamps[name][1] != source_stamps[name][1]:
            # 联接（指向当前主库或外部）与内容不同的副本都以当前主库整包覆盖，原条目备份到历史。
            replace.append(name)
        else:
            keep.append(name)
    extra = sorted(name for name in present if name not in wanted)
    blocked = [name for name in extra if linked(present[name])]
    if blocked:
        raise ValueError(f"{CLIENTS[client][0]} 的技能目录含无法纳入主库的联接：{'、'.join(blocked)}。请先移除这些联接或改用独立公共目录。")
    relink = {}
    for key in CLIENTS:
        if key == client:
            continue
        root = hub.roots[key]
        if root == master:
            targets = [name for name in names if identity(master/name)]
        else:
            targets = [name for name in names if points_to(root/name, master/name)]
        if targets:
            relink[key] = targets
    counts = Counter()
    if replace or add:
        counts[CLIENTS[client][0]] = len(replace) + len(add)
    for key, targets in relink.items():
        counts[CLIENTS[key][0]] = len(targets)
    adopt = dict(client=client, label=CLIENTS[client][0], keep=keep, replace=replace, add=add,
                 extra=extra, relink=[dict(id=k, label=CLIENTS[k][0], names=v) for k, v in relink.items()])
    links = {k:{n:identity(hub.roots[k]/n) for n in ns} for k,ns in relink.items()}
    signature = hashlib.sha256(json.dumps(["adopt", client, str(master), str(destination), names,
                                           source_stamps,target_stamps,links,keep,replace,add,extra,skipped], sort_keys=True).encode()).hexdigest()
    return {"signature":signature, "counts":dict(counts), "names":names, "rows":[], "skipped":skipped,
            "sourceStamps":source_stamps,"targetStamps":target_stamps,"linkIds":links,
            "external":0, "destination":str(destination), "fromPath":str(master), "adopt":adopt}


def agents_selection(hub, names):
    """仅迁移客户端已共享的包，独立库中的普通包则全部保留为公共技能。"""
    client_source = any(hub.master == hub.roots[k] for k in CLIENTS)
    return [n for n in names if not linked(hub.master/n)
            and (not client_source or hub.consumers(n, hub.master))]


def agents_stamps(hub, destination, names):
    """绑定源包与目标指纹。同名外部入口仅在说明一致且不依赖旧主库时复用。"""
    stamps = {}
    if destination.exists():
        for p in destination.iterdir():
            if p.name.startswith(".") or p.name == "desktop.ini":
                continue
            if not p.is_dir() or skill_name(p) != valid(p.name):
                raise ValueError(f"公共目录存在无法识别的条目：{p.name}")
    for name in names:
        valid(name)
        source, target = hub.master/name, destination/name
        before, existing = package_stamp(source), package_stamp(target)
        external = bool(existing and linked(target))
        if external:
            resolved = target.resolve(strict=True)
            if (resolved.is_relative_to(hub.master) or resolved.is_relative_to(destination)
                    or (source/"SKILL.md").read_bytes() != (target/"SKILL.md").read_bytes()):
                raise ValueError(f"外部入口存在冲突：{name}")
        elif existing and before[1] != existing[1]:
            raise ValueError(f"公共目录同名包内容不一致：{name}")
        stamps[name] = (before, existing, external)
    return stamps


def plan(hub, op, names=None, destination=None, client=None):
    """生成迁移、删除或切换客户端主库的清单，删除范围限定为当前视图。"""
    if op == "adopt":
        return adopt_plan(hub, client)
    skipped, agents = [], None
    if op == "migrate":
        destination=check_library(hub.home, destination or hub.library,hub.roots)
        if destination in {hub.roots[k] for k in CLIENTS} and destination != hub.library:
            raise ValueError("客户端技能目录请通过「设为客户端主库」切换。")
        if destination == hub.master or destination.is_relative_to(hub.master) or hub.master.is_relative_to(destination):
            raise ValueError("请选择与现有主库互不包含的其他目录。")
        if hub.independent:
            check_library(hub.home,hub.library,hub.roots)
        else:
            safe_path(hub.home,hub.cn)
        # 首次启用跳过国内版忽略项，保留其原有来源、联接和拟用目录中已有的副本。
        names = []
        # 未安装国内版时允许从空库开始，不自动创建任何客户端的技能目录。
        source_missing = not hub.independent and not identity(hub.cn)
        for p in (() if source_missing else hub.master.iterdir()):
            if p.name.startswith("."):
                continue
            if not hub.independent and hub.skips("cn",p.name):
                skipped.append(p.name)
            elif p.is_dir() and (p/"SKILL.md").is_file():
                names.append(p.name)
        if destination == hub.roots["agents"]:
            shared = agents_selection(hub, names)
            skipped.extend(set(names) - set(shared))
            names = shared
            agents = agents_stamps(hub, destination, names)
        names.sort()
        skipped.sort()
        for name in names:
            if skill_name(hub.master/name)!=valid(name) or (hub.independent and linked(hub.master/name)):
                raise ValueError(f"请核对主库技能名称和来源：{name}")
        if agents is None:
            check_destination(destination,names,skipped)
    elif op == "remove":
        if hub.source_view and not hub.independent:
            raise ValueError("国内版仍提供主库文件，请先启用公共库再单独移除国内版技能。")
        if hub.target in CLIENTS and hub.roots[hub.target] == hub.master:
            raise ValueError("当前客户端就是主库，请在公共库视图管理，或先切换主库。")
        if not isinstance(names,list) or not names or any(not isinstance(n,str) for n in names):
            raise ValueError("请选择要删除的技能。")
        scan = hub.scan()
        if any(name not in scan or not (hub.dest/name/"SKILL.md").is_file() for name in names):
            raise ValueError("所选技能已不在当前目录，请刷新。")
        if any(hub.protected(hub.dest/n) for n in names):
            raise ValueError("外部托管的入口由安装程序维护。")
        names = sorted(set(names))
    else:
        raise ValueError("无效的主库操作。")
    rows = inventory(hub, names, op == "migrate")
    if op == "remove" and hub.target != "library":
        for row in rows:
            row["clients"] = [hub.target]
    signature = hashlib.sha256(json.dumps([op,hub.target,str(hub.master),str(destination),rows,skipped,agents],sort_keys=True).encode()).hexdigest()
    counts = Counter(CLIENTS[k][0] for row in rows for k in row["clients"])
    return {"signature":signature, "counts":dict(counts), "names":names, "agents":agents, "rows":rows, "skipped":skipped,
            "external":sum(linked(hub.master/name) for name in names) if op=="migrate" else 0}


def prepare_item(hub, folder, key, name):
    """为指定受管目录建立备份和暂存位置，在移动前记录目录自身编号。"""
    item = {"root":key,"name":name}
    active, backup, staged = hub.paths(folder,item)
    for parent in (backup.parent,staged.parent):
        safe_path(hub.library if key=="library" and hub.library != hub.roots["agents"] else hub.home,parent)
        parent.mkdir(parents=True,exist_ok=True)
    item["before"] = identity(active)
    return item, staged


def publish(hub, folder, record, items):
    """先持久化完整恢复信息，再按顺序移动目录，始终保留原文件或原联接。"""
    for item in items:
        active, old, new = hub.paths(folder,item)
        item["after"] = identity(new)
        if identity(active) != item["before"] or identity(old):
            raise RuntimeError(f"目录在准备期间发生变化：{active}")
    record["items"].extend(items)
    hub.save(folder,record)
    for item in items:
        active, old, new = hub.paths(folder,item)
        if identity(active) != item["before"]:
            raise RuntimeError(f"目录在提交期间发生变化：{active}")
        if item["before"]:
            active.rename(old)
        if item["after"]:
            new.rename(active)


def migrate_agents(hub, folder, record, preview, destination):
    """整包入库后撤回原生端重复入口，其他已共享端重联，所有步骤可逆序恢复。"""
    destination.mkdir(parents=True, exist_ok=True)
    packages = []
    for name, (source, existing, _) in preview["agents"].items():
        if existing:
            continue
        item, staged = prepare_item(hub, folder, "agents", name)
        if item["before"]:
            raise ValueError(f"目标已变化：{name}")
        copy_skill(hub.master/name, staged)
        if package_stamp(staged)[1] != source[1]:
            raise ValueError(f"暂存内容不一致：{name}")
        packages.append(item)
    if plan(hub,"migrate",destination=destination)["signature"] != preview["signature"]:
        raise ValueError("迁移范围发生变化，请重新预览。")
    publish(hub,folder,record,packages)
    changes = []
    for row in preview["rows"]:
        name = row["name"]
        expected = {key:info for key,info,_ in row["stamp"]}
        for key in row["clients"]:
            item, staged = prepare_item(hub,folder,key,name)
            if item["before"] != expected[key]:
                raise ValueError(f"共享入口已变化：{name}")
            if key not in NATIVE_CLIENTS:
                stage_share(destination/name, staged)
            changes.append(item)
    for name, (source, existing, _) in preview["agents"].items():
        current = package_stamp(destination/name)
        if (package_stamp(hub.master/name) != source or not current
                or (current != existing if existing else current[1] != source[1])):
            raise ValueError(f"迁移期间文件发生变化：{name}")
    store, staged = prepare_item(hub,folder,"store","active")
    staged.mkdir()
    (staged/"location.txt").write_text(str(destination),encoding="utf8")
    publish(hub,folder,record,changes+[store])
    for item in changes:
        key, name = item["root"], item["name"]
        path = hub.roots[key]/name
        if key in NATIVE_CLIENTS:
            if identity(path):
                raise RuntimeError(f"重复入口仍存在：{name}")
        elif not points_to(path,destination/name) or not (path/"SKILL.md").samefile(destination/name/"SKILL.md"):
            raise RuntimeError(f"重联失败：{name}")


def migrate(hub, folder, record, preview, destination):
    """先跨盘核对完整包，再将已共享客户端和主库设置作为一个批次切换。"""
    if preview["agents"] is not None:
        return migrate_agents(hub,folder,record,preview,destination)
    seed_library(hub.master,destination,preview["names"],skipped=preview["skipped"])
    if plan(hub,"migrate",destination=destination)["signature"] != preview["signature"]:
        raise RuntimeError("复制期间共享关系发生变化，请重新预览。")
    store,staged=prepare_item(hub,folder,"store","active")
    staged.mkdir()
    (staged/"location.txt").write_text(str(destination),encoding="utf8")
    items = []
    for row in preview["rows"]:
        name = row["name"]
        expected = {key:info for key,info,_ in row["stamp"]}
        for key in row["clients"]:
            item, new = prepare_item(hub,folder,key,name)
            if item["before"] != expected[key]:
                raise RuntimeError(f"共享目录已变化：{name}")
            stage_share(destination/name,new)
            items.append(item)
    publish(hub,folder,record,items+[store])
    for item in items:
        name = item["name"]
        root = hub.roots[item["root"]]/name
        if not points_to(root,destination/name) or not (root/"SKILL.md").samefile(destination/name/"SKILL.md"):
            raise RuntimeError(f"迁移后核验失败：{name}")


def adopt(hub, folder, record, preview, client):
    """把客户端技能目录切换为主库：写入一致内容、重新联接客户端并更新绑定。"""
    destination = hub.roots[client]
    master = hub.master
    names = preview["names"]
    info = preview["adopt"]
    relink = {item["id"]: item["names"] for item in info["relink"]}
    expected = preview["sourceStamps"]
    content = []
    for name in info["replace"] + info["add"]:
        item, staged = prepare_item(hub, folder, client, name)
        if item["before"] != preview["targetStamps"].get(name,[None])[0]:
            raise ValueError(f"目标目录已变化：{name}")
        copy_skill(master/name, staged)
        if package_stamp(staged)[1] != expected[name][1]:
            raise RuntimeError(f"复制到新主库的内容不一致：{name}")
        content.append(item)
    if adopt_plan(hub,client)["signature"] != preview["signature"]:
        raise ValueError("暂存期间主库或目标发生变化，请重新预览。")
    record["phase"]="packages"
    publish(hub, folder, record, content)
    links = []
    for key, targets in relink.items():
        for name in targets:
            item, staged = prepare_item(hub, folder, key, name)
            if item["before"] != preview["linkIds"][key][name]:
                raise ValueError(f"原共享关系已变化：{name}")
            stage_share(destination/name, staged)
            links.append(item)
    if any(package_stamp(master/n)!=expected[n] for n in names):
        raise ValueError("原主库内容发生变化，已停止切换。")
    record["phase"]="links"
    publish(hub, folder, record, links)
    store, staged = prepare_item(hub, folder, "store", "active")
    staged.mkdir()
    (staged/"location.txt").write_text(str(destination), encoding="utf8")
    record["phase"]="binding"
    publish(hub, folder, record, [store])
    check_library(hub.home, destination, hub.roots)
    for name in names:
        if package_stamp(destination/name)[1] != expected[name][1]:
            raise RuntimeError(f"新主库内容核验失败：{name}")
    for key, targets in relink.items():
        for name in targets:
            path = hub.roots[key]/name
            if not points_to(path, destination/name) or not (path/"SKILL.md").samefile(destination/name/"SKILL.md"):
                raise RuntimeError(f"切换后核验失败：{name}")
    for name in info["extra"]:
        if not (destination/name/"SKILL.md").is_file():
            raise RuntimeError(f"新主库技能核验失败：{name}")


def remove(hub, folder, record, preview):
    """客户端删除只归档该端条目。主库删除先收回已共享联接，再归档整包。"""
    items = []
    for row in preview["rows"]:
        keys = list(row["clients"])
        if hub.target == "library":
            keys.append("library")
        expected = {key:info for key,info,_ in row["stamp"]}
        for key in keys:
            item,_ = prepare_item(hub,folder,key,row["name"])
            if not item["before"] or item["before"] != expected[key]:
                raise ValueError("删除目标已变化，请重新选择。")
            items.append(item)
    publish(hub,folder,record,items)
    for item in items:
        active,backup,_ = hub.paths(folder,item)
        if identity(active) or identity(backup) != item["before"]:
            raise RuntimeError(f"归档核验失败：{item['name']}")


def execute(hub, op, names, signature, destination=None, client=None):
    """在独占锁内重新确认变更范围，异常时复用原有逆序恢复逻辑。"""
    with hub.lock():
        latest = hub.latest()
        if latest and latest[1]["status"] != "done":
            raise ValueError("请先在操作历史恢复未完成的批次。")
        if op == "adopt":
            client = client or names
        preview = plan(hub,op,names,destination,client)
        if not signature or preview["signature"] != signature:
            raise ValueError("变更范围已更新，请刷新并重新预览。")
        count = len(preview["names"]) + (len(preview["adopt"]["extra"]) if op=="adopt" else 0)
        title = "设为客户端主库 · "+CLIENTS[client][0] if op=="adopt" else "迁移至独立主库" if op=="migrate" else (
            "从独立主库删除" if hub.target=="library" else "从 "+CLIENTS[hub.target][0]+" 移除")
        folder = hub.batch()
        record = {"title":f"{title} · {count} 项","kind":op,"status":"pending","items":[]}
        if op=="adopt":
            record["library"]=preview["destination"]
            record["previousLibrary"]=str(hub.library)
            record["previousIndependent"]=hub.independent
            record["previousBinding"]=identity(hub.store/"active")
            record["phase"]="staging"
        elif hub.independent and op=="remove":
            record["library"]=str(hub.library)
        hub.save(folder,record)
        try:
            if op=="migrate":
                migrate(hub,folder,record,preview,destination or hub.library)
            elif op=="adopt":
                adopt(hub,folder,record,preview,client)
            else:
                remove(hub,folder,record,preview)
            record["status"]="done"
            hub.save(folder,record)
        except Exception:
            hub.restore(folder,record)
            raise
        return {"message":record["title"]+"，已核验，可在操作历史回滚。"}

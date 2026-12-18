"""检查 GitHub 发布并校验、替换本机程序文件，更新完成后由服务重启生效。"""
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

from hub import linked, safe_path

# 更新来源固定为本仓库的 Releases，接口由服务端访问，浏览器不直连外网。
REPO = "wandered8/skills-hub"
RELEASE_API = f"https://api.github.com/repos/{REPO}/releases/latest"
ASSET_NAME = "SkillHub-Windows.zip"
# 程序文件固定清单，打包与自更新共用；不包含用户数据与公共技能库。
PROGRAM_FILES = ("Skill Hub.pyw", "app.js", "editor.css", "editor.js", "hub.py", "index.html",
                 "library.js", "library.py", "prompts.py", "server.py", "storage.py", "style.css",
                 "transfer.js", "transfer.py", "update.js", "update.py", "使用说明.md", "启动技能管理.cmd")
# 限制下载包和单文件大小，避免异常响应占用过多内存或磁盘。
MAX_ASSET = 5 * 1024 * 1024
MAX_FILE = 2 * 1024 * 1024
# 预览凭据与现有导入、迁移操作一致，15 分钟内有效。
TICKET_SECONDS = 900


def parse_version(value):
    """解析 v1.2.3 形式的版本号，拒绝其他格式。"""
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(value).strip())
    if not match:
        raise ValueError(f"无法识别的版本号：{value}")
    return tuple(int(x) for x in match.groups())


def fetch_release(timeout=10):
    """读取 GitHub 最新发行版信息，网络或接口异常时转换为中文提示。"""
    request = urllib.request.Request(RELEASE_API, headers={
        "User-Agent": "SkillHub-Updater", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read(2 * 1024 * 1024).decode("utf8"))
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429):
            raise ValueError("GitHub 接口访问受限或触发限流，请稍后重试。") from exc
        if exc.code == 404:
            raise ValueError("未找到 GitHub 发布信息，请确认仓库已发布 Release。") from exc
        raise ValueError(f"检查更新失败（HTTP {exc.code}）。") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ValueError("无法连接 GitHub 检查更新，请检查网络后重试。") from exc
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("GitHub 返回的发布信息格式异常。") from exc


def check(current):
    """对比当前版本与最新发行版，返回展示信息和后续下载所需元数据。"""
    release = fetch_release()
    tag = str(release.get("tag_name") or "").strip()
    version = tag.lstrip("vV")
    latest = parse_version(version)
    asset = next((item for item in release.get("assets") or [] if item.get("name") == ASSET_NAME), None)
    if not asset:
        raise ValueError(f"最新发行版缺少 {ASSET_NAME}。")
    return {"current": current, "version": version, "tag": tag,
            "hasUpdate": latest > parse_version(current),
            "notes": release.get("body") or "", "publishedAt": release.get("published_at") or "",
            "htmlUrl": release.get("html_url") or "",
            "asset": {"name": ASSET_NAME, "size": int(asset.get("size") or 0),
                      "digest": asset.get("digest") or "",
                      "url": asset.get("browser_download_url") or ""}}


def download_asset(url, limit=MAX_ASSET, timeout=30):
    """下载发行包到内存并限制总大小，网络异常时给出中文提示。"""
    if not url:
        raise ValueError("更新包下载地址为空。")
    request = urllib.request.Request(url, headers={"User-Agent": "SkillHub-Updater"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            chunks, total = [], 0
            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise ValueError("更新包超过允许大小，已取消更新。")
                chunks.append(chunk)
            return b"".join(chunks)
    except urllib.error.HTTPError as exc:
        raise ValueError(f"下载更新包失败（HTTP {exc.code}）。") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ValueError("下载更新包失败，请检查网络后重试。") from exc


def validate_package(data, version):
    """校验更新包只含固定程序文件且版本号与发布标签一致，返回文件名到内容映射。"""
    expected = {f"SkillHub/{name}" for name in PROGRAM_FILES}
    result = {}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)) or set(names) != expected:
                raise ValueError("更新包文件清单与预期不一致，已取消更新。")
            if archive.testzip() is not None:
                raise ValueError("更新包完整性校验失败，已取消更新。")
            for full in names:
                if archive.getinfo(full).file_size > MAX_FILE:
                    raise ValueError("更新包内文件过大，已取消更新。")
                result[full.split("/", 1)[1]] = archive.read(full)
    except zipfile.BadZipFile as exc:
        raise ValueError("更新包不是有效的 ZIP 文件。") from exc
    match = re.search(rb'(?m)^VERSION\s*=\s*"([^"]+)"', result["server.py"])
    if not match or match[1].decode("utf8", "replace") != version:
        raise ValueError("更新包版本号与发布版本不一致，已取消更新。")
    return result


def update_dir(home):
    """本机更新暂存与备份目录，位于用户数据根目录下，不写入公共技能库。"""
    path = home / "AppData" / "Local" / "SkillHub" / "update"
    safe_path(home, path)
    return path


def prepare(home, current):
    """检查更新并下载校验，返回给前端的确认信息与内部暂存状态。"""
    info = check(current)
    if not info["hasUpdate"]:
        raise ValueError("当前已是最新版本。")
    digest = info["asset"].get("digest") or ""
    if not digest.startswith("sha256:"):
        raise ValueError("更新包缺少校验摘要，已取消更新。")
    data = download_asset(info["asset"]["url"])
    if "sha256:" + hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("更新包 SHA-256 与发布摘要不一致，已取消更新。")
    files = validate_package(data, info["version"])
    folder = update_dir(home)
    folder.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(16)
    stage = folder / ("stage-" + token)
    stage.mkdir()
    try:
        for name, content in files.items():
            (stage / name).write_bytes(content)
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    state = {"ticket": token, "version": info["version"], "stage": str(stage),
             "digests": {name: hashlib.sha256(content).hexdigest() for name, content in files.items()},
             "created": time.monotonic()}
    public = {"ticket": token, "current": current, "version": info["version"], "tag": info["tag"],
              "name": info["asset"]["name"], "size": len(data), "sha256": digest.split(":", 1)[1],
              "notes": info["notes"], "publishedAt": info["publishedAt"], "htmlUrl": info["htmlUrl"]}
    return public, state


def replace_file(base, name, content):
    """原子替换单个程序文件：同目录临时文件写入并落盘后再改名。"""
    target = base / name
    temp = base / (".skillhub-update-" + secrets.token_hex(6) + ".tmp")
    try:
        with temp.open("xb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def apply(home, base, state, ticket, version):
    """用已校验的暂存文件替换程序文件；失败时从备份还原，不修改用户数据。"""
    if not state or state.get("ticket") != ticket or time.monotonic() - state["created"] > TICKET_SECONDS:
        raise ValueError("更新预览已失效，请重新检查更新。")
    if state["version"] != version:
        raise ValueError("更新版本已变化，请重新检查更新。")
    stage = Path(state["stage"])
    files = {}
    for name in PROGRAM_FILES:
        source = stage / name
        if not source.is_file() or linked(source):
            raise ValueError("更新暂存文件已变化，请重新检查更新。")
        content = source.read_bytes()
        if hashlib.sha256(content).hexdigest() != state["digests"].get(name):
            raise ValueError("更新暂存文件已变化，请重新检查更新。")
        files[name] = content
    backup = update_dir(home) / ("backup-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + state["version"] + "-" + secrets.token_hex(3))
    originals = {}
    try:
        backup.mkdir(parents=True, exist_ok=True)
        for name in PROGRAM_FILES:
            current = base / name
            if current.exists():
                if linked(current):
                    raise ValueError(f"程序文件路径异常：{name}")
                originals[name] = current.read_bytes()
                (backup / name).write_bytes(originals[name])
            else:
                originals[name] = None
        for name in PROGRAM_FILES:
            replace_file(base, name, files[name])
        match = re.search(rb'(?m)^VERSION\s*=\s*"([^"]+)"', (base / "server.py").read_bytes())
        if not match or match[1].decode("utf8", "replace") != version:
            raise RuntimeError("更新后版本核验失败，已还原原文件。")
    except Exception as exc:
        for name, content in originals.items():
            try:
                if content is None:
                    (base / name).unlink(missing_ok=True)
                else:
                    replace_file(base, name, content)
            except OSError:
                pass
        if isinstance(exc, OSError):
            raise RuntimeError("无法写入程序目录，请确认 SkillHub 位于可写目录后重试。") from exc
        raise
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return {"message": f"已更新到 v{version}，服务正在重启。"}

"""按固定文件清单生成分享包，排除本机链接、缓存、用户数据和测试目录。"""
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
base=Path("outputs/SkillHub")
files="app.js editor.css editor.js hub.py index.html library.js library.py prompts.py server.py storage.py style.css transfer.js transfer.py 使用说明.md 启动技能管理.cmd".split()+["Skill Hub.pyw"]
archive=base.parent/"SkillHub-Windows.zip"
with ZipFile(archive,"w",compression=ZIP_DEFLATED,compresslevel=9) as z:
    for name in files:
        f=base/name
        assert f.is_file() and not f.is_symlink()
        data=f.read_bytes()
        for pattern in (b"sunkaixiang",b"d:\\codex",b"d:\\develop",b"c:\\users\\"):
            assert pattern not in data.lower(),(name,pattern)
        z.write(f,"SkillHub/"+name)
with ZipFile(archive) as z:
    assert not z.testzip()
    assert len(z.namelist())==len(files)
print("ZIP OK",len(files),archive.stat().st_size)

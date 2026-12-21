"""提供 Windows 无控制台入口，检查本机运行条件并给出可见的启动错误。"""
import ctypes
import sys


def launch():
    """启动浏览器版 Skill Hub，按当前 Python 安装位置定位运行环境。"""
    sys.dont_write_bytecode = True
    if sys.platform != "win32":
        raise SystemExit("Skill Hub 当前仅支持 Windows。")
    try:
        if sys.version_info < (3, 13):
            raise RuntimeError("请安装 Windows 版 Python 3.14，并使用新版本打开此文件。")
        import server
        server.main()
    except ImportError as exc:
        if "--login" in sys.argv:
            return
        ctypes.windll.user32.MessageBoxW(None, f"缺少组件 {exc.name}。请完整解压程序后重试。", "Skill Hub", 16)
    except (OSError, ValueError, RuntimeError) as exc:
        if "--login" in sys.argv:
            return
        ctypes.windll.user32.MessageBoxW(None, str(exc), "Skill Hub 启动失败", 16)


if __name__ == "__main__":
    launch()

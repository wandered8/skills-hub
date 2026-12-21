"""只使用随机测试端口，验证旧版交接及同版复用。"""
import sys
import threading
import unittest
sys.path.insert(0,'outputs/SkillHub')
import server


class Previous(server.Handler):
    def do_GET(self):
        if self.path=="/health":
            return self.send({"app":"skillhub-local-v1"})
        super().do_GET()

class VersionFive(server.Handler):
    def do_GET(self):
        if self.path=="/health":
            return self.send({"app":"skillhub-local-v5"})
        super().do_GET()


class VersionSix(server.Handler):
    def do_GET(self):
        if self.path=="/health":
            return self.send({"app":"skillhub-local-v6"})
        super().do_GET()


class VersionSeven(server.Handler):
    def do_GET(self):
        if self.path=="/health":
            return self.send({"app":"skillhub-local-v7"})
        super().do_GET()


class VersionEight(server.Handler):
    def do_GET(self):
        if self.path=="/health":
            return self.send({"app":"skillhub-local-v8"})
        super().do_GET()


class VersionNine(server.Handler):
    def do_GET(self):
        if self.path=="/health":
            return self.send({"app":"skillhub-local-v9"})
        super().do_GET()


class VersionTen(server.Handler):
    def do_GET(self):
        if self.path=="/health":
            return self.send({"app":"skillhub-local-v10"})
        super().do_GET()


class VersionEleven(server.Handler):
    def do_GET(self):
        if self.path=="/health":
            return self.send({"app":"skillhub-local-v11"})
        super().do_GET()


class VersionTwelve(server.Handler):
    def do_GET(self):
        if self.path=="/health":
            return self.send({"app":"skillhub-local-v12"})
        super().do_GET()


class SameProtocolOldVersion(server.Handler):
    def do_GET(self):
        if self.path=="/health":
            return self.send({"app":server.APP_ID,"version":"1.1.0","instance":self.server.instance})
        super().do_GET()


class Startup(unittest.TestCase):
    def serve(self,handler):
        old=server.LocalServer(0,server.Hub())
        old.RequestHandlerClass=handler
        def worker():
            with old:
                old.serve_forever(poll_interval=0.05)
        threading.Thread(target=worker,daemon=True).start()
        self.addCleanup(old.shutdown)
        return old

    def test_v1_upgrade(self):
        old=self.serve(Previous)
        with server.start_server(old.server_port,False) as new:
            self.assertEqual(new.server_port,old.server_port)

    def test_keep_busy_v1(self):
        old=self.serve(Previous)
        with old.guard,self.assertRaises(ValueError):
            server.start_server(old.server_port,False)

    def test_reuse(self):
        old=self.serve(server.Handler)
        self.assertIsNone(server.start_server(old.server_port,False))

    def test_upgrade_running_v5(self):
        old=self.serve(VersionFive)
        with server.start_server(old.server_port,False) as new:
            self.assertNotEqual(old.instance,new.instance)

    def test_upgrade_running_v6(self):
        old=self.serve(VersionSix)
        with server.start_server(old.server_port,False) as new:
            self.assertNotEqual(old.instance,new.instance)

    def test_upgrade_running_v7(self):
        old=self.serve(VersionSeven)
        with server.start_server(old.server_port,False) as new:
            self.assertNotEqual(old.instance,new.instance)

    def test_upgrade_running_v8(self):
        old=self.serve(VersionEight)
        with server.start_server(old.server_port,False) as new:
            self.assertNotEqual(old.instance,new.instance)

    def test_upgrade_running_v9(self):
        old=self.serve(VersionNine)
        with server.start_server(old.server_port,False) as new:
            self.assertNotEqual(old.instance,new.instance)

    def test_upgrade_running_v10(self):
        old=self.serve(VersionTen)
        with server.start_server(old.server_port,False) as new:
            self.assertNotEqual(old.instance,new.instance)

    def test_upgrade_running_v11(self):
        old=self.serve(VersionEleven)
        with server.start_server(old.server_port,False) as new:
            self.assertNotEqual(old.instance,new.instance)

    def test_upgrade_running_v12(self):
        old=self.serve(VersionTwelve)
        with server.start_server(old.server_port,False) as new:
            self.assertNotEqual(old.instance,new.instance)

    def test_upgrade_same_protocol_old_version(self):
        old=self.serve(SameProtocolOldVersion)
        with server.start_server(old.server_port,False) as new:
            self.assertNotEqual(old.instance,new.instance)

"""Offline regression tests: never use the user's account or campus network."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import uuid
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import config
import main
import network
import service
from logger import Logger
from portal import Portal
import requests


class ConfigTests(unittest.TestCase):
    def test_missing_and_partial_config(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            self.assertEqual(config.load_config(path)[0], config.DEFAULTS)
            path.write_text('{"username":" student "}', encoding="utf-8")
            data, warning = config.load_config(path)
            self.assertEqual(data["username"], "student")
            self.assertEqual(data["retry_interval"], 10)
            self.assertFalse(warning)

    def test_registry_save_reload_and_legacy_import(self):
        subkey = rf"Software\BJTUAutoLoginTest-{uuid.uuid4()}"
        with tempfile.TemporaryDirectory() as directory, patch.object(config, "REGISTRY_KEY", subkey):
            folder = Path(directory)
            self.assertEqual(config.load_config(legacy_dir=folder), (config.DEFAULTS, ""))
            legacy = folder / "config.json"
            legacy.write_text('{"username":"previous","password":"legacy-pass"}')
            try:
                cfg, warning = config.load_config(legacy_dir=folder)
                self.assertFalse(warning)
                self.assertEqual(cfg["password"], "legacy-pass")
                legacy.unlink()
                self.assertEqual(config.load_config(legacy_dir=folder), (cfg, ""))
                cfg.update(auto_reconnect=False, password="new-password")
                config.save_config(None, cfg)
                self.assertEqual(config.load_config(), (cfg, ""))
                with config.winreg.OpenKey(config.winreg.HKEY_CURRENT_USER, subkey) as key:
                    value, _ = config.winreg.QueryValueEx(key, "Config")
                    self.assertNotIn("new-password", value)
                self.assertFalse(list(folder.iterdir()))
            finally:
                config.winreg.DeleteKey(config.winreg.HKEY_CURRENT_USER, subkey)

    def test_corrupt_config_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            for value in ("broken", "[]", "null"):
                path.write_text(value)
                self.assertTrue(config.load_config(path)[1])
                self.assertEqual(path.read_text(), value)

    def test_validate_types_and_intervals(self):
        data = config.normalize({"username": 1, "password": None,
                                 "check_interval": -2, "retry_interval": "bad",
                                 "test_url": "http://example.com", "auto_reconnect": "false"})
        self.assertEqual(data["username"], "")
        self.assertEqual(data["check_interval"], 10)
        self.assertEqual(data["retry_interval"], 10)
        self.assertEqual(data["test_url"], config.DEFAULTS["test_url"])
        self.assertIs(data["auto_reconnect"], True)

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI")
    def test_password_encryption_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            config.save_config(path, {"username": "test-student", "password": "test-密码-42"})
            raw = path.read_text(encoding="utf-8")
            self.assertNotIn("test-密码-42", raw)
            self.assertNotIn('"password":', raw)
            self.assertEqual(config.load_config(path)[0]["password"], "test-密码-42")

    def test_invalid_protected_password(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps({"password_protected": "invalid!"}))
            data, warning = config.load_config(path)
            self.assertEqual(data["password"], "")
            self.assertTrue(warning)

    def test_atomic_write_failure_preserves_previous_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text("previous")
            with patch("config.os.replace", side_effect=OSError("denied")):
                with self.assertRaises(OSError):
                    config.save_config(path, config.DEFAULTS)
            self.assertEqual(path.read_text(), "previous")
            self.assertEqual(len(list(Path(directory).iterdir())), 1)


class NetworkTests(unittest.TestCase):
    @patch("network.requests.get")
    def test_redirect_and_error_are_not_online(self, get):
        response = get.return_value.__enter__.return_value
        for status, expected in ((200, True), (204, True), (302, False), (403, False), (500, False)):
            response.status_code = status
            self.assertEqual(network.is_online("https://example.com"), expected)
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        self.assertNotEqual(get.call_args.kwargs.get("verify"), False)

    @patch("network.requests.get", side_effect=requests.exceptions.SSLError("untrusted"))
    def test_ssl_failure_is_offline(self, get):
        self.assertFalse(network.is_online("https://example.com"))

    @patch("network.requests.get")
    def test_plain_http_never_passes(self, get):
        self.assertFalse(network.is_online("http://example.com"))
        get.assert_not_called()


class SelfServiceTests(unittest.TestCase):
    def test_campus_service_ignores_system_proxy_and_closes_session(self):
        with patch.dict(os.environ, {"HTTPS_PROXY": "http://127.0.0.1:9"}):
            client = service.SelfService("demo", "secret")
            self.addCleanup(client.close)
            settings = client.session.merge_environment_settings(
                service.BASE_URL, {}, False, None, None)
            self.assertFalse(settings["proxies"])
            self.assertTrue(settings["verify"])
            with patch.object(client.session, "close") as close:
                client.close()
                close.assert_called_once()

    def test_helpers_and_bootstrap_parser(self):
        self.assertEqual(service._mac("AABBCCDDEEFF"), "AA-BB-CC-DD-EE-FF")
        self.assertEqual(service._date(None), "—")
        data = service._bootstrap_user('(function (user) {})( {"userName":"demo"} ); window.user = {"userName":"demo","useFlag":1};')
        self.assertEqual(data["userName"], "demo")

    def test_portal_function_bootstrap_with_empty_object_fallback(self):
        user = {"userName": "demo", "useFlag": 1, "leftMoney": 12.5,
                "serviceDefault": {"defaultName": "测试套餐 {A}"},
                "userRealName": '测试用户 "A"'}
        for assignment in ("window.user = user || {};", "window.user = user;"):
            page = ('<html><script>const unrelated = {"userName":"wrong"};</script>'
                    '<script>\n(function (user) {\n' + assignment + '\n})('
                    + json.dumps(user, ensure_ascii=False) + ');\n</script></html>')
            with self.subTest(assignment=assignment):
                self.assertEqual(service._bootstrap_user(page), user)

    def test_bootstrap_does_not_take_unrelated_or_executable_objects(self):
        for script in (
            'window.user = user || {}; const other = {"userName":"wrong"};',
            '(function(user) { window.other = user; })({"userName":"wrong"});',
            '(function(user) { window.user = user || {}; })({"userName": getName()});',
            '<div>window.user = {"userName":"wrong"};</div><script>noop();</script>',
            'window.user = {"userName":"wrong"} + another;',
        ):
            with self.subTest(script=script):
                self.assertEqual(service._bootstrap_user(script), {})

    def test_fetch_uses_function_bootstrap_for_account_and_metrics(self):
        client = service.SelfService("demo", "secret")
        self.addCleanup(client.close)
        user = {"userName": "demo", "useFlag": 1, "payStyle": 3,
                "useTime": 123, "useFlow": 456.789, "leftMoney": 12.5,
                "serviceDefault": {"defaultName": "测试套餐"}}
        dashboard = MagicMock(text='<script>(function(user){window.user=user||{};})('
                             + json.dumps(user) + ');</script>')
        history = [[1726900000, 1726900600, "192.0.2.1", "AABBCCDDEEFF",
                    10, 123.5, 3, 0, "test-pc", "#PC"]]
        def payload(path, **params):
            return history if path == "dashboard/getLoginHistory" else []
        with patch.object(client, "_login", return_value=dashboard), \
                patch.object(client, "_api", side_effect=payload) as api:
            data = client.fetch()
        self.assertTrue(data["success"])
        self.assertEqual(data["account"]["username"], "demo")
        self.assertEqual(data["account"]["plan"], "测试套餐")
        self.assertEqual(data["metrics"], {"used_minutes": 123,
                                          "used_flow": 456.789, "balance": 12.5})
        self.assertEqual(len(data["history"]), 1)
        self.assertEqual(data["history"][0], {
            "login_time": service._date(1726900000), "logout_time": service._date(1726900600),
            "ip": "192.0.2.1", "mac": "AA-BB-CC-DD-EE-FF", "minutes": 10,
            "flow": 123.5, "billing": "包月", "cost": 0, "host": "test-pc", "terminal": "PC"})
        self.assertNotIn("recent", data)
        self.assertNotIn("bill/getUserOnlineLog", [call.args[0] for call in api.call_args_list])

    def test_login_requires_official_dashboard(self):
        client = service.SelfService("demo", "secret")
        self.addCleanup(client.close)
        login = MagicMock(text='<form action="/login/verify"><input name="checkcode" value="1"></form>')
        failed = MagicMock(url="https://service.bjtu.edu.cn/login/verify",
                           text='<input name="account">')
        login.raise_for_status.return_value = None
        failed.raise_for_status.return_value = None
        client.session.post = MagicMock(return_value=failed)
        with patch.object(client, "_get", side_effect=[login, MagicMock()]):
            with self.assertRaises(service.ServiceError):
                client._login()


class PortalTests(unittest.TestCase):
    def setUp(self):
        self.portal = Portal("test-student", "test-password")
        self.addCleanup(self.portal.close)
        self.ip = patch.object(self.portal, "get_ip", return_value="192.0.2.1").start()
        self.addCleanup(patch.stopall)
        self.get = patch.object(self.portal.session, "get").start()
        self.response = self.get.return_value.__enter__.return_value
        self.response.status_code = 200

    def test_multiline_jsonp_and_string_success(self):
        self.response.text = ' dr1003(\n{"result":"1","msg":"ok"}\n);\n'
        self.assertEqual(self.portal.login(), (True, "ok"))
        self.assertFalse(self.get.call_args.kwargs["allow_redirects"])

    def test_bad_response_shapes(self):
        for value in ("<html>login</html>", "dr1003([]);", "dr1003(null);", "dr1003({bad});"):
            self.response.text = value
            self.assertFalse(self.portal.login()[0])

    def test_routing_error_is_handled(self):
        self.ip.side_effect = OSError("no route")
        self.assertFalse(self.portal.login()[0])
        self.get.assert_not_called()

    def test_exception_cannot_leak_password_url(self):
        self.get.side_effect = requests.ConnectionError("url?user_password=test-password")
        success, message = self.portal.login()
        self.assertFalse(success)
        self.assertNotIn("test-password", message)

    def test_server_echo_is_redacted(self):
        self.response.text = 'dr1003({"result":0,"msg":"test-student test-password"});'
        self.assertEqual(self.portal.login(), (False, "*** ***"))


class AppTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.logger = Logger()
        patcher = patch("main.logger", self.logger)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.app = main.AutoLoginApp(str(Path(self.temp.name) / "config.json"))
        self.addCleanup(self.app.portal.close)
        self.api = main.Api(self.app)

    def test_account_errors_are_actionable_redacted_and_close_session(self):
        self.app.cfg.update(username="test-student", password="test-password")
        response = requests.Response()
        response.status_code = 503
        for error, expected in (
            (requests.Timeout("test-password"), "超时"),
            (requests.exceptions.SSLError("test-password"), "证书验证失败"),
            (requests.ConnectionError("test-password"), "无法连接"),
            (requests.HTTPError("test-password", response=response), "HTTP 503"),
            (service.ServiceError("登录未通过 test-student test-password"), "登录未通过"),
            (ValueError("test-password"), "无法解析"),
        ):
            with self.subTest(error=type(error).__name__), patch("main.SelfService") as factory:
                factory.return_value.fetch.side_effect = error
                result = self.api.get_account_data()
                self.assertFalse(result["success"])
                self.assertIn(expected, result["message"])
                self.assertNotIn("test-password", result["message"])
                self.assertNotIn("test-student", result["message"])
                factory.return_value.close.assert_called_once()
        self.assertNotIn("test-password", " ".join(self.logger.tail()))

    def test_account_success_closes_session(self):
        self.app.cfg.update(username="test-student", password="test-password")
        with patch("main.SelfService") as factory:
            factory.return_value.fetch.return_value = {"success": True}
            self.assertEqual(self.api.get_account_data(), {"success": True})
            factory.return_value.close.assert_called_once()

    @patch("main.is_online", return_value=False)
    @patch("main.get_wifi_ssid", return_value="")
    def test_no_credentials_do_not_authenticate(self, ssid, online):
        with patch.object(self.app.portal, "login") as login:
            self.app.check_once()
            login.assert_not_called()

    @patch("main.is_online", return_value=False)
    @patch("main.get_wifi_ssid", return_value="")
    def test_ethernet_can_authenticate_and_uses_retry_interval(self, ssid, online):
        self.app.cfg.update(username="student", password="password")
        with patch.object(self.app.portal, "login", return_value=(True, "ok")) as login:
            self.assertEqual(self.app.check_once(), self.app.cfg["retry_interval"])
            login.assert_called_once()
        self.assertFalse(self.app.get_status()["net_connected"])

    @patch("main.is_online", return_value=False)
    @patch("main.get_wifi_ssid", return_value="BJTU")
    def test_pause_keeps_probing_without_login(self, ssid, online):
        self.app.cfg.update(username="student", password="password", auto_reconnect=False)
        with patch.object(self.app.portal, "login") as login:
            self.app.check_once()
            login.assert_not_called()
        self.assertTrue(self.app.get_status()["checked_at"])

    @patch("main.save_config", side_effect=OSError("denied"))
    def test_failed_save_does_not_update_live_config(self, save):
        previous = dict(self.app.cfg)
        self.assertFalse(self.api.save_config("new", "password"))
        self.assertEqual(self.app.cfg, previous)

    def test_concurrent_login_is_rejected(self):
        ready, release = threading.Event(), threading.Event()
        def hold_operation():
            with self.app._operation:
                ready.set()
                release.wait(3)
        thread = threading.Thread(target=hold_operation)
        thread.start()
        ready.wait(3)
        try:
            result = self.api.login("test", "password")
            self.assertFalse(result["success"])
            self.assertIn("稍后", result["message"])
        finally:
            release.set()
            thread.join()

    def test_stop_wakes_worker(self):
        self.app.stop()
        self.assertTrue(self.app._stop.is_set())
        self.assertTrue(self.app._wake.is_set())

    @patch("main.webbrowser.open")
    def test_external_url_allowlist(self, open_browser):
        for url in ("file:///C:/test.exe", "javascript:alert(1)", "https://evil.example/",
                    "https://mis.bjtu.edu.cn.evil.example/", "https://mis.bjtu.edu.cn:8443/"):
            self.assertFalse(self.api.open_url(url))
        open_browser.assert_not_called()

    def test_autostart_failure_is_reported(self):
        with patch.object(self.api, "_task_command", return_value=MagicMock(returncode=1)):
            self.assertFalse(self.api.set_autostart(False))
            self.assertFalse(self.api.set_autostart(True))


class LogTests(unittest.TestCase):
    def test_bounded_tail_clear_and_newline_safety(self):
        logger = Logger()
        for number in range(100):
            logger.log(f"entry {number}")
        self.assertEqual(len(logger.tail()), 60)
        self.assertIn("entry 99", logger.tail()[-1])
        logger.log("message\nforged record")
        self.assertIn("message forged record", logger.tail()[-1])
        self.assertTrue(logger.clear())
        self.assertEqual(len(logger.tail()), 1)
        logger.log("after clear")
        self.assertIn("after clear", logger.tail()[-1])



if __name__ == "__main__":
    unittest.main()

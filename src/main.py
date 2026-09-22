"""BJTU campus network assistant: PyWebView frontend and cancellable worker."""
import ctypes
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit
import webbrowser

import requests

from config import load_config, save_config
from logger import logger, get_app_path
from network import is_online, get_wifi_ssid
from portal import Portal
from service import SelfService, ServiceError

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except (AttributeError, OSError):
    pass


def get_resource_path(relative_path):
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base = Path(sys._MEIPASS)
    elif relative_path.replace("\\", "/").startswith("resources/"):
        base = Path(get_app_path())
    else:
        base = Path(__file__).resolve().parent
    return str(base / relative_path)


def get_config_path():
    base = Path(get_app_path())
    for path in (base / "config.json", base / "resources" / "config.json"):
        if path.exists():
            return str(path)
    return str(base / "config.json")


class Api:
    """Only trusted local pages receive this bridge."""
    def __init__(self, app):
        self._app = app

    def login(self, username="", password=""):
        return self._app.login(username, password)

    def save_config(self, username, password):
        if not isinstance(username, str) or not isinstance(password, str):
            return False
        if not username.strip() or not password:
            return False
        return self._app.update_config(username=username.strip(), password=password)

    def set_auto_reconnect(self, enabled):
        if type(enabled) is not bool:
            return False
        return self._app.update_config(auto_reconnect=enabled)

    def load_config(self):
        with self._app._operation:
            return {key: self._app.cfg[key] for key in (
                "username", "password", "check_interval", "retry_interval",
                "auto_reconnect")}

    def get_status(self):
        return self._app.get_status()

    def refresh_status(self):
        with self._app._operation:
            self._app.check_network()
        return self.get_status()

    def get_logs(self):
        return logger.tail()

    def get_account_data(self):
        return self._app.get_account_data()

    def clear_logs(self):
        return logger.clear()

    def _task_command(self, args):
        return subprocess.run(
            ["schtasks", *args], capture_output=True, text=True,
            encoding="gbk", errors="replace", timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    def check_autostart(self):
        try:
            return self._task_command(["/query", "/tn", "BJTUAutoLogin"]).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def set_autostart(self, enabled):
        if type(enabled) is not bool:
            return False
        try:
            if enabled:
                if getattr(sys, "frozen", False):
                    command = f'"{sys.executable}"'
                else:
                    pythonw = Path(sys.executable).with_name("pythonw.exe")
                    executable = str(pythonw if pythonw.exists() else Path(sys.executable))
                    command = f'"{executable}" "{Path(__file__).resolve()}"'
                result = self._task_command([
                    "/create", "/tn", "BJTUAutoLogin", "/tr", command,
                    "/sc", "onlogon", "/f",
                ])
            else:
                result = self._task_command(["/delete", "/tn", "BJTUAutoLogin", "/f"])
            if result.returncode != 0:
                logger.log("开机自启设置失败，请检查任务计划程序权限")
                return False
            logger.log("开机自启已开启" if enabled else "开机自启已关闭")
            return True
        except (OSError, subprocess.TimeoutExpired):
            logger.log("开机自启设置失败：任务计划程序不可用或操作超时")
            return False

    def minimize(self):
        if self._app._window:
            self._app._window.minimize()

    def open_url(self, url):
        try:
            parsed = urlsplit(url)
            if (parsed.scheme != "https" or parsed.hostname not in
                    {"mis.bjtu.edu.cn", "www.bjtu.edu.cn", "service.bjtu.edu.cn"} or parsed.username
                    or parsed.password or parsed.port not in (None, 443)):
                return False
            return webbrowser.open(url)
        except (ValueError, TypeError):
            return False

    def navigate(self, page):
        filename = {"main": "index.html", "account": "account.html",
                    "recharge": "recharge.html"}.get(page)
        if not filename or not self._app._window:
            return False
        self._app._window.load_url(Path(get_resource_path("web/" + filename)).as_uri())
        return True

    def open_log(self):
        path = Path(logger.log_path)
        if path.exists():
            return webbrowser.open(path.as_uri())
        return False

    def close(self):
        self._app.stop()
        if self._app._window:
            self._app._window.destroy()


class AutoLoginApp:
    def __init__(self, config_path=None):
        self.config_path = config_path or get_config_path()
        self.cfg, warning = load_config(self.config_path)
        if warning:
            logger.log(warning)
        self.portal = Portal(self.cfg["username"], self.cfg["password"])
        self._operation = threading.RLock()
        self._state_lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._window = None
        self._thread = None
        self._state = {
            "wifi_connected": False, "wifi_ssid": "", "net_connected": False,
            "checked_at": None, "checking": False, "logging_in": False,
            "auto_reconnect": self.cfg["auto_reconnect"],
            "check_interval": self.cfg["check_interval"],
        }

    def _set_state(self, **values):
        with self._state_lock:
            self._state.update(values)

    def get_status(self):
        with self._state_lock:
            return dict(self._state)

    def _replace_portal(self):
        self.portal.close()
        self.portal = Portal(self.cfg["username"], self.cfg["password"])

    def update_config(self, **values):
        with self._operation:
            updated = {**self.cfg, **values}
            try:
                save_config(self.config_path, updated)
            except (OSError, ValueError, TypeError):
                logger.log("配置保存失败，请检查文件写入权限；当前设置未更改")
                return False
            self.cfg = updated
            if "username" in values or "password" in values:
                self._replace_portal()
            self._set_state(auto_reconnect=self.cfg["auto_reconnect"])
            logger.log("配置已保存")
            self._wake.set()
            return True

    def get_account_data(self):
        """Read the portal's account information without exposing mutations."""
        with self._operation:
            username = self.cfg["username"]
            password = self.cfg["password"]
            if not username or not password:
                return {"success": False, "message": "请先填写并保存校园网账号和密码"}
            client = SelfService(username, password)
            try:
                return client.fetch()
            except ServiceError as error:
                message = str(error)
            except requests.Timeout:
                message = "连接自助服务平台超时，请确认校园网连接后重新读取"
            except requests.exceptions.SSLError:
                message = "自助服务平台 HTTPS 证书验证失败，请检查系统时间和网络环境"
            except requests.HTTPError as error:
                status = error.response.status_code if error.response is not None else "未知"
                message = f"自助服务平台响应异常（HTTP {status}），请稍后重新读取"
            except (requests.ConnectionError, OSError):
                message = "无法连接自助服务平台，请确认已连接校园网，并检查 VPN 或代理是否影响校园网访问"
            except requests.RequestException:
                message = "自助服务平台请求失败，请稍后重新读取"
            except (ValueError, TypeError, KeyError):
                message = "自助服务平台返回的数据无法解析，请稍后重试"
            except Exception:
                message = "自助服务数据读取异常，请稍后重试"
            finally:
                client.close()
            # Only controlled messages reach the UI/log; request exceptions may
            # contain credentials, cookies, or request URLs.
            for secret in (password, username):
                message = message.replace(secret, "***")
            logger.log(message)
            return {"success": False, "message": message}

    def check_network(self):
        # Callers hold _operation so stale probes cannot overwrite a new login.
        self._set_state(checking=True)
        try:
            ssid = get_wifi_ssid()
            online = is_online(self.cfg["test_url"])
            self._set_state(wifi_connected=bool(ssid), wifi_ssid=ssid,
                            net_connected=online, checked_at=time.time())
            return online
        finally:
            self._set_state(checking=False)

    def _authenticate(self):
        self._set_state(logging_in=True)
        try:
            success, message = self.portal.login()
            logger.log(f"认证{'成功' if success else '失败'}：{message}")
            online = self.check_network()
            if success and not online:
                message = "认证已通过，暂未检测到外网连接，请稍后刷新"
                logger.log(message)
            return {"success": success, "message": message, "online": online}
        finally:
            self._set_state(logging_in=False)

    def login(self, username="", password=""):
        if not isinstance(username, str) or not isinstance(password, str):
            return {"success": False, "message": "账号或密码格式不正确"}
        if not username.strip() or not password:
            return {"success": False, "message": "请填写学号和校园网密码"}
        if not self._operation.acquire(blocking=False):
            return {"success": False, "message": "正在检测网络或认证，请稍后重试"}
        try:
            self.cfg.update(username=username.strip(), password=password)
            self._replace_portal()
            logger.log("正在手动认证…")
            return self._authenticate()
        finally:
            self._operation.release()

    def check_once(self):
        with self._operation:
            online = self.check_network()
            if online or not self.cfg["auto_reconnect"] or self._stop.is_set():
                return self.cfg["check_interval"]
            if not self.cfg["username"] or not self.cfg["password"]:
                logger.log("等待填写账号和密码")
                return self.cfg["check_interval"]
            # Ethernet and WiFi both support campus authentication.
            logger.log("外网暂不可用，尝试自动认证…")
            result = self._authenticate()
            return (self.cfg["check_interval"] if result["online"]
                    else self.cfg["retry_interval"])

    def run_check_loop(self):
        while not self._stop.is_set():
            # Clear before checking so a settings change during/after a probe
            # still wakes the next wait rather than being lost.
            self._wake.clear()
            try:
                delay = self.check_once()
            except Exception:
                # Never log exception URLs containing authentication parameters.
                logger.log("网络检测异常，将稍后重试")
                delay = self.cfg["retry_interval"]
            if self._stop.is_set():
                break
            self._wake.wait(delay)

    def stop(self):
        self._stop.set()
        self._wake.set()

    def start(self):
        import webview
        logger.log("BJTU 校园网助手已启动")
        self._window = webview.create_window(
            title="BJTU 校园网助手",
            url=Path(get_resource_path("web/index.html")).as_uri(), js_api=Api(self),
            width=1080, height=820, min_size=(780, 650),
            frameless=True, easy_drag=False, text_select=True,
            background_color="#F5F7FB",
        )
        self._window.events.closed += self.stop
        self._thread = threading.Thread(target=self.run_check_loop, daemon=True)
        self._thread.start()
        try:
            webview.start(debug=False, icon=get_resource_path("resources/icon.ico"))
        finally:
            self.stop()
            self._thread.join(timeout=2)
            if not self._thread.is_alive():
                self.portal.close()


if __name__ == "__main__":
    app = AutoLoginApp()

    def handle_signal(signum, frame):
        app.stop()
        if app._window:
            app._window.destroy()

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)
    app.start()

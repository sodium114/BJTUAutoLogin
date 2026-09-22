"""BJTU's existing Dr.COM portal protocol."""
import json
import random
import re
import socket
from urllib.parse import urlsplit

import requests

LOGIN = "http://login.bjtu.edu.cn:801/eportal/portal/login"


class Portal:
    def __init__(self, username, password):
        self.username = username
        self.password = password
        self.session = requests.Session()
        self.session.trust_env = False

    def close(self):
        self.session.close()

    def get_ip(self):
        # Select the interface routed to the portal, including with a VPN.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(5)
            sock.connect((urlsplit(LOGIN).hostname, 801))
            return sock.getsockname()[0]

    def login(self):
        if not self.username or not self.password:
            return False, "请先填写学号和校园网密码"
        try:
            params = {
                "callback": "dr1003", "login_method": "1",
                "user_account": self.username, "user_password": self.password,
                "wlan_user_ip": self.get_ip(), "wlan_user_ipv6": "",
                "wlan_user_mac": "000000000000", "wlan_ac_ip": "",
                "wlan_ac_name": "", "jsVersion": "4.2.1",
                "terminal_type": "1", "lang": "zh-cn",
                "v": random.randint(1000, 9999),
            }
            with self.session.get(LOGIN, params=params, timeout=(5, 10),
                                  allow_redirects=False) as response:
                if response.status_code != 200:
                    return False, f"认证服务器响应异常（HTTP {response.status_code}）"
                match = re.fullmatch(r"\s*dr1003\s*\((.*)\)\s*;?\s*",
                                     response.text, re.DOTALL)
                if not match:
                    return False, "认证服务器返回格式错误，请确认已连接校园网"
                data = json.loads(match.group(1))
                if not isinstance(data, dict):
                    return False, "认证服务器返回数据异常"
        except requests.Timeout:
            return False, "认证请求超时，请检查校园网连接后重试"
        except (requests.RequestException, OSError):
            # Exceptions may include the request URL and its password parameter.
            return False, "无法连接认证服务器，请检查校园网连接"
        except (ValueError, TypeError):
            return False, "认证服务器返回数据无法解析"
        success = str(data.get("result")) == "1"
        message = str(data.get("msg") or ("认证成功" if success else "认证失败"))
        for secret in (self.password, self.username):
            message = message.replace(secret, "***")
        return success, message[:500]

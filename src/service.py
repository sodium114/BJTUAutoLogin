"""Read-only client for the BJTU self-service billing portal."""
import hashlib
import html
import json
import re
import ssl
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urljoin

import requests
import truststore

BASE_URL = "https://service.bjtu.edu.cn/"
TIMEOUT = (8, 20)


class ServiceError(RuntimeError):
    pass


def _number(value, default=0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _date(value, with_time=True):
    if value in (None, "", 0, "0"):
        return "—"
    try:
        stamp = float(value)
        if stamp > 10_000_000_000:
            stamp /= 1000
        pattern = "%Y-%m-%d %H:%M:%S" if with_time else "%Y-%m-%d"
        return datetime.fromtimestamp(stamp).astimezone().strftime(pattern)
    except (TypeError, ValueError, OverflowError, OSError):
        return str(value)


def _mac(value):
    value = str(value or "")
    if not value:
        return "—"
    if "-" in value or ":" in value:
        return value
    return "-".join(value[index:index + 2] for index in range(0, len(value), 2))


class _InlineScripts(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.scripts = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        if tag == "script" and not dict(attrs).get("src"):
            self.current = []

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.current is not None:
            self.scripts.append("".join(self.current))
            self.current = None


def _bootstrap_user(text):
    """Read JSON from the portal's bootstrap script without executing JavaScript.

    The portal can assign a JSON object directly, or pass it to an immediately
    invoked function whose parameter is then assigned to window.user.
    """
    parser = _InlineScripts()
    parser.feed(text)
    scripts = parser.scripts if "<script" in text.lower() else [text]
    decoder = json.JSONDecoder()
    direct = r"\bwindow\s*\.\s*user\s*=\s*(?=\{)"
    wrapped = (r"\(\s*function\s*\(\s*([A-Za-z_$][\w$]*)\s*\)\s*\{"
               r"(?:(?!\(\s*function).)*?\bwindow\s*\.\s*user\s*=\s*\1\s*"
               r"(?:\|\|\s*\{\s*\}\s*)?;"
               r".*?\}\s*\)?\s*\(\s*(?=\{)")
    for script in scripts:
        for pattern in (direct, wrapped):
            for match in re.finditer(pattern, script, re.S):
                try:
                    value, end = decoder.raw_decode(script[match.end():])
                except json.JSONDecodeError:
                    continue
                # Reject a matching prefix followed by executable expressions.
                tail = script[match.end() + end:].lstrip()
                if pattern == wrapped and not tail.startswith(")"):
                    continue
                if pattern == direct and tail and tail[0] not in ";\r\n}":
                    continue
                if isinstance(value, dict) and value.get("userName"):
                    return value
    return {}


class _CampusTLSAdapter(requests.adapters.HTTPAdapter):
    """Let Windows build the chain if the portal omits an intermediate."""

    def init_poolmanager(self, connections, maxsize, block=False, **kwargs):
        kwargs["ssl_context"] = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        super().init_poolmanager(connections, maxsize, block=block, **kwargs)


class SelfService:
    """Authenticate and expose only read operations from the official portal."""

    def __init__(self, username, password):
        self.username = username.strip()
        self.password = password
        self.session = requests.Session()
        # Campus services must use the campus route, just like Portal.login.
        # Inheriting Windows/environment proxies can send this request off campus.
        self.session.trust_env = False
        self.session.mount(BASE_URL, _CampusTLSAdapter())
        self.session.headers.update({"User-Agent": "BJTUAutoLogin/1.2"})

    def close(self):
        self.session.close()

    def _get(self, path, **params):
        response = self.session.get(urljoin(BASE_URL, path), params=params or None,
                                    timeout=TIMEOUT)
        response.raise_for_status()
        return response

    def _login(self):
        page = self._get("login/?302=LI")
        action = re.search(r'<form[^>]+action=["\']([^"\']*?/login/verify[^"\']*)',
                           page.text, re.I)
        if not action:
            raise ServiceError("自助服务平台登录页面格式发生变化，请打开学校平台确认")
        # The site creates verification state when this image endpoint loads,
        # even for accounts where the verification field stays hidden.
        self._get("login/randomCode", t="bjtu-autologin")
        fields = dict(re.findall(
            r'<input[^>]+name=["\']([^"\']+)["\'][^>]*value=["\']([^"\']*)',
            page.text, re.I))
        fields.update(account=self.username,
                      password=hashlib.md5(self.password.encode("utf-8")).hexdigest(),
                      submit="登录")
        response = self.session.post(urljoin(BASE_URL, action.group(1)), data=fields,
                                     timeout=TIMEOUT)
        response.raise_for_status()
        if "/dashboard" not in response.url or re.search(
                r'name=["\']account["\']', response.text, re.I):
            raise ServiceError("自助服务平台登录未通过，请检查已保存的账号密码，或打开学校平台确认是否需要验证码")
        return response

    def _api(self, path, **params):
        try:
            response = self._get(path, **params)
            return response.json()
        except (requests.RequestException, ValueError):
            return []

    @staticmethod
    def _rows(payload):
        if isinstance(payload, dict):
            payload = payload.get("rows", [])
        return payload if isinstance(payload, list) else []

    def fetch(self):
        dashboard = self._login()
        user = _bootstrap_user(dashboard.text)
        if not user:
            raise ServiceError("已登录自助服务平台，但账户数据格式发生变化，暂时无法解析")

        common = dict(pageSize=10, pageNumber=1, sortOrder="DESC")
        online = self._rows(self._api("dashboard/getOnlineList"))
        history = self._rows(self._api("dashboard/getLoginHistory"))
        monthly = self._rows(self._api("bill/getMonthPay", **common, sortName="0",
                                      year=datetime.now().year))
        payments = self._rows(self._api("bill/getPayMent", **common, sortName="0"))
        operations = self._rows(self._api("bill/getOperatorLog", **common, sortName="0"))

        service = user.get("serviceDefault") or {}
        group = user.get("userGroup") or {}
        cycle = re.search(r'label label-default[^>]*>\s*(\d{4}-\d\d-\d\d).*?'
                          r'label label-default[^>]*>\s*(\d{4}-\d\d-\d\d)',
                          dashboard.text, re.S)
        cycle_start, cycle_end = cycle.groups() if cycle else ("—", "—")

        return {
            "success": True,
            "fetched_at": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S"),
            "account": {
                "username": str(user.get("userName") or self.username),
                "real_name": html.unescape(str(user.get("userRealName") or "")),
                "status": "正常" if user.get("useFlag") == 1 else "停机",
                "plan": str(service.get("defaultName") or group.get("userGroupName") or "—"),
                "plan_detail": str(service.get("extend") or group.get("userGroupDescription") or ""),
                "billing": {0: "包月", 1: "时长", 2: "流量", 3: "包月"}.get(
                    user.get("payStyle"), "—"),
                "cycle_start": cycle_start, "cycle_end": cycle_end,
            },
            "metrics": {"used_minutes": int(_number(user.get("useTime"))),
                        "used_flow": round(_number(user.get("useFlow")), 3),
                        "balance": round(_number(user.get("leftMoney")), 4)},
            "online": [{"login_time": _date(row.get("loginTime")),
                        "ip": str(row.get("ip") or "—"), "mac": _mac(row.get("mac")),
                        "minutes": round(_number(row.get("useTime")) / 60),
                        "flow": round((_number(row.get("downFlow")) +
                                       _number(row.get("upFlow"))) / 1024, 3),
                        "host": str(row.get("hostName") or "—"),
                        "terminal": str(row.get("terminalType") or "—").lstrip("#")}
                       for row in online if isinstance(row, dict)],
            "history": [self._history(row) for row in history if isinstance(row, list)],
            "monthly": [{"start": _date(row[0], False), "end": _date(row[1], False),
                         "plan": row[2], "rent": row[3], "usage_cost": row[4],
                         "minutes": row[5], "flow": row[6]}
                        for row in monthly if isinstance(row, list) and len(row) >= 7],
            "payments": [self._dated_list(row) for row in payments if isinstance(row, list)],
            "operations": [self._dated_list(row) for row in operations if isinstance(row, list)],
        }

    @staticmethod
    def _history(row):
        def get(index, default="—"):
            return row[index] if len(row) > index and row[index] not in (None, "") else default

        return {"login_time": _date(get(0)), "logout_time": _date(get(1)),
                "ip": str(get(2)), "mac": _mac(get(3)), "minutes": get(4),
                "flow": get(5), "billing": {1: "时长", 2: "流量", 3: "包月"}.get(get(6, 0), "—"),
                "cost": get(7), "host": str(get(8)), "terminal": str(get(9)).lstrip("#")}

    @staticmethod
    def _dated_list(row):
        result = list(row)
        if result:
            result[0] = _date(result[0])
        return result

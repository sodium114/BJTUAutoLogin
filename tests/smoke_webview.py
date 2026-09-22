"""Opt-in WebView2 integration check with a fake, offline bridge.

Run: python tests/smoke_webview.py
No real credentials, system settings, network calls or user logs are used.
"""
import base64
import json
import os
from pathlib import Path
import threading
import time

import webview

ROOT = Path(__file__).resolve().parents[1]
result = {"passed": False}


class FakeApi:
    account_calls = 0

    def load_config(self):
        return {"username": "demo-student", "password": "demo-password",
                "auto_reconnect": True, "check_interval": 60}

    def check_autostart(self):
        return False

    def get_status(self):
        return {"wifi_connected": True, "wifi_ssid": "BJTU (test)",
                "net_connected": True, "checked_at": time.time(),
                "auto_reconnect": True, "check_interval": 60}

    def get_logs(self):
        return ["[2026-09-20 12:00:00] 认证成功：离线测试",
                '[2026-09-20 12:00:01] <img src=x onerror="alert(1)">']

    def get_account_data(self):
        self.account_calls += 1
        time.sleep(0.2)
        if self.account_calls == 2:
            return {"success": False, "message": "连接自助服务平台超时，请确认校园网连接后重新读取"}
        return {"success": True, "fetched_at": "2026-09-21 12:00:00",
                "metrics": {"used_minutes": 1234, "used_flow": 5678.9, "balance": 20.0},
                "account": {"username": "demo-student", "real_name": "测试用户",
                            "status": "正常", "plan": "测试套餐", "plan_detail": "",
                            "billing": "包月", "cycle_start": "2026-09-01",
                            "cycle_end": "2026-10-01"},
                "online": [{"login_time": "2026-09-21 10:00:00", "ip": "10.0.0.1",
                            "mac": "AA-BB-CC-DD-EE-FF", "minutes": 10, "flow": 1.25,
                            "host": "test-pc", "terminal": "PC"}],
                "history": [{"login_time": "2026-09-21 09:00:00",
                             "logout_time": "2026-09-21 09:10:00", "ip": "192.0.2.1",
                             "mac": "AA-BB-CC-DD-EE-FF", "minutes": 10,
                             "flow": 123.5, "billing": "包月", "cost": 0}],
                "monthly": [], "payments": [],
                "operations": []}

    def save_config(self, username, password):
        return False

    def set_auto_reconnect(self, enabled):
        return False

    def set_autostart(self, enabled):
        return False

    def login(self, username, password):
        time.sleep(0.2)
        return {"success": False, "message": "测试认证失败", "online": False}


def wait_for(window, expression):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        if window.evaluate_js(expression):
            return
        time.sleep(0.1)
    raise AssertionError("WebView condition timed out: " + expression)


def check_layout(window):
    from System import Action

    measurements = []
    for width, height in [(1080, 820), (1060, 775), (1280, 720),
                          (780, 650), (900, 650), (1440, 900)]:
        # Emulate the actual CSS viewport; hidden native windows can defer resize.
        pending = []
        window.native.Invoke(Action(lambda: pending.append(
            window.native.browser.webview.CoreWebView2.CallDevToolsProtocolMethodAsync(
                "Emulation.setDeviceMetricsOverride", json.dumps({
                    "width": width, "height": height,
                    "deviceScaleFactor": 1, "mobile": False,
                })))))
        pending[0].Wait()
        wait_for(window, f"innerWidth === {width} && innerHeight === {height}")
        layout = window.evaluate_js("""(() => {
            const visible = [...document.querySelectorAll(
                '.titlebar, .page-heading, .connection-banner, .account-panel, '
                + '.network-panel, .settings-panel, .log-panel, footer, '
                + '#loginBtn, #saveBtn, #feedback, #autoStart, #openMis, .guide-note'
            )].filter(el => el.getClientRects().length);
            return {
                width: innerWidth, height: innerHeight,
                scrollWidth: document.documentElement.scrollWidth,
                scrollHeight: document.documentElement.scrollHeight,
                outside: visible.filter(el => {
                    const r = el.getBoundingClientRect();
                    return r.top < 0 || r.left < 0 || r.bottom > innerHeight + 1
                        || r.right > innerWidth + 1;
                }).map(el => { const r=el.getBoundingClientRect(); return {name:el.id || el.className || el.tagName,left:r.left,top:r.top,right:r.right,bottom:r.bottom}; }),
                logHeight: document.getElementById('logContent')?.clientHeight ?? 24
            };
        })()""")
        assert layout["scrollHeight"] <= layout["height"] + 1, layout
        assert layout["scrollWidth"] <= layout["width"] + 1, layout
        assert not layout["outside"], layout
        assert layout["logHeight"] >= 24, layout
        measurements.append(layout)
        if os.environ.get("BJTU_LAYOUT_SCREENSHOTS") and width in (1080, 780):
            captures = []
            window.native.Invoke(Action(lambda: captures.append(
                window.native.browser.webview.CoreWebView2.CallDevToolsProtocolMethodAsync(
                    "Page.captureScreenshot", '{"format":"png"}'))))
            captures[0].Wait()
            page = window.evaluate_js("location.pathname.split('/').pop().replace('.html', '')")
            output = ROOT / "test-results" / f"{page}-{width}x{height}.png"
            output.parent.mkdir(exist_ok=True)
            output.write_bytes(base64.b64decode(json.loads(str(captures[0].Result))["data"]))
    return measurements


def exercise(window):
    try:
        wait_for(window, "document.getElementById('studentId').value === 'demo-student'")
        wait_for(window, "document.getElementById('connectionTitle').textContent === '网络已连接'")
        assert window.evaluate_js("document.querySelectorAll('#logContent img').length") == 0
        assert "<img" in window.evaluate_js("document.getElementById('logContent').textContent")
        window.evaluate_js("document.getElementById('saveBtn').click()")
        wait_for(window, "document.getElementById('feedback').textContent.includes('保存失败')")
        window.evaluate_js("document.getElementById('autoStart').click()")
        wait_for(window, "!document.getElementById('autoStart').disabled")
        assert not window.evaluate_js("document.getElementById('autoStart').checked")
        window.evaluate_js("document.getElementById('loginForm').requestSubmit()")
        wait_for(window, "document.getElementById('feedback').textContent === '测试认证失败'")
        wait_for(window, "!document.getElementById('loginBtn').disabled")
        result["overview_layouts"] = check_layout(window)
        # Same-length logs must update; untrusted text must remain text.
        window.evaluate_js("renderLogs(['[2026-09-20 12:00:02] first', '[2026-09-20 12:00:03] latest'])")
        assert "latest" in window.evaluate_js("document.getElementById('logContent').textContent")
        window.load_url((ROOT / "src/web/recharge.html").as_uri())
        wait_for(window, "document.getElementById('openMis') !== null")
        assert window.evaluate_js("document.querySelectorAll('.guide-icon svg, a[href=\"./recharge.html\"] svg').length") == 2
        assert "微信扫一扫进行充值" in window.evaluate_js("document.body.textContent")
        assert window.evaluate_js("document.querySelector('.recharge-qr img').complete")
        result["recharge_layouts"] = check_layout(window)
        window.load_url((ROOT / "src/web/account.html").as_uri())
        wait_for(window, "document.getElementById('usedMinutes').textContent === '1234'")
        wait_for(window, "!document.getElementById('refreshAccount').disabled")
        assert window.evaluate_js("document.querySelectorAll('#serviceTable img').length") == 0
        window.evaluate_js("document.querySelector('[data-tab=history]').click()")
        assert window.evaluate_js("document.getElementById('tableTitle').textContent") == '上网记录'
        assert window.evaluate_js("document.getElementById('tableCount').textContent") == '1 条'
        assert '192.0.2.1' in window.evaluate_js("document.getElementById('serviceTable').textContent")
        assert '包月' in window.evaluate_js("document.getElementById('serviceTable').textContent")
        assert window.evaluate_js("document.querySelector('[data-tab=recent]') === null")
        window.evaluate_js("load(); load(); window.dispatchEvent(new Event('pywebviewready'))")
        wait_for(window, "!document.getElementById('refreshAccount').disabled")
        assert "超时" in window.evaluate_js("document.getElementById('accountFeedback').textContent")
        assert "上次数据" in window.evaluate_js("document.getElementById('serviceState').textContent")
        window.evaluate_js("document.getElementById('refreshAccount').click()")
        wait_for(window, "document.getElementById('serviceState').textContent === '只读查询 · 已更新'")
        window.evaluate_js("renderSummary({metrics: {balance: null}})")
        assert window.evaluate_js("document.getElementById('balance').textContent") == '—'
        window.evaluate_js("renderSummary(accountData)")
        result["account_layouts"] = check_layout(window)
        window.load_url((ROOT / "src/web/index.html").as_uri())
        wait_for(window, "document.getElementById('studentId').value === 'demo-student'")
        result["passed"] = True
        result["checks"] = ["real Python-JS bridge", "config fill", "network status",
                            "safe log rendering", "save failure", "toggle rollback",
                            "login failure and button recovery", "same-length logs",
                            "recharge page and return", "account data and table",
                            "SVG recharge icons", "account request deduplication",
                            "account timeout and retry", "null balance rendering",
                            "six window sizes without page overflow"]
    except Exception as error:
        result["error"] = str(error)
    finally:
        window.destroy()


if __name__ == "__main__":
    window = webview.create_window("BJTU offline integration test",
                                  (ROOT / "src/web/index.html").as_uri(),
                                  js_api=FakeApi(), hidden=True, width=1080, height=820)
    watchdog = threading.Timer(50, window.destroy)
    watchdog.daemon = True
    watchdog.start()
    webview.start(exercise, window, gui="edgechromium", debug=False)
    watchdog.cancel()
    print(json.dumps(result, ensure_ascii=False))
    raise SystemExit(0 if result["passed"] else 1)

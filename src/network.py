"""Network probes; a captive-portal redirect is not Internet connectivity."""
import locale
import subprocess
import sys
from urllib.parse import urlsplit

import requests


def is_online(url):
    if urlsplit(url).scheme != "https":
        return False
    try:
        with requests.get(url, timeout=(3, 5), allow_redirects=False,
                          stream=True) as response:
            return 200 <= response.status_code < 300
    except requests.RequestException:
        return False


def get_wifi_ssid():
    """Query Windows once per check; Ethernet does not depend on this result."""
    if sys.platform != "win32":
        return ""
    try:
        result = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"], capture_output=True,
            text=True, encoding=locale.getpreferredencoding(False),
            errors="replace", timeout=5, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if result.returncode != 0:
            return ""
        for line in result.stdout.splitlines():
            key, separator, value = line.partition(":")
            if separator and key.strip() == "SSID":
                return value.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return ""


def is_wifi_connected():
    return bool(get_wifi_ssid())

"""Configuration, paths and automatic proxy discovery."""
from __future__ import annotations

import json
import os
import platform
import socket
import subprocess
import sys
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import requests

APP_NAME = "colab-client"

# Public OAuth client from googlecolab/google-colab-cli (Apache-2.0).
# This is the same client ID used by `gcloud auth application-default login`.
OAUTH_CLIENT_CONFIG = {
    "installed": {
        "client_id": "764086051850-6qr4p6gpi6hn506pt8ejuq83di341hur.apps.googleusercontent.com",
        "project_id": "colab-cli",
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
        "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
        "client_secret": "d-FL95Q19q7MQmFpd7hHD0Ty",
        "redirect_uris": ["http://localhost"],
    }
}

PUBLIC_SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.profile",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/cloud-platform",
    "https://www.googleapis.com/auth/colaboratory",
    "https://www.googleapis.com/auth/drive.file",
]

COLAB_DOMAIN = "https://colab.research.google.com"
TUNNEL_PREFIX = "/tun/m"
XSSI_PREFIX = ")]}'\n"


def config_dir() -> Path:
    """Platform-appropriate config directory."""
    env = os.environ.get("COLAB_CLIENT_HOME")
    if env:
        return Path(env).expanduser()
    system = platform.system()
    if system == "Windows":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / APP_NAME
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / APP_NAME


class Config:
    def __init__(self, home: Optional[Path] = None):
        self.home = Path(home) if home else config_dir()
        self.home.mkdir(parents=True, exist_ok=True)
        self.token_file = self.home / "token.json"
        self.state_file = self.home / "runtime.json"
        self.settings_file = self.home / "settings.json"

    def load_settings(self) -> dict:
        if self.settings_file.exists():
            try:
                return json.loads(self.settings_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {}

    def save_settings(self, data: dict) -> None:
        self.settings_file.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def load_state(self) -> dict:
        if self.state_file.exists():
            try:
                return json.loads(self.state_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {}

    def save_state(self, state: dict) -> None:
        self.state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")

    def clear_state(self) -> None:
        self.state_file.unlink(missing_ok=True)

    def save_token(self, token_json: str) -> None:
        self.token_file.write_text(token_json, encoding="utf-8")

    def load_token_info(self) -> Optional[dict]:
        if not self.token_file.exists():
            return None
        try:
            return json.loads(self.token_file.read_text(encoding="utf-8"))
        except Exception:
            return None

    def clear_token(self) -> None:
        self.token_file.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Proxy discovery
# ---------------------------------------------------------------------------

PROBE_URL = "https://accounts.google.com/"
COMMON_PORTS = [7890, 10809, 1080, 8080, 8888, 1087, 33210, 20171, 7897, 7891, 2080, 2087]
PROBE_TIMEOUT = 5.0


def _proxy_from_env() -> list[str]:
    out = []
    for key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        val = os.environ.get(key)
        if val and val not in out:
            out.append(val)
    return out


def _proxy_from_windows_registry() -> list[str]:
    if platform.system() != "Windows":
        return []
    out = []
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings",
        )
        try:
            enable, _ = winreg.QueryValueEx(key, "ProxyEnable")
            server, _ = winreg.QueryValueEx(key, "ProxyServer")
            if enable and server:
                if "=" in server:  # per-protocol form "http=host:port;https=host:port"
                    for part in server.split(";"):
                        if "=" in part:
                            proto, addr = part.split("=", 1)
                            if proto in ("http", "https"):
                                out.append(addr if "://" in addr else f"http://{addr}")
                else:
                    out.append(server if "://" in server else f"http://{server}")
        finally:
            winreg.CloseKey(key)
    except Exception:
        pass
    return out


def _proxy_from_macos() -> list[str]:
    if platform.system() != "Darwin":
        return []
    out = []
    try:
        text = subprocess.run(
            ["scutil", "--proxy"], capture_output=True, text=True, timeout=3
        ).stdout
        host = port = None
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("HTTPProxy :"):
                host = line.split(":", 1)[1].strip()
            elif line.startswith("HTTPPort :"):
                port = line.split(":", 1)[1].strip()
        if host and port:
            out.append(f"http://{host}:{port}")
    except Exception:
        pass
    return out


def _proxy_from_common_ports() -> list[str]:
    out = []
    for port in COMMON_PORTS:
        sock = socket.socket()
        sock.settimeout(0.3)
        try:
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                out.append(f"http://127.0.0.1:{port}")
        finally:
            sock.close()
    return out


def candidate_proxies() -> list[str]:
    """Collect candidate proxies in priority order, de-duplicated."""
    out: list[str] = []
    for group in (
        _proxy_from_env(),
        _proxy_from_windows_registry(),
        _proxy_from_macos(),
        _proxy_from_common_ports(),
    ):
        for item in group:
            if item not in out:
                out.append(item)
    return out


def _probe(proxy: Optional[str]) -> bool:
    proxies = None
    if proxy:
        parsed = urlparse(proxy)
        scheme = parsed.scheme or "http"
        proxies = {"http": proxy, "https": proxy if scheme == "https" else proxy}
    try:
        with requests.Session() as s:
            s.trust_env = False
            if proxies:
                s.proxies.update(proxies)
            r = s.get(PROBE_URL, timeout=PROBE_TIMEOUT)
            # Any HTTP response means the network path works; auth status is irrelevant.
            return r.status_code > 0
    except Exception:
        return False


def detect_proxy(verbose: bool = False) -> Optional[str]:
    """Return a working proxy URL, or None if direct connection works.

    Order: explicit env/registry proxies -> common local ports -> direct.
    The first candidate that can reach a Google endpoint wins.
    """
    candidates = candidate_proxies()
    for proxy in candidates:
        if _probe(proxy):
            if verbose:
                print(f"[proxy] selected {proxy}", file=sys.stderr)
            return proxy
    if _probe(None):
        if verbose:
            print("[proxy] direct connection works", file=sys.stderr)
        return None
    if verbose:
        print("[proxy] no working proxy found", file=sys.stderr)
    return None

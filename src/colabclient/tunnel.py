"""Colab tunnel API client (colab.research.google.com/tun/m/*)."""
from __future__ import annotations

import json
import uuid
from typing import Any, Optional

import requests

from .config import COLAB_DOMAIN, TUNNEL_PREFIX, XSSI_PREFIX, Config, detect_proxy
from .auth import get_credentials


def strip_xssi(text: str) -> str:
    return text[len(XSSI_PREFIX):] if text.startswith(XSSI_PREFIX) else text


class TunnelClient:
    """HTTP client for the Colab tunnel API used by the official CLI."""

    def __init__(
        self,
        config: Optional[Config] = None,
        *,
        proxy: Optional[str] = None,
        auto_proxy: bool = True,
        verbose: bool = False,
    ):
        self.config = config or Config()
        self.verbose = verbose
        self.proxy = proxy
        if proxy is None and auto_proxy:
            self.proxy = detect_proxy(verbose=verbose)

        creds = get_credentials(self.config, verbose=verbose)
        self.session = requests.Session()
        self.session.trust_env = False
        self.session.headers.update({
            "Authorization": f"Bearer {creds.token}",
            "Accept": "application/json",
            "X-Colab-Client-Agent": "colab-client",
        })
        if self.proxy:
            self.session.proxies.update({"http": self.proxy, "https": self.proxy})

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[dict] = None,
        headers: Optional[dict] = None,
        body: Optional[bytes] = None,
        timeout: int = 90,
    ) -> Any:
        p = dict(params or {})
        p["authuser"] = "0"
        url = COLAB_DOMAIN + TUNNEL_PREFIX + path
        resp = self.session.request(
            method, url, params=p, headers=headers, data=body, timeout=timeout
        )
        if not resp.ok:
            raise RuntimeError(f"{method} {path} -> HTTP {resp.status_code}: {resp.text[:600]}")
        text = strip_xssi(resp.text)
        return json.loads(text) if text.strip() else {}

    def get(self, path: str, params: Optional[dict] = None, timeout: int = 90) -> Any:
        return self._request("GET", path, params=params, timeout=timeout)

    def post(self, path: str, xsrf: str, params: Optional[dict] = None, timeout: int = 180) -> Any:
        return self._request(
            "POST", path, params=params,
            headers={"X-Goog-Colab-Token": xsrf}, body=b"{}", timeout=timeout,
        )

    # -- public API ---------------------------------------------------------

    def quota(self) -> dict:
        """Account compute balance and hardware eligibility."""
        return self.get("/ccu-info")

    def assignments(self) -> list[dict]:
        """List active runtime assignments."""
        data = self.get("/assignments")
        return data.get("assignments", []) if isinstance(data, dict) else []

    def assign(
        self,
        accelerator: str = "T4",
        variant: str = "GPU",
        *,
        high_mem: bool = False,
    ) -> dict:
        """Allocate a new runtime. Returns runtime info dict."""
        nbh = str(uuid.uuid4())
        # Official mapping: uuid_to_web_safe_base64
        key = nbh.replace("-", "_") + "." * (44 - len(nbh))
        params: dict[str, Any] = {"nbh": key, "variant": variant}
        if accelerator and accelerator.upper() != "NONE":
            params["accelerator"] = accelerator.upper()
        if high_mem:
            params["shape"] = "hm"

        resp = self.get("/assign", params, timeout=120)
        if isinstance(resp, dict) and "token" in resp:
            resp = self.post("/assign", resp["token"], params, timeout=240)
        self.config.save_state(resp)
        return resp

    def release(self, endpoint: Optional[str] = None) -> dict:
        """Release an assigned runtime."""
        state = self.config.load_state()
        ep = endpoint or state.get("endpoint")
        if not ep:
            assignments = self.assignments()
            if assignments:
                ep = assignments[0].get("endpoint")
        if not ep:
            raise RuntimeError("No active runtime to release.")

        resp = self.get(f"/unassign/{ep}")
        token = resp.get("token", "") if isinstance(resp, dict) else ""
        result = self.post(f"/unassign/{ep}", token)
        if not endpoint:
            self.config.clear_state()
        return result or {"released": ep}

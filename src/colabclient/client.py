"""High-level unified client facade."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from .config import Config, detect_proxy
from .auth import get_credentials, logout
from .tunnel import TunnelClient
from . import runtime as runtime_module


class ColabClient:
    """Unified interface for Colab quota, runtimes, execution and files."""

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
        self.tunnel = TunnelClient(
            self.config, proxy=proxy, auto_proxy=auto_proxy, verbose=verbose
        )
        self._runtime_info: Optional[dict] = None

    # -- account ------------------------------------------------------------
    def quota(self) -> dict:
        return self.tunnel.quota()

    def login(self) -> None:
        get_credentials(self.config, login=True, verbose=self.verbose)

    def logout(self) -> None:
        logout(self.config)

    # -- runtimes -----------------------------------------------------------
    def assignments(self) -> list[dict]:
        return self.tunnel.assignments()

    def assign(
        self,
        accelerator: str = "T4",
        variant: str = "GPU",
        *,
        high_mem: bool = False,
    ) -> dict:
        info = self.tunnel.assign(accelerator, variant, high_mem=high_mem)
        self._runtime_info = info
        return info

    def release(self, endpoint: Optional[str] = None) -> dict:
        result = self.tunnel.release(endpoint)
        self._runtime_info = None
        return result

    def runtime_info(self) -> dict:
        if self._runtime_info:
            return self._runtime_info
        info = self.config.load_state().get("runtimeProxyInfo")
        if info:
            return info
        assignments = self.tunnel.assignments()
        if not assignments:
            raise RuntimeError("No active runtime. Call assign() first.")
        info = assignments[0]["runtimeProxyInfo"]
        self.config.save_state(assignments[0])
        return info

    # -- execution & files --------------------------------------------------
    def execute(self, code: str) -> dict:
        return runtime_module.execute(
            code, config=self.config, runtime_info=self.runtime_info()
        )

    def execute_text(self, code: str) -> str:
        return runtime_module.format_reply(self.execute(code))

    def upload(self, local_path: str | Path, remote_path: Optional[str] = None) -> str:
        return runtime_module.upload(
            local_path, remote_path, config=self.config, runtime_info=self.runtime_info()
        )

    def download(self, remote_path: str, local_path: str | Path) -> str:
        return runtime_module.download(
            remote_path, local_path, config=self.config, runtime_info=self.runtime_info()
        )

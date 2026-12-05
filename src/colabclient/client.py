"""High-level unified client facade."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from .config import Config, detect_proxy
from .auth import get_credentials, logout
from .tunnel import TunnelClient
from .history import HistoryStore, human_duration
from . import runtime as runtime_module


class ColabClient:
    """Unified interface for Colab quota, runtimes, execution, files and history."""

    def __init__(
        self,
        config: Optional[Config] = None,
        *,
        proxy: Optional[str] = None,
        auto_proxy: bool = True,
        verbose: bool = False,
        session: Optional[str] = None,
    ):
        self.config = config or Config()
        self.verbose = verbose
        self.tunnel = TunnelClient(
            self.config, proxy=proxy, auto_proxy=auto_proxy, verbose=verbose
        )
        self._runtime_info: Optional[dict] = None
        self.history = HistoryStore(self.config, session)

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
        resp = self.tunnel.assign(accelerator, variant, high_mem=high_mem)
        proxy_info = resp.get("runtimeProxyInfo", resp) if isinstance(resp, dict) else resp
        if not isinstance(proxy_info, dict) or "token" not in proxy_info:
            raise RuntimeError(f"Unexpected assign response: {str(resp)[:300]}")
        self._runtime_info = proxy_info
        state = {**self.config.load_state(), **resp, "runtimeProxyInfo": proxy_info,
                 "session_id": self.history.session,
                 "session_started_at": resp.get("started_at") or self.config.load_state().get("session_started_at")}
        self.config.save_state(state)
        self.history.session_started(resp.get("endpoint", ""), accelerator)
        return resp

    def release(self, endpoint: Optional[str] = None) -> dict:
        result = self.tunnel.release(endpoint)
        self.history.session_ended(endpoint=endpoint)
        self._runtime_info = None
        return result

    def runtime_info(self) -> dict:
        if self._runtime_info:
            return self._runtime_info
        info = self.config.load_state().get("runtimeProxyInfo")
        if info:
            self._runtime_info = info
            return info
        assignments = self.tunnel.assignments()
        if not assignments:
            raise RuntimeError("No active runtime. Call assign() first.")
        item = assignments[0]
        self.config.save_state({**self.config.load_state(), **item})
        self._runtime_info = item["runtimeProxyInfo"]
        return self._runtime_info

    def status(self) -> dict:
        """Full status: quota, runtime, and timing statistics."""
        state = self.config.load_state()
        info = None
        try:
            info = self.runtime_info()
        except RuntimeError:
            pass
        stats = self.history.stats()
        return {
            "active": bool(info),
            "endpoint": state.get("endpoint") or (info or {}).get("endpoint"),
            "accelerator": state.get("accelerator") or stats.get("accelerator"),
            "uptime": stats["uptime_human"],
            "uptime_seconds": stats["uptime_seconds"],
            "idle": stats["idle_human"],
            "idle_seconds": stats["idle_seconds"],
            "last_command_at": stats["last_command_at"],
            "last_command_ago": stats["last_command_ago"],
            "last_command": stats["last_command"],
            "command_count": stats["command_count"],
            "total_execution_seconds": stats["total_execution_seconds"],
            "session": stats["session"],
            "quota": self.quota(),
        }

    def usage(self) -> dict:
        data = self.quota()
        return {
            "current_balance": data.get("currentBalance"),
            "consumption_rate_hourly": data.get("consumptionRateHourly"),
            "free_quota": data.get("freeCcuQuotaInfo"),
            "assignments_count": data.get("assignmentsCount"),
        }

    # -- Jupyter sessions ---------------------------------------------------
    def sessions(self) -> list[dict]:
        return runtime_module.list_sessions(self.runtime_info())

    def create_session(self, name: str = "colabclient") -> dict:
        return runtime_module.create_session(self.runtime_info(), name)

    def delete_session(self, session_id: str) -> dict:
        return runtime_module.delete_session(self.runtime_info(), session_id)

    def kernels(self) -> list[dict]:
        return runtime_module.list_kernels(self.runtime_info())

    # -- execution & files --------------------------------------------------
    def execute(self, code: str) -> dict:
        return runtime_module.execute(
            code, config=self.config,
            runtime_info=self.runtime_info(), history=self.history,
        )

    def execute_text(self, code: str) -> str:
        return runtime_module.format_reply(self.execute(code))

    def upload(self, local_path: str | Path, remote_path: Optional[str] = None) -> str:
        return runtime_module.upload(
            local_path, remote_path, config=self.config,
            runtime_info=self.runtime_info(), history=self.history,
        )

    def download(self, remote_path: str, local_path: str | Path) -> str:
        return runtime_module.download(
            remote_path, local_path, config=self.config,
            runtime_info=self.runtime_info(), history=self.history,
        )

    def ls(self, path: str = "/content") -> dict:
        return runtime_module.ls(path, runtime_info=self.runtime_info())

    def cat(self, path: str) -> str:
        return runtime_module.cat(path, runtime_info=self.runtime_info())

    def rm(self, path: str, *, recursive: bool = False) -> str:
        return runtime_module.rm(path, recursive=recursive, runtime_info=self.runtime_info())

    def edit(self, path: str, content: str) -> str:
        return runtime_module.edit(path, content, runtime_info=self.runtime_info())

    def shell(self, command: str) -> str:
        return runtime_module.shell(command, runtime_info=self.runtime_info())

    def install(self, packages: list[str]) -> str:
        return runtime_module.install(packages, runtime_info=self.runtime_info())

    def drivemount(self, path: str = "/content/drive") -> str:
        return runtime_module.mount_drive(path, runtime_info=self.runtime_info())

    def runtime_details(self) -> str:
        return runtime_module.runtime_info_text(self.runtime_info())

    def url(self) -> str:
        endpoint = self.config.load_state().get("endpoint", "")
        if not endpoint:
            assignments = self.assignments()
            if assignments:
                endpoint = assignments[0].get("endpoint", "")
        return runtime_module.colab_url(self.runtime_info(), endpoint)

    # -- history ------------------------------------------------------------
    def stats(self) -> dict:
        return self.history.stats()

    def history_events(self) -> list[dict]:
        return self.history.events()

    def log(self, path: str, fmt: Optional[str] = None) -> str:
        return str(self.history.save(path, fmt))

    def export_log(self, fmt: str = "md") -> str:
        return self.history.export(fmt)

    def sessions_history(self) -> list[str]:
        return self.history.all_sessions()

    def note(self, text: str) -> dict:
        return self.history.note(text)

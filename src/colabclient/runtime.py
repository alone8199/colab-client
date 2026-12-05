"""Runtime execution: Jupyter kernel code execution and file transfer."""
from __future__ import annotations

import base64
import json
import platform
from pathlib import Path
from typing import Any, Optional

from jupyter_kernel_client import JupyterKernelClient, JupyterSubprotocol

from .config import Config
from .tunnel import TunnelClient


def _pystr(value: str) -> str:
    """Render a Python string literal safely for generated kernel code."""
    return json.dumps(value, ensure_ascii=False)


def _normalize_remote(path: str) -> str:
    """Fix POSIX paths rewritten by MSYS2/Git Bash on Windows.

    Git Bash converts ``/content/x.txt`` into e.g.
    ``D:/git/root/content/x.txt`` when passed as a CLI argument. Colab paths
    are always POSIX, so recover the POSIX portion.
    """
    if platform.system() == "Windows":
        for prefix in ("/content/", "/home/", "/tmp/", "/mnt/"):
            idx = path.find(prefix)
            if idx != -1:
                return path[idx:]
    return path


def _kernel_client(info: dict) -> JupyterKernelClient:
    token = info["token"]
    client = JupyterKernelClient(
        server_url=info["url"],
        token=token,
        client_kwargs={
            "subprotocol": JupyterSubprotocol.DEFAULT,
            "extra_params": {"colab-runtime-proxy-token": token},
        },
        headers={
            "X-Colab-Client-Agent": "colabclient",
            "X-Colab-Runtime-Proxy-Token": token,
        },
    )
    client._own_kernel = False
    return client


def execute(
    code: str,
    *,
    config: Optional[Config] = None,
    runtime_info: Optional[dict] = None,
    client: Optional[TunnelClient] = None,
) -> dict:
    """Execute Python code on a runtime. Returns kernel reply dict."""
    cfg = config or Config()
    info = runtime_info or cfg.load_state().get("runtimeProxyInfo")
    if not info:
        if client is None:
            client = TunnelClient(cfg)
        assignments = client.assignments()
        if not assignments:
            raise RuntimeError("No active runtime. Allocate one with `assign` first.")
        info = assignments[0]["runtimeProxyInfo"]
        cfg.save_state(assignments[0])

    kernel = _kernel_client(info)
    kernel.start()
    try:
        reply = kernel.execute(code)
    finally:
        kernel.stop()
    return reply or {}


def format_reply(reply: dict) -> str:
    """Render a kernel reply as plain text."""
    lines: list[str] = []
    for out in reply.get("outputs", []):
        kind = out.get("output_type")
        if kind == "stream":
            lines.append(out.get("text", ""))
        elif kind == "execute_result":
            data = out.get("data", {})
            lines.append(data.get("text/plain", ""))
        elif kind == "display_data":
            data = out.get("data", {})
            text = data.get("text/plain")
            if text:
                lines.append(text)
            elif "image/png" in data:
                lines.append("[image/png output]")
        elif kind == "error":
            lines.append("\n".join(out.get("traceback", [])) or out.get("evalue", "error"))
    status = reply.get("status", "?")
    return "".join(lines) + (f"\n[status: {status}]" if status != "ok" else "")


def upload(
    local_path: str | Path,
    remote_path: Optional[str] = None,
    *,
    config: Optional[Config] = None,
    runtime_info: Optional[dict] = None,
) -> str:
    """Upload a local file to the runtime via base64-encoded kernel code."""
    local = Path(local_path)
    if not local.is_file():
        raise FileNotFoundError(str(local))
    remote = _normalize_remote(str(remote_path or f"/content/{local.name}"))
    data = base64.b64encode(local.read_bytes()).decode("ascii")
    code = (
        "import base64, pathlib\n"
        f"_p = pathlib.Path({_pystr(remote)})\n"
        "_p.parent.mkdir(parents=True, exist_ok=True)\n"
        f"_p.write_bytes(base64.b64decode({_pystr(data)}))\n"
        f"print(f'uploaded {{_p}} ({{_p.stat().st_size}} bytes)')"
    )
    reply = execute(code, config=config, runtime_info=runtime_info)
    return format_reply(reply)


def download(
    remote_path: str,
    local_path: str | Path,
    *,
    config: Optional[Config] = None,
    runtime_info: Optional[dict] = None,
) -> str:
    """Download a file from the runtime via base64-encoded kernel code."""
    local = Path(local_path)
    local.parent.mkdir(parents=True, exist_ok=True)
    remote = _normalize_remote(remote_path)
    code = (
        "import base64, pathlib\n"
        f"_p = pathlib.Path({_pystr(remote)})\n"
        "if not _p.is_file(): raise FileNotFoundError(str(_p))\n"
        "print('COLAB_B64_BEGIN')\n"
        "print(base64.b64encode(_p.read_bytes()).decode('ascii'))\n"
        "print('COLAB_B64_END')"
    )
    reply = execute(code, config=config, runtime_info=runtime_info)
    text = format_reply(reply)
    if "COLAB_B64_BEGIN" not in text or "COLAB_B64_END" not in text:
        raise RuntimeError(f"Unexpected download response: {text[:500]}")
    payload = text.split("COLAB_B64_BEGIN", 1)[1].split("COLAB_B64_END", 1)[0]
    encoded = "".join(payload.split())
    local.write_bytes(base64.b64decode(encoded))
    return f"downloaded {remote_path} -> {local} ({local.stat().st_size} bytes)"

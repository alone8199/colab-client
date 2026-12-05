"""Runtime execution: Jupyter sessions, code execution, files, shell and Drive."""
from __future__ import annotations

import base64
import json
import platform
import time
from pathlib import Path
from typing import Any, Optional

import requests
from jupyter_kernel_client import JupyterKernelClient, JupyterSubprotocol

from .config import Config
from .tunnel import TunnelClient


def _pystr(value: str) -> str:
    """Render a Python string literal safely for generated kernel code."""
    return json.dumps(value, ensure_ascii=False)


def _normalize_remote(path: str) -> str:
    """Fix POSIX paths rewritten by MSYS2/Git Bash on Windows."""
    if platform.system() == "Windows":
        for prefix in ("/content", "/home", "/tmp", "/mnt"):
            idx = path.find(prefix)
            if idx != -1:
                candidate = path[idx:]
                if candidate == prefix or candidate.startswith(prefix + "/"):
                    return candidate
    return path


def runtime_http(info: dict, path: str, *, method: str = "GET",
                 payload: Optional[dict] = None, timeout: int = 60) -> Any:
    """Call the runtime's Jupyter HTTP API (sessions, kernels, contents)."""
    token = info["token"]
    headers = {
        "Authorization": token,
        "X-Colab-Client-Agent": "colab-client",
        "X-Colab-Runtime-Proxy-Token": token,
    }
    url = info["url"].rstrip("/") + path
    resp = requests.request(method, url, headers=headers, json=payload, timeout=timeout)
    if not resp.ok:
        raise RuntimeError(f"{method} {path} -> HTTP {resp.status_code}: {resp.text[:400]}")
    if not resp.text.strip():
        return {}
    try:
        return resp.json()
    except ValueError:
        return resp.text


def _kernel_client(info: dict, session_id: Optional[str] = None) -> JupyterKernelClient:
    token = info["token"]
    kwargs: dict[str, Any] = {
        "server_url": info["url"],
        "token": token,
        "client_kwargs": {
            "subprotocol": JupyterSubprotocol.DEFAULT,
            "extra_params": {"colab-runtime-proxy-token": token},
        },
        "headers": {
            "X-Colab-Client-Agent": "colab-client",
            "X-Colab-Runtime-Proxy-Token": token,
        },
    }
    if session_id:
        kwargs["session"] = session_id
    client = JupyterKernelClient(**kwargs)
    client._own_kernel = False
    return client


def resolve_runtime(config: Optional[Config] = None,
                    runtime_info: Optional[dict] = None,
                    client: Optional[TunnelClient] = None) -> dict:
    cfg = config or Config()
    if runtime_info:
        return runtime_info
    info = cfg.load_state().get("runtimeProxyInfo")
    if info:
        return info
    if client is None:
        client = TunnelClient(cfg)
    assignments = client.assignments()
    if not assignments:
        raise RuntimeError("No active runtime. Allocate one with `assign` first.")
    item = assignments[0]
    cfg.save_state(item)
    return item["runtimeProxyInfo"]


def execute(code: str, *, config: Optional[Config] = None,
            runtime_info: Optional[dict] = None,
            client: Optional[TunnelClient] = None,
            session_id: Optional[str] = None,
            history: Any = None) -> dict:
    """Execute Python code on a runtime. Returns kernel reply dict."""
    info = resolve_runtime(config, runtime_info, client)
    kernel = _kernel_client(info, session_id)
    kernel.start()
    started = time.time()
    status = "ok"
    try:
        reply = kernel.execute(code)
    except Exception as exc:
        status = f"error: {type(exc).__name__}"
        raise
    finally:
        kernel.stop()
        duration = time.time() - started
    if history is not None and hasattr(history, "command"):
        outputs = (reply or {}).get("outputs", [])
        history.command(
            code,
            duration=duration,
            status=(reply or {}).get("status", status),
            outputs=outputs,
        )
    return reply or {}


def format_reply(reply: dict) -> str:
    """Render a kernel reply as plain text."""
    lines: list[str] = []
    for out in reply.get("outputs", []):
        kind = out.get("output_type")
        if kind == "stream":
            lines.append(out.get("text", ""))
        elif kind == "execute_result":
            lines.append(out.get("data", {}).get("text/plain", ""))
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


# -- Jupyter sessions -------------------------------------------------------
def list_sessions(info: dict) -> list[dict]:
    data = runtime_http(info, "/api/sessions")
    return data if isinstance(data, list) else []


def create_session(info: dict, name: str = "colab-client") -> dict:
    return runtime_http(info, "/api/sessions", method="POST", payload={
        "path": name, "type": "notebook", "name": name, "kernel": {"name": "python3"},
    })


def delete_session(info: dict, session_id: str) -> Any:
    return runtime_http(info, f"/api/sessions/{session_id}", method="DELETE")


def list_kernels(info: dict) -> list[dict]:
    data = runtime_http(info, "/api/kernels")
    return data if isinstance(data, list) else []


# -- file operations --------------------------------------------------------
def upload(local_path: str | Path, remote_path: Optional[str] = None, *,
           config: Optional[Config] = None, runtime_info: Optional[dict] = None,
           history: Any = None) -> str:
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
    result = format_reply(execute(code, config=config, runtime_info=runtime_info))
    if history is not None and hasattr(history, "file_transfer"):
        history.file_transfer("upload", str(local), remote)
    return result


def download(remote_path: str, local_path: str | Path, *,
             config: Optional[Config] = None, runtime_info: Optional[dict] = None,
             history: Any = None) -> str:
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
    text = format_reply(execute(code, config=config, runtime_info=runtime_info))
    if "COLAB_B64_BEGIN" not in text or "COLAB_B64_END" not in text:
        raise RuntimeError(f"Unexpected download response: {text[:500]}")
    payload = text.split("COLAB_B64_BEGIN", 1)[1].split("COLAB_B64_END", 1)[0]
    local.write_bytes(base64.b64decode("".join(payload.split())))
    if history is not None and hasattr(history, "file_transfer"):
        history.file_transfer("download", str(local), remote)
    return f"downloaded {remote} -> {local} ({local.stat().st_size} bytes)"


def ls(path: str = "/content", *, config: Optional[Config] = None,
       runtime_info: Optional[dict] = None) -> dict:
    code = (
        "import pathlib, json\n"
        f"_p = pathlib.Path({_pystr(_normalize_remote(path))})\n"
        "if not _p.exists(): print(json.dumps({'error': 'not found'}))\n"
        "else:\n"
        "  items = [{'name': x.name, 'type': 'dir' if x.is_dir() else 'file',\n"
        "            'size': x.stat().st_size if x.is_file() else None} for x in sorted(_p.iterdir())]\n"
        "  print(json.dumps(items))"
    )
    text = format_reply(execute(code, config=config, runtime_info=runtime_info))
    try:
        return json.loads(text.strip())
    except ValueError:
        return {"raw": text}


def cat(path: str, *, config: Optional[Config] = None,
        runtime_info: Optional[dict] = None) -> str:
    code = (
        "import pathlib\n"
        f"_p = pathlib.Path({_pystr(_normalize_remote(path))})\n"
        "if not _p.is_file(): raise FileNotFoundError(str(_p))\n"
        "print(_p.read_text(errors='replace'))"
    )
    return format_reply(execute(code, config=config, runtime_info=runtime_info))


def rm(path: str, *, recursive: bool = False, config: Optional[Config] = None,
       runtime_info: Optional[dict] = None) -> str:
    code = (
        "import pathlib, shutil\n"
        f"_p = pathlib.Path({_pystr(_normalize_remote(path))})\n"
        f"if _p.is_dir(): {'shutil.rmtree(_p)' if recursive else '_p.rmdir()'}\n"
        "elif _p.exists(): _p.unlink()\n"
        "else: raise FileNotFoundError(str(_p))\n"
        "print(f'removed {_p}')"
    )
    return format_reply(execute(code, config=config, runtime_info=runtime_info))


def edit(path: str, content: str, *, config: Optional[Config] = None,
         runtime_info: Optional[dict] = None) -> str:
    code = (
        "import pathlib\n"
        f"_p = pathlib.Path({_pystr(_normalize_remote(path))})\n"
        "_p.parent.mkdir(parents=True, exist_ok=True)\n"
        f"_p.write_text({_pystr(content)})\n"
        "print(f'wrote {_p}')"
    )
    return format_reply(execute(code, config=config, runtime_info=runtime_info))


# -- shell & environment ----------------------------------------------------
def shell(command: str, *, config: Optional[Config] = None,
          runtime_info: Optional[dict] = None) -> str:
    code = (
        "import subprocess\n"
        f"_r = subprocess.run({_pystr(command)}, shell=True, capture_output=True, text=True)\n"
        "print(_r.stdout, end='')\n"
        "print(_r.stderr, end='')\n"
        "print(f'\\n[exit: {_r.returncode}]')"
    )
    return format_reply(execute(code, config=config, runtime_info=runtime_info))


def install(packages: list[str], *, config: Optional[Config] = None,
            runtime_info: Optional[dict] = None) -> str:
    pkgs = " ".join(packages)
    code = (
        "import subprocess, sys\n"
        f"_r = subprocess.run([sys.executable, '-m', 'pip', 'install', '-q'] + {_pystr(packages)}, "
        "capture_output=True, text=True)\n"
        "print(_r.stdout, end='')\n"
        "print(_r.stderr, end='')\n"
        "print('[exit: %d]' % _r.returncode)"
    )
    return format_reply(execute(code, config=config, runtime_info=runtime_info))


def mount_drive(path: str = "/content/drive", *, config: Optional[Config] = None,
                runtime_info: Optional[dict] = None) -> str:
    code = (
        "from google.colab import drive\n"
        f"drive.mount({_pystr(path)}, force_remount=True)\n"
        "print('drive mounted')"
    )
    return format_reply(execute(code, config=config, runtime_info=runtime_info))


def runtime_info_text(info: dict) -> str:
    code = (
        "import sys, os, platform\n"
        "try:\n"
        "  import torch\n"
        "  gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'none'\n"
        "except Exception:\n"
        "  gpu = 'unknown'\n"
        "print('python:', sys.version.split()[0])\n"
        "print('platform:', platform.platform())\n"
        "print('gpu:', gpu)\n"
        "print('cwd:', os.getcwd())"
    )
    return format_reply(execute(code, runtime_info=info))


def colab_url(info: dict, endpoint: str = "") -> str:
    ep = endpoint or info.get("endpoint", "")
    return f"https://colab.research.google.com/?authuser=0#runtime={ep}"

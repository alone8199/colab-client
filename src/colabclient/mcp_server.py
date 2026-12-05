"""Local MCP server (stdio) exposing Colab operations as tools."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

from .client import ColabClient
from .runtime import format_reply
from .config import Config

TOOLS = [
    {
        "name": "colab_quota",
        "description": "Query Colab compute balance, consumption rate and GPU/TPU eligibility.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "colab_assignments",
        "description": "List active Colab runtime assignments.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "colab_assign",
        "description": "Allocate a Colab runtime (default T4 GPU). Saves it as the active runtime.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "accelerator": {"type": "string", "description": "T4 / L4 / A100 / H100 / G4 / V5E1 / NONE", "default": "T4"},
                "variant": {"type": "string", "description": "GPU / TPU / DEFAULT", "default": "GPU"},
                "high_mem": {"type": "boolean", "description": "Request high-RAM machine shape", "default": False},
            },
        },
    },
    {
        "name": "colab_exec",
        "description": "Execute Python code on the active Colab runtime; returns stdout/stderr/results.",
        "inputSchema": {
            "type": "object",
            "properties": {"code": {"type": "string", "description": "Python source code to execute"}},
            "required": ["code"],
        },
    },
    {
        "name": "colab_release",
        "description": "Release the active Colab runtime.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "colab_upload",
        "description": "Upload a local file to the active runtime (default destination /content/<name>).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "local_path": {"type": "string"},
                "remote_path": {"type": "string"},
            },
            "required": ["local_path"],
        },
    },
    {
        "name": "colab_download",
        "description": "Download a file from the active runtime to a local path.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "remote_path": {"type": "string"},
                "local_path": {"type": "string"},
            },
            "required": ["remote_path", "local_path"],
        },
    },
]


class MCPServer:
    def __init__(self, home: Optional[Path] = None, proxy: Optional[str] = None, verbose: bool = False):
        self.config = Config(home)
        self.proxy = proxy
        self.verbose = verbose
        self._client: Optional[ColabClient] = None

    @property
    def client(self) -> ColabClient:
        if self._client is None:
            self._client = ColabClient(
                self.config, proxy=self.proxy, auto_proxy=self.proxy is None, verbose=self.verbose
            )
        return self._client

    def call(self, name: str, args: dict) -> str:
        try:
            c = self.client
            if name == "colab_quota":
                return json.dumps(c.quota(), indent=2, ensure_ascii=False)
            if name == "colab_assignments":
                return json.dumps(c.assignments(), indent=2, ensure_ascii=False)
            if name == "colab_assign":
                info = c.assign(
                    args.get("accelerator", "T4"),
                    args.get("variant", "GPU"),
                    high_mem=bool(args.get("high_mem", False)),
                )
                return json.dumps(info, indent=2, ensure_ascii=False)
            if name == "colab_exec":
                reply = c.execute(args["code"])
                out = format_reply(reply)
                text = out.rsplit("\n[status:", 1)[0] if out.endswith("]") else out
                return text
            if name == "colab_release":
                return json.dumps(c.release(), indent=2, ensure_ascii=False)
            if name == "colab_upload":
                return c.upload(args["local_path"], args.get("remote_path"))
            if name == "colab_download":
                return c.download(args["remote_path"], args["local_path"])
            return f"Unknown tool: {name}"
        except Exception as exc:
            return f"Error: {type(exc).__name__}: {exc}"

    def serve(self) -> None:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            method = msg.get("method")
            mid = msg.get("id")
            if method == "initialize":
                out = {
                    "jsonrpc": "2.0", "id": mid,
                    "result": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "colabclient", "version": "1.0.0"},
                    },
                }
            elif method == "tools/list":
                out = {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
            elif method == "tools/call":
                params = msg.get("params", {})
                text = self.call(params.get("name", ""), params.get("arguments", {}))
                out = {
                    "jsonrpc": "2.0", "id": mid,
                    "result": {"content": [{"type": "text", "text": text}]},
                }
            else:
                continue
            sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
            sys.stdout.flush()


def serve(home: Optional[Path] = None, proxy: Optional[str] = None, verbose: bool = False) -> None:
    MCPServer(home, proxy, verbose).serve()

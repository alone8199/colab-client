"""Local MCP server (stdio) exposing Colab operations as tools."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

from .client import ColabClient
from .runtime import format_reply
from .config import Config


def _schema(props: dict, required: Optional[list] = None) -> dict:
    s = {"type": "object", "properties": props}
    if required:
        s["required"] = required
    return s


TOOLS = [
    {"name": "colab_quota", "description": "Query Colab compute balance, consumption rate and GPU/TPU eligibility.", "inputSchema": _schema({})},
    {"name": "colab_usage", "description": "Show compute usage summary including free CCU quota.", "inputSchema": _schema({})},
    {"name": "colab_status", "description": "Full status: active runtime, uptime, idle time, last command time and command count.", "inputSchema": _schema({})},
    {"name": "colab_stats", "description": "Detailed session statistics (uptime/idle/last command/execution times).", "inputSchema": _schema({})},
    {"name": "colab_assignments", "description": "List active Colab runtime assignments.", "inputSchema": _schema({})},
    {"name": "colab_assign", "description": "Allocate a Colab runtime (default T4 GPU).", "inputSchema": _schema({
        "accelerator": {"type": "string", "default": "T4"},
        "variant": {"type": "string", "default": "GPU"},
        "high_mem": {"type": "boolean", "default": False},
    })},
    {"name": "colab_release", "description": "Release the active Colab runtime.", "inputSchema": _schema({})},
    {"name": "colab_info", "description": "Show runtime Python version, platform and GPU info.", "inputSchema": _schema({})},
    {"name": "colab_url", "description": "Get the Colab browser URL for the active runtime.", "inputSchema": _schema({})},
    {"name": "colab_exec", "description": "Execute Python code on the active runtime; returns stdout/stderr/results.", "inputSchema": _schema({
        "code": {"type": "string", "description": "Python source code"}}, ["code"])},
    {"name": "colab_restart_kernel", "description": "Restart the runtime kernel (clears variables).", "inputSchema": _schema({})},
    {"name": "colab_jupyter_sessions", "description": "List Jupyter sessions on the runtime.", "inputSchema": _schema({})},
    {"name": "colab_jupyter_new", "description": "Create a Jupyter session on the runtime.", "inputSchema": _schema({
        "name": {"type": "string", "default": "colabclient"}})},
    {"name": "colab_jupyter_delete", "description": "Delete a Jupyter session by ID.", "inputSchema": _schema({
        "session_id": {"type": "string"}}, ["session_id"])},
    {"name": "colab_ls", "description": "List files in a runtime directory.", "inputSchema": _schema({
        "path": {"type": "string", "default": "/content"}})},
    {"name": "colab_cat", "description": "Read a file from the runtime.", "inputSchema": _schema({
        "path": {"type": "string"}}, ["path"])},
    {"name": "colab_edit", "description": "Write content to a file on the runtime.", "inputSchema": _schema({
        "path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"])},
    {"name": "colab_rm", "description": "Remove a file or directory on the runtime.", "inputSchema": _schema({
        "path": {"type": "string"}, "recursive": {"type": "boolean", "default": False}}, ["path"])},
    {"name": "colab_upload", "description": "Upload a local file to the runtime.", "inputSchema": _schema({
        "local_path": {"type": "string"}, "remote_path": {"type": "string"}}, ["local_path"])},
    {"name": "colab_download", "description": "Download a file from the runtime.", "inputSchema": _schema({
        "remote_path": {"type": "string"}, "local_path": {"type": "string"}}, ["remote_path", "local_path"])},
    {"name": "colab_shell", "description": "Run a shell command on the runtime.", "inputSchema": _schema({
        "command": {"type": "string"}}, ["command"])},
    {"name": "colab_install", "description": "Install Python packages on the runtime with pip.", "inputSchema": _schema({
        "packages": {"type": "array", "items": {"type": "string"}}}, ["packages"])},
    {"name": "colab_drivemount", "description": "Mount Google Drive on the runtime.", "inputSchema": _schema({
        "path": {"type": "string", "default": "/content/drive"}})},
    {"name": "colab_history", "description": "Show recent history events.", "inputSchema": _schema({
        "limit": {"type": "integer", "default": 20}})},
    {"name": "colab_log", "description": "Export session log as jsonl/txt/md/ipynb.", "inputSchema": _schema({
        "format": {"type": "string", "enum": ["jsonl", "txt", "md", "ipynb"], "default": "md"}})},
]


class MCPServer:
    def __init__(self, home: Optional[Path] = None, proxy: Optional[str] = None,
                 verbose: bool = False, session: Optional[str] = None):
        self.config = Config(home)
        self.proxy = proxy
        self.verbose = verbose
        self.session = session
        self._client: Optional[ColabClient] = None

    @property
    def client(self) -> ColabClient:
        if self._client is None:
            self._client = ColabClient(
                self.config, proxy=self.proxy, auto_proxy=self.proxy is None,
                verbose=self.verbose, session=self.session,
            )
        return self._client

    def call(self, name: str, args: dict) -> str:
        try:
            c = self.client
            if name == "colab_quota":
                return json.dumps(c.quota(), indent=2, ensure_ascii=False, default=str)
            if name == "colab_usage":
                return json.dumps(c.usage(), indent=2, ensure_ascii=False, default=str)
            if name == "colab_status":
                return json.dumps(c.status(), indent=2, ensure_ascii=False, default=str)
            if name == "colab_stats":
                return json.dumps(c.stats(), indent=2, ensure_ascii=False, default=str)
            if name == "colab_assignments":
                return json.dumps(c.assignments(), indent=2, ensure_ascii=False, default=str)
            if name == "colab_assign":
                info = c.assign(args.get("accelerator", "T4"), args.get("variant", "GPU"),
                                high_mem=bool(args.get("high_mem", False)))
                return json.dumps(info, indent=2, ensure_ascii=False, default=str)
            if name == "colab_release":
                return json.dumps(c.release(), indent=2, ensure_ascii=False, default=str)
            if name == "colab_info":
                return c.runtime_details()
            if name == "colab_url":
                return c.url()
            if name == "colab_exec":
                return format_reply(c.execute(args["code"]))
            if name == "colab_restart_kernel":
                return format_reply(c.execute("%reset -f"))
            if name == "colab_jupyter_sessions":
                return json.dumps(c.sessions(), indent=2, ensure_ascii=False, default=str)
            if name == "colab_jupyter_new":
                return json.dumps(c.create_session(args.get("name", "colabclient")), indent=2, default=str)
            if name == "colab_jupyter_delete":
                c.delete_session(args["session_id"])
                return "deleted"
            if name == "colab_ls":
                return json.dumps(c.ls(args.get("path", "/content")), indent=2, ensure_ascii=False, default=str)
            if name == "colab_cat":
                return c.cat(args["path"])
            if name == "colab_edit":
                return c.edit(args["path"], args["content"])
            if name == "colab_rm":
                return c.rm(args["path"], recursive=bool(args.get("recursive", False)))
            if name == "colab_upload":
                return c.upload(args["local_path"], args.get("remote_path"))
            if name == "colab_download":
                return c.download(args["remote_path"], args["local_path"])
            if name == "colab_shell":
                return c.shell(args["command"])
            if name == "colab_install":
                return c.install(args["packages"])
            if name == "colab_drivemount":
                return c.drivemount(args.get("path", "/content/drive"))
            if name == "colab_history":
                events = c.history_events()
                return json.dumps(events[-int(args.get("limit", 20)):], indent=2, ensure_ascii=False, default=str)
            if name == "colab_log":
                return c.export_log(args.get("format", "md"))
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
            method, mid = msg.get("method"), msg.get("id")
            if method == "initialize":
                out = {"jsonrpc": "2.0", "id": mid, "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "colab-client", "version": "1.1.0"},
                }}
            elif method == "tools/list":
                out = {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
            elif method == "tools/call":
                params = msg.get("params", {})
                text = self.call(params.get("name", ""), params.get("arguments", {}))
                out = {"jsonrpc": "2.0", "id": mid, "result": {
                    "content": [{"type": "text", "text": text}],
                }}
            else:
                continue
            sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
            sys.stdout.flush()


def serve(home: Optional[Path] = None, proxy: Optional[str] = None,
          verbose: bool = False, session: Optional[str] = None) -> None:
    MCPServer(home, proxy, verbose, session).serve()

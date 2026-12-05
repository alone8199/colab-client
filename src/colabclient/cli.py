"""Command-line interface for colabclient."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import Config, detect_proxy
from .auth import get_credentials, logout as auth_logout
from .client import ColabClient
from .runtime import format_reply
from .history import human_duration


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="colab-client",
        description="Headless Google Colab client — runtimes, execution, files, history and MCP.",
    )
    p.add_argument("--proxy", help="Proxy URL (default: auto-detect)")
    p.add_argument("--home", help="Config directory (default: platform config dir)")
    p.add_argument("--session", help="Session name for history/stats")
    p.add_argument("--verbose", "-v", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    # account
    sub.add_parser("auth", help="Authorize via browser (OAuth)")
    sub.add_parser("logout", help="Clear stored credentials")
    sub.add_parser("proxy", help="Show auto-detected proxy")
    sub.add_parser("version", help="Show version")
    sub.add_parser("update", help="Upgrade colab-client via pip")
    sub.add_parser("pay", help="Open Colab subscription page")
    sub.add_parser("usage", help="Show compute usage and balance")
    sub.add_parser("quota", help="Show compute balance and hardware eligibility")

    # runtime
    sub.add_parser("new", help="Allocate a runtime (alias of assign)")
    a = sub.add_parser("assign", help="Allocate a runtime")
    a.add_argument("--gpu", default="T4", help="Accelerator: T4/L4/A100/H100/G4 or NONE")
    a.add_argument("--tpu", help="TPU type (e.g. V5E1); overrides --gpu")
    a.add_argument("--high-mem", action="store_true")
    sub.add_parser("sessions", help="List active runtimes")
    sub.add_parser("status", help="Full status: uptime, idle, last command, quota")
    sub.add_parser("stop", help="Release current runtime (alias of release)")
    sub.add_parser("release", help="Release current runtime")
    sub.add_parser("restart-kernel", help="Restart the runtime kernel")
    sub.add_parser("url", help="Print Colab browser URL for the runtime")
    sub.add_parser("info", help="Runtime Python/GPU environment info")

    # jupyter sessions
    sub.add_parser("jupyter-sessions", help="List Jupyter sessions on runtime")
    js = sub.add_parser("jupyter-new", help="Create a Jupyter session")
    js.add_argument("name", nargs="?", default="colabclient")
    jd = sub.add_parser("jupyter-delete", help="Delete a Jupyter session")
    jd.add_argument("session_id")

    # execution
    e = sub.add_parser("exec", help="Execute Python code")
    e.add_argument("code", nargs="?", help="Code string (or read stdin if omitted)")
    e.add_argument("-f", "--file", help="Execute a local .py file")
    e.add_argument("--save", help="Save stdout to a local file")
    r = sub.add_parser("repl", help="Interactive/piped Python REPL")
    r.add_argument("--session", help="Use a named Jupyter session")

    rr = sub.add_parser("run", help="One-shot: allocate runtime, run script, release")
    rr.add_argument("script", help="Local Python script to run")
    rr.add_argument("args", nargs=argparse.REMAINDER, help="Arguments forwarded to the script")
    rr.add_argument("--gpu", default="T4", help="Accelerator (default: T4)")
    rr.add_argument("--tpu", help="TPU type")
    rr.add_argument("--keep", action="store_true", help="Keep runtime after execution")

    ssh = sub.add_parser("ssh", help="Run a one-shot shell command on the runtime")
    ssh.add_argument("command", nargs=argparse.REMAINDER)

    # files
    up = sub.add_parser("upload", help="Upload a local file to the runtime")
    up.add_argument("local")
    up.add_argument("remote", nargs="?")
    dn = sub.add_parser("download", help="Download a file from the runtime")
    dn.add_argument("remote")
    dn.add_argument("local")
    ls = sub.add_parser("ls", help="List files in a runtime directory")
    ls.add_argument("path", nargs="?", default="/content")
    cat = sub.add_parser("cat", help="Print a file from the runtime")
    cat.add_argument("path")
    rm = sub.add_parser("rm", help="Remove a file or directory on the runtime")
    rm.add_argument("path")
    rm.add_argument("-r", "--recursive", action="store_true")
    ed = sub.add_parser("edit", help="Write content to a runtime file")
    ed.add_argument("path")
    ed.add_argument("content", nargs="?", help="Content (or read stdin)")

    sh = sub.add_parser("shell", help="Run a shell command on the runtime")
    sh.add_argument("command", nargs=argparse.REMAINDER)
    ins = sub.add_parser("install", help="Install packages with pip on the runtime")
    ins.add_argument("packages", nargs="+")
    sub.add_parser("drivemount", help="Mount Google Drive on the runtime")

    # history
    sub.add_parser("stats", help="Show runtime statistics (uptime/idle/last command)")
    h = sub.add_parser("history", help="Show recent events")
    h.add_argument("-n", "--limit", type=int, default=20)
    h.add_argument("--json", action="store_true")
    lg = sub.add_parser("log", help="Export session log")
    lg.add_argument("path", nargs="?", help="Output file (default: stdout)")
    lg.add_argument("-f", "--format", choices=["jsonl", "txt", "md", "ipynb"], default="md")
    sub.add_parser("sessions-history", help="List all recorded session IDs")

    # MCP
    m = sub.add_parser("mcp", help="Run local MCP server (stdio)")
    m.add_argument("--tools", action="store_true", help="List tools and exit")
    return p


def _make_client(args) -> ColabClient:
    cfg = Config(Path(args.home) if args.home else None)
    return ColabClient(
        cfg, proxy=args.proxy, verbose=args.verbose,
        session=getattr(args, "session", None),
    )


def _json(data) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False, default=str))


def main() -> None:
    args = build_parser().parse_args()

    if args.cmd == "proxy":
        print(args.proxy or detect_proxy(verbose=args.verbose) or "(direct)")
        return
    if args.cmd == "version":
        from . import __version__
        print(__version__)
        return
    if args.cmd == "update":
        import subprocess, sys
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-U", "colab-client"])
        return
    if args.cmd == "pay":
        import webbrowser
        url = "https://colab.research.google.com/"
        webbrowser.open(url)
        print(url)
        return
    if args.cmd == "auth":
        cfg = Config(Path(args.home) if args.home else None)
        get_credentials(cfg, login=True, verbose=args.verbose)
        print("Authorized.")
        return
    if args.cmd == "logout":
        cfg = Config(Path(args.home) if args.home else None)
        auth_logout(cfg)
        print("Logged out.")
        return
    if args.cmd == "mcp":
        if args.tools:
            from .mcp_server import TOOLS
            for t in TOOLS:
                print(t["name"], "-", t["description"])
            return
        from .mcp_server import serve
        serve(home=Path(args.home) if args.home else None,
              proxy=args.proxy, verbose=args.verbose,
              session=getattr(args, "session", None))
        return

    c = _make_client(args)

    if args.cmd in ("quota",):
        _json(c.quota())
    elif args.cmd == "usage":
        _json(c.usage())
    elif args.cmd in ("assign", "new"):
        accelerator = getattr(args, "tpu", None) or getattr(args, "gpu", "T4")
        variant = "TPU" if getattr(args, "tpu", None) else "GPU"
        if accelerator.upper() == "NONE":
            variant = "DEFAULT"
        _json(c.assign(accelerator, variant, high_mem=getattr(args, "high_mem", False)))
    elif args.cmd == "sessions":
        _json(c.assignments())
    elif args.cmd == "status":
        s = c.status()
        print(f"Active:      {s['active']}")
        print(f"Endpoint:    {s['endpoint'] or '-'}")
        print(f"Accelerator: {s['accelerator'] or '-'}")
        print(f"Uptime:      {s['uptime']}")
        print(f"Idle:        {s['idle']}")
        print(f"Last cmd:    {s['last_command_ago'] or '-'} ({s['last_command_at'] or '-'})")
        print(f"Commands:    {s['command_count']}")
        print(f"Exec time:   {s['total_execution_seconds']}s")
    elif args.cmd in ("release", "stop"):
        _json(c.release())
    elif args.cmd == "restart-kernel":
        print(format_reply(c.execute("%reset -f")))
    elif args.cmd == "url":
        print(c.url())
    elif args.cmd == "info":
        print(c.runtime_details())
    elif args.cmd == "jupyter-sessions":
        _json(c.sessions())
    elif args.cmd == "jupyter-new":
        _json(c.create_session(args.name))
    elif args.cmd == "jupyter-delete":
        c.delete_session(args.session_id)
        print("deleted")
    elif args.cmd == "exec":
        if args.file:
            code = Path(args.file).read_text(encoding="utf-8")
        elif args.code is not None:
            code = args.code
        else:
            code = sys.stdin.read()
        out = c.execute_text(code)
        if args.save:
            Path(args.save).write_text(out, encoding="utf-8")
        print(out)
    elif args.cmd == "run":
        script = Path(args.script)
        if not script.is_file():
            raise SystemExit(f"Script not found: {script}")
        code = script.read_text(encoding="utf-8")
        if args.args:
            import shlex
            code = f"import sys\nsys.argv = {shlex.join([script.name] + args.args)!r}\n" + code
        accelerator = args.tpu or args.gpu
        variant = "TPU" if args.tpu else "GPU"
        if accelerator.upper() == "NONE":
            variant = "DEFAULT"
        c.assign(accelerator, variant)
        try:
            print(c.execute_text(code))
        finally:
            if not args.keep:
                c.release()
    elif args.cmd == "ssh":
        print(c.shell(" ".join(args.command)))
    elif args.cmd == "repl":
        code = sys.stdin.read()
        print(c.execute_text(code))
    elif args.cmd == "upload":
        print(c.upload(args.local, args.remote))
    elif args.cmd == "download":
        print(c.download(args.remote, args.local))
    elif args.cmd == "ls":
        _json(c.ls(args.path))
    elif args.cmd == "cat":
        print(c.cat(args.path))
    elif args.cmd == "rm":
        print(c.rm(args.path, recursive=args.recursive))
    elif args.cmd == "edit":
        content = args.content if args.content is not None else sys.stdin.read()
        print(c.edit(args.path, content))
    elif args.cmd == "shell":
        print(c.shell(" ".join(args.command)))
    elif args.cmd == "install":
        print(c.install(args.packages))
    elif args.cmd == "drivemount":
        print(c.drivemount())
    elif args.cmd == "stats":
        _json(c.stats())
    elif args.cmd == "history":
        events = c.history_events()
        if args.json:
            _json(events[-args.limit:])
        else:
            for e in events[-args.limit:]:
                print(f"[{e['time']}] {e['event']}" + (f" | {e.get('code', '')[:60]}" if e.get("code") else ""))
    elif args.cmd == "log":
        if args.path:
            c.log(args.path, args.format)
            print(f"saved {args.path}")
        else:
            print(c.export_log(args.format))
    elif args.cmd == "sessions-history":
        for sid in c.sessions_history():
            print(sid)


if __name__ == "__main__":
    main()

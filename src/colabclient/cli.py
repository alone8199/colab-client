"""Command-line interface for colabclient."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import Config, config_dir, detect_proxy
from .auth import get_credentials, logout as auth_logout
from .client import ColabClient
from .runtime import format_reply


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="colabclient",
        description="Headless Google Colab client — GPU/TPU runtimes, code execution, file transfer, MCP server.",
    )
    p.add_argument("--proxy", help="Proxy URL (default: auto-detect)")
    p.add_argument("--home", help="Config directory (default: platform config dir)")
    p.add_argument("--verbose", "-v", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("auth", help="Authorize via browser (OAuth)")
    sub.add_parser("logout", help="Clear stored credentials")
    sub.add_parser("proxy", help="Show auto-detected proxy")
    sub.add_parser("quota", help="Show compute balance and hardware eligibility")
    sub.add_parser("assignments", help="List active runtimes")

    a = sub.add_parser("assign", help="Allocate a runtime")
    a.add_argument("--gpu", default="T4", help="Accelerator: T4/L4/A100/H100/G4 or NONE (default: T4)")
    a.add_argument("--tpu", help="TPU type (e.g. V5E1); overrides --gpu")
    a.add_argument("--high-mem", action="store_true")

    sub.add_parser("release", help="Release current runtime")

    e = sub.add_parser("exec", help="Execute Python code")
    e.add_argument("code", nargs="?", help="Code string (or read stdin if omitted)")
    e.add_argument("-f", "--file", help="Execute a local .py file")

    up = sub.add_parser("upload", help="Upload a local file to /content on the runtime")
    up.add_argument("local")
    up.add_argument("remote", nargs="?")

    down = sub.add_parser("download", help="Download a file from the runtime")
    down.add_argument("remote")
    down.add_argument("local")

    m = sub.add_parser("mcp", help="Run local MCP server (stdio)")
    m.add_argument("--tools", action="store_true", help="List tools and exit")
    return p


def _client(args, *, need_auth: bool = True) -> ColabClient:
    cfg = Config(Path(args.home) if args.home else None)
    if need_auth:
        return ColabClient(cfg, proxy=args.proxy, verbose=args.verbose)
    return None


def main() -> None:
    args = build_parser().parse_args()

    if args.cmd == "proxy":
        proxy = args.proxy or detect_proxy(verbose=args.verbose)
        print(proxy or "(direct)")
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
        serve(home=Path(args.home) if args.home else None, proxy=args.proxy, verbose=args.verbose)
        return

    client = _client(args)

    if args.cmd == "quota":
        print(json.dumps(client.quota(), indent=2, ensure_ascii=False))
    elif args.cmd == "assignments":
        print(json.dumps(client.assignments(), indent=2, ensure_ascii=False))
    elif args.cmd == "assign":
        accelerator = args.tpu or args.gpu
        variant = "TPU" if args.tpu else "GPU"
        if accelerator.upper() == "NONE":
            variant = "DEFAULT"
        info = client.assign(accelerator, variant, high_mem=args.high_mem)
        print(json.dumps(info, indent=2, ensure_ascii=False))
    elif args.cmd == "release":
        print(json.dumps(client.release(), indent=2, ensure_ascii=False))
    elif args.cmd == "exec":
        if args.file:
            code = Path(args.file).read_text(encoding="utf-8")
        elif args.code is not None:
            code = args.code
        else:
            code = sys.stdin.read()
        print(format_reply(client.execute(code)))
    elif args.cmd == "upload":
        print(client.upload(args.local, args.remote))
    elif args.cmd == "download":
        print(client.download(args.remote, args.local))


if __name__ == "__main__":
    main()

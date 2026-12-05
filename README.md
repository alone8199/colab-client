# colab-client

> Headless Google Colab client — allocate GPU/TPU runtimes, execute Python, manage files, track session history, and drive Colab from an AI agent via MCP. **No Google Cloud project or billing setup required.**

`colab-client` uses the same internal tunnel API as the official `colab` CLI, but works on **Windows, macOS and Linux**. Sign in once with your browser, then control Colab entirely from the terminal or through an MCP-compatible agent. Version 1.1 adds full session telemetry (uptime, idle time, last-command time), Jupyter session management, file operations, shell access, package installation and structured history export.

## Why this exists

Google's public [Colab API](https://developers.google.com/colab/api/reference/rest) and hosted MCP endpoint require a Google Cloud project with a quota project set. Free individual accounts get `HTTP 403: requires a quota project`.

The official [`google-colab-cli`](https://github.com/googlecolab/google-colab-cli) avoids this via Colab's tunnel API at `colab.research.google.com/tun/m/*`, but is Linux/macOS only. `colab-client` brings that capability cross-platform and adds capabilities the original CLI does not expose as cleanly: automatic proxy discovery, session timing, history export and a 25-tool MCP server.

## Features

- **Browser OAuth sign-in** with the public Google Cloud SDK client (PKCE), automatic token refresh — no GCP project needed.
- **Automatic proxy discovery** — env vars, Windows registry, macOS `scutil`, 12 common local proxy ports, then direct; each probed before use.
- **Runtime management** — quota/eligibility, allocate CPU/GPU/TPU (standard or high-RAM), list, release.
- **Session telemetry** — uptime, idle time, last command time, command count, total/average/max execution time, status breakdown. Persisted across restarts.
- **Code execution** — inline string, local `.py` file, piped stdin, with history recording.
- **Jupyter sessions** — list/create/delete kernel sessions on the runtime.
- **File operations** — upload, download, `ls`, `cat`, `edit`, `rm` via base64 over the kernel.
- **Shell & packages** — run shell commands and `pip install` packages on the runtime.
- **Drive mount** — mount Google Drive into the runtime.
- **History export** — JSONL, plain text, Markdown (with stats table) or Jupyter `.ipynb`.
- **MCP server** — 25 tools over stdio for Claude Code, Gemini CLI, Cursor, WorkBuddy and others.
- **Python API** — one `ColabClient` facade for everything.

## Installation

```bash
pip install colab-client
```

The CLI is available as `colab` (short), `colab-client` (explicit), or `colabclient` (legacy). This README uses `colab-client`; substitute `colab` if you prefer fewer keystrokes.

From source:

```bash
git clone https://github.com/alone8199/colab-client.git
cd colab-client
pip install -e .
```

Python 3.10+; network access to `*.google.com` / `*.googleapis.com` (direct or via proxy).

## Quick start

```bash
colab-client auth                                   # sign in (browser)
colab-client quota                                  # check hardware & balance
colab-client assign --gpu T4                        # allocate a T4 GPU
colab-client exec "import torch; print(torch.cuda.get_device_name(0))"
colab-client status                                 # uptime / idle / last command
colab-client release                                # free the runtime
```

Example:

```
$ colab-client status
Active:      True
Endpoint:    gpu-t4-s-usw1b0-1o5dp8ori4fyb
Accelerator: T4
Uptime:      31s
Idle:        3s
Last cmd:    3s (2026-12-05T06:44:20+00:00)
Commands:    2
Exec time:   2.34s
```

## CLI reference

Global options (before the subcommand):

| Option | Description |
|---|---|
| `--proxy URL` | Explicit proxy URL; otherwise auto-detected |
| `--home PATH` | Config directory |
| `--session NAME` | Session name for history/stats |
| `-v, --verbose` | Diagnostics to stderr |

### Account & info

| Command | Description |
|---|---|
| `auth` | Browser OAuth sign-in |
| `logout` | Clear credentials and runtime state |
| `proxy` | Print detected proxy |
| `version` | Print version |
| `quota` | Compute balance and hardware eligibility |
| `usage` | Usage summary incl. free CCU quota |

### Runtime lifecycle

| Command | Description |
|---|---|
| `assign --gpu T4 [--high-mem]` | Allocate a GPU runtime (`--gpu NONE` for CPU) |
| `assign --tpu V5E1` | Allocate a TPU runtime |
| `new` | Alias of `assign` |
| `sessions` | List active assignments |
| `status` | Full status with timing statistics |
| `info` | Runtime Python/platform/GPU info |
| `url` | Colab browser URL for the runtime |
| `release` / `stop` | Release the active runtime |
| `restart-kernel` | Restart the kernel |

### Jupyter sessions

| Command | Description |
|---|---|
| `jupyter-sessions` | List sessions on the runtime |
| `jupyter-new [NAME]` | Create a named session |
| `jupyter-delete ID` | Delete a session |

### Execution

| Command | Description |
|---|---|
| `exec "code"` | Execute Python inline |
| `exec -f script.py` | Execute a local file |
| `exec` (stdin) | Read code from stdin |
| `repl` | Piped REPL (reads stdin) |

### Files & shell

| Command | Description |
|---|---|
| `upload LOCAL [REMOTE]` | Upload (default `/content/<name>`) |
| `download REMOTE LOCAL` | Download from runtime |
| `ls [PATH]` | List directory (default `/content`) |
| `cat PATH` | Print file contents |
| `edit PATH [CONTENT]` | Write file (stdin if omitted) |
| `rm PATH [-r]` | Remove file/directory |
| `shell COMMAND...` | Run a shell command |
| `install PKG...` | pip install packages |
| `drivemount` | Mount Google Drive |

### History

| Command | Description |
|---|---|
| `stats` | Full statistics JSON |
| `history [-n N] [--json]` | Recent events |
| `log [FILE] [-f FORMAT]` | Export log (`jsonl`/`txt`/`md`/`ipynb`) |
| `sessions-history` | List all recorded session IDs |

## Session telemetry

Every command, file transfer and runtime lifecycle event is appended to `<config>/history/<session>.jsonl`. Statistics are derived from this stream:

| Field | Meaning |
|---|---|
| `uptime` / `uptime_seconds` | Time since the runtime was allocated |
| `idle` / `idle_seconds` | Time since the last command finished |
| `last_command_at` | ISO timestamp of the most recent command |
| `last_command_ago` | Human-readable time since that command |
| `last_command` | Source of the most recent command |
| `command_count` | Total commands executed |
| `total_execution_seconds` | Sum of all command durations |
| `avg_command_seconds` / `max_command_seconds` | Per-command timing |
| `command_statuses` | Count by status (`ok`, `error`, …) |
| `uploads` / `downloads` | File transfer counts |

State persists across process restarts. Use `--session NAME` to separate independent experiment logs.

## Python API

```python
from colabclient import ColabClient, Config

c = ColabClient()                 # auto proxy + stored OAuth token
print(c.quota())

c.assign("T4", "GPU")
print(c.execute_text("import torch; print(torch.cuda.get_device_name(0))"))

print(c.stats()["uptime_human"])  # e.g. "31s"
print(c.status()["idle"])

c.upload("dataset.csv", "/content/dataset.csv")
print(c.ls("/content"))
c.shell("ls -la /content")
c.install(["pandas"])
c.download("/content/result.csv", "result.csv")

c.log("session.ipynb", "ipynb")
c.release()
```

Explicit proxy: `ColabClient(Config("/custom/home"), proxy="http://127.0.0.1:7890")`.

## MCP integration

```json
{
  "mcpServers": {
    "colab": {
      "type": "stdio",
      "command": "colab-client",
      "args": ["mcp"]
    }
  }
}
```

With proxy: `"args": ["--proxy", "http://127.0.0.1:7890", "mcp"]`.

25 tools:

| Group | Tools |
|---|---|
| Account | `colab_quota`, `colab_usage`, `colab_status`, `colab_stats` |
| Runtime | `colab_assignments`, `colab_assign`, `colab_release`, `colab_info`, `colab_url` |
| Execution | `colab_exec`, `colab_restart_kernel`, `colab_jupyter_sessions`, `colab_jupyter_new`, `colab_jupyter_delete` |
| Files | `colab_ls`, `colab_cat`, `colab_edit`, `colab_rm`, `colab_upload`, `colab_download` |
| System | `colab_shell`, `colab_install`, `colab_drivemount` |
| History | `colab_history`, `colab_log` |

Then ask your agent: *"How long has my Colab runtime been idle, and what was the last command I ran?"* or *"Allocate a T4 and train this model."*

## Automatic proxy discovery

Order: `HTTPS_PROXY`/`https_proxy`/`HTTP_PROXY`/`http_proxy`/`ALL_PROXY` → Windows registry → macOS `scutil` → common ports (7890, 10809, 1080, 8080, 8888, 1087, 33210, 20171, 7897, 7891, 2080, 2087) → direct. Each candidate is probed against `https://accounts.google.com`; first HTTP response wins. Override with `--proxy`.

## Configuration & storage

| File | Location | Contents |
|---|---|---|
| `token.json` | platform config dir | OAuth tokens |
| `runtime.json` | platform config dir | Active runtime endpoint/proxy token |
| `history/<session>.jsonl` | platform config dir | Append-only event log |

Defaults: Windows `%APPDATA%\colab-client`, macOS `~/Library/Application Support/colab-client`, Linux `~/.config/colab-client`. Override with `COLAB_CLIENT_HOME` or `--home`.

Keep these files private — they grant access to your Colab quota.

## Hardware eligibility

Free accounts typically get **T4 GPU** and **V5E1 TPU**. **A100, H100, L4, G4, V6E1** need Colab Pro/Pro+ or pay-as-you-go. Run `colab-client quota` for your account's authoritative list. Compute is billed to your Colab CCU balance — always `release` when done.

## Troubleshooting

- **`Not authorized. Run colab-client auth first.`** → run `colab-client auth`.
- **Connection timeouts** → `colab-client proxy` shows detection; pass `--proxy` explicitly if it picks a dead proxy.
- **`No active runtime`** → run `colab-client assign --gpu T4`.
- **`ls /content` fails with "not found"** → fixed in 1.1; upgrade if you see this.
- **Token expired** → refreshes automatically; re-run `auth` if refresh fails.
- **Runtime idle timeout** → Colab reclaims idle VMs; re-allocate and re-upload. Checkpoint long jobs to `/content`.

## Security notes

- The embedded OAuth client ID/secret are the public Google Cloud SDK credentials also shipped in `google-colab-cli`; they are not secrets and cannot access your account without interactive consent.
- Tokens are stored locally in plaintext JSON — protect the config directory.
- Code is sent to Google's Colab servers for execution. Do not process data you would not normally upload to Colab.

## Project layout

```
src/colabclient/  # Python import name stays `colabclient`
├── __init__.py       exports / version
├── config.py         paths, OAuth config, proxy discovery
├── auth.py           OAuth login and refresh
├── tunnel.py         Colab tunnel API
├── history.py        JSONL event log and statistics
├── runtime.py        kernel execution, sessions, files, shell, Drive
├── client.py         unified facade
├── cli.py            33 subcommands
└── mcp_server.py     25 MCP tools
```

## License

MIT

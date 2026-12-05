# colabclient

> Headless Google Colab client — allocate GPU/TPU runtimes, execute Python, transfer files, and drive Colab from an AI agent via MCP. **No Google Cloud project or billing required.**

`colabclient` talks to the same internal tunnel API that the official `colab` CLI uses. It works with a free Google account: sign in with your browser once, then allocate T4 GPUs or TPUs and run code entirely from the terminal or through an MCP-compatible agent.

## Why this exists

Google's public [Colab API](https://developers.google.com/colab/api/reference/rest) and hosted MCP endpoint require a Google Cloud project with a quota project set. Free individual accounts hit `HTTP 403: requires a quota project`.

The official [`google-colab-cli`](https://github.com/googlecolab/google-colab-cli) avoids this by using Colab's tunnel API at `colab.research.google.com/tun/m/*`. That CLI is Linux/macOS only. `colabclient` brings the same capability to **Windows, macOS and Linux**, adds file transfer, automatic proxy discovery, and a local MCP server.

## Features

- **OAuth sign-in** with the public Google Cloud SDK client (PKCE, no GCP project needed), automatic token refresh.
- **Automatic proxy discovery** — reads environment variables, Windows registry, macOS `scutil`, then probes common local proxy ports. Falls back to a direct connection.
- **Runtime management** — query quota and hardware eligibility, allocate CPU/GPU/TPU runtimes (standard or high-RAM), list and release them.
- **Code execution** — run inline code, a local `.py` file, or piped stdin on the runtime's Jupyter kernel.
- **File transfer** — upload/download files via base64 over the kernel (works without any extra Colab extensions).
- **MCP server** — seven tools over stdio for Claude Code, Gemini CLI, Cursor, WorkBuddy and other MCP clients.
- **Python API** — a single `ColabClient` facade for programmatic use.
- **Cross-platform** — Windows, macOS, Linux; Python 3.10+.

## Installation

```bash
pip install colabclient
```

From source:

```bash
git clone https://github.com/<your-account>/colabclient.git
cd colabclient
pip install -e .
```

Requirements: Python 3.10+, and network access to `*.google.com` / `*.googleapis.com` (directly or via a proxy).

## Quick start

```bash
# 1. Sign in (opens your browser)
colabclient auth

# 2. Check your free-tier hardware and compute balance
colabclient quota

# 3. Allocate a T4 GPU runtime
colabclient assign --gpu T4

# 4. Run code
colabclient exec "import torch; print(torch.cuda.get_device_name(0))"

# 5. Release when done
colabclient release
```

Example output:

```
$ colabclient quota
{
  "currentBalance": 0,
  "consumptionRateHourly": 1.32,
  "eligibleGpus": ["T4"],
  "ineligibleGpus": ["H100", "G4", "A100", "L4"],
  "eligibleTpus": ["V5E1"],
  "freeCcuQuotaInfo": {"remainingTokens": 5890}
}

$ colabclient exec "import torch; print(torch.cuda.get_device_name(0))"
Tesla T4
```

## CLI reference

All commands accept these global options:

| Option | Description |
|---|---|
| `--proxy URL` | Explicit proxy URL. If omitted, one is auto-detected. |
| `--home PATH` | Config directory (default: platform config dir). |
| `-v, --verbose` | Diagnostics to stderr. |

| Command | Description |
|---|---|
| `auth` | Browser OAuth sign-in. Re-run to refresh credentials. |
| `logout` | Delete stored token and runtime state. |
| `proxy` | Print the auto-detected proxy (or `(direct)`). |
| `quota` | Compute balance, consumption rate and hardware eligibility. |
| `assignments` | List active runtime assignments. |
| `assign --gpu T4 [--high-mem]` | Allocate a GPU runtime. `--gpu NONE` for CPU. |
| `assign --tpu V5E1` | Allocate a TPU runtime. |
| `release` | Release the active runtime. |
| `exec "code"` | Execute Python code. |
| `exec -f script.py` | Execute a local Python file. |
| `exec` (stdin) | Read code from stdin. |
| `upload LOCAL [REMOTE]` | Upload a file (default `/content/<filename>`). |
| `download REMOTE LOCAL` | Download a file from the runtime. |
| `mcp` | Run the MCP server over stdio. |
| `mcp --tools` | List MCP tools. |

## Python API

```python
from colabclient import ColabClient

c = ColabClient()                 # auto proxy + stored OAuth token
print(c.quota())

c.assign("T4", "GPU")
print(c.execute_text("import torch; print(torch.cuda.get_device_name(0))"))

c.upload("dataset.csv", "/content/dataset.csv")
print(c.execute_text("import pandas as pd; print(pd.read_csv('/content/dataset.csv').shape)"))
c.download("/content/result.csv", "result.csv")

c.release()
```

Explicit proxy and custom config location:

```python
from colabclient import ColabClient, Config

c = ColabClient(Config("/path/to/config"), proxy="http://127.0.0.1:7890")
```

## MCP integration

Add to your MCP client config (Claude Code, Cursor, WorkBuddy, etc.):

```json
{
  "mcpServers": {
    "colab": {
      "type": "stdio",
      "command": "colabclient",
      "args": ["mcp"]
    }
  }
}
```

If you need an explicit proxy:

```json
{
  "mcpServers": {
    "colab": {
      "type": "stdio",
      "command": "colabclient",
      "args": ["--proxy", "http://127.0.0.1:7890", "mcp"]
    }
  }
}
```

Available tools:

| Tool | Description |
|---|---|
| `colab_quota` | Balance, consumption rate, hardware eligibility |
| `colab_assignments` | Active runtimes |
| `colab_assign` | Allocate a runtime (`accelerator`, `variant`, `high_mem`) |
| `colab_exec` | Execute Python (`code`) |
| `colab_release` | Release active runtime |
| `colab_upload` | Upload a local file (`local_path`, `remote_path`) |
| `colab_download` | Download a runtime file (`remote_path`, `local_path`) |

Then ask your agent: *"Allocate a T4 in Colab and train this model"* — it will call the tools directly.

## Automatic proxy discovery

On startup, `colabclient` tries, in order:

1. `HTTPS_PROXY` / `https_proxy` / `HTTP_PROXY` / `http_proxy` / `ALL_PROXY`
2. Windows registry (`HKCU\...\Internet Settings\ProxyServer`)
3. macOS `scutil --proxy`
4. Common local proxy ports: 7890, 10809, 1080, 8080, 8888, 1087, 33210, 20171, 7897, 7891, 2080, 2087
5. Direct connection

Each candidate is probed against `https://accounts.google.com/`. The first one that returns any HTTP response wins. Override with `--proxy`.

## Configuration and storage

| File | Location | Contents |
|---|---|---|
| `token.json` | platform config dir | OAuth access/refresh token (mode 0600 recommended) |
| `runtime.json` | platform config dir | Active runtime endpoint and proxy token |

Default config dir:

| OS | Path |
|---|---|
| Windows | `%APPDATA%\colabclient` |
| macOS | `~/Library/Application Support/colabclient` |
| Linux | `~/.config/colabclient` |

Override with `COLABCLIENT_HOME` or `--home`.

Keep these files private. They grant access to your Google account's Colab quota.

## Hardware eligibility

Availability depends on your Colab tier and current capacity:

- Free tier typically offers **T4 GPU** and **V5E1 TPU**.
- **A100, H100, L4, G4, V6E1** require Colab Pro / Pro+ or pay-as-you-go credits.
- Run `colabclient quota` for the authoritative list for your account.

Compute is billed to your Colab account's CCU balance, the same as interactive sessions. Always call `release` when finished.

## Troubleshooting

**`Not authorized. Run colabclient auth first.`**
Run `colabclient auth` and complete the browser flow.

**`HTTP 403` or connection timeouts**
Check network access to Google. Use `colabclient proxy` to see what was detected. If auto-detection picks a dead proxy, pass `--proxy` explicitly. In Git Bash on Windows, POSIX paths such as `/content/x.txt` are handled automatically.

**`No active runtime. Allocate one with assign first.`**
Run `colabclient assign --gpu T4`, or check `colabclient assignments`.

**Token expired**
Tokens refresh automatically using the stored refresh token. If refresh fails, `colabclient auth` re-runs the browser flow.

**Runtime disappeared mid-session**
Colab runtimes have idle timeouts. Re-allocate and re-upload your data. Long jobs should checkpoint to `/content` and download results before release.

**`jupyter-kernel-client` import errors**
Use Python 3.10+ and reinstall dependencies: `pip install -U colabclient`.

## Security notes

- The OAuth client ID/secret embedded in this project are the **public** Google Cloud SDK credentials also shipped in `google-colab-cli`. They are not a secret and cannot access your account without your interactive consent.
- Tokens are stored locally in plaintext JSON. Protect the config directory with filesystem permissions.
- `colabclient` sends code to Google's Colab servers for execution. Do not process sensitive data you would not normally upload to Colab.

## Project layout

```
src/colabclient/
├── __init__.py     package entry, exports ColabClient / Config
├── config.py       paths, OAuth client config, proxy discovery
├── auth.py         OAuth login and token refresh
├── tunnel.py       Colab tunnel API HTTP client
├── runtime.py      kernel execution, file upload/download
├── client.py       high-level facade
├── cli.py          command-line interface
└── mcp_server.py   MCP stdio server
```

## License

MIT

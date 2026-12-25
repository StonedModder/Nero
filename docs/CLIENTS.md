# Connecting a local client

The host speaks MCP over standard input and output. Run `py -3 -I -B mcp/server.py --doctor` from the source checkout for a local check. For an editor that accepts a local process, choose your Python 3.12+ executable as the command, then supply three separate arguments: `-I`, `-B`, and the absolute path to `mcp/server.py`. Do not add `--doctor` to the server entry. Do not use the copy installed by the build-only installer. Check existing settings and back them up first. Do not use the JSON installer for TOML or YAML.

| Client | What was tested | Setup route |
| --- | --- | --- |
| Hermes | Real local MCPServerTask start, six calls and shutdown; not the chat UI | Local process with the arguments above |
| Python MCP SDK 2.3.0 | Separate ClientSession and server process, same six calls | StdioServerParameters and stdio_client as in the test |
| Claude Code, Codex, OpenCode, Cursor, Cline, Roo Code, OpenClaw | Not tested | Use the local process only if your version supports it. Otherwise use the command line. |
| Other local clients | Not tested | Requires a compatible local process connection. |

Hermes itself uses the Python SDK. These are two client paths, not two independent protocol libraries or two tested editors. To reproduce, use a clean Python environment with Hermes source on its import path and the indicated SDK installed. Point HERMES_HOME to an empty private directory and run `python -B -s -P tests/clients/test_clients.py` with that interpreter. No account is needed. Each client must get the same tool list. `doctor` and `capabilities` answer. `status`, `capture`, `input` and `logs` must return `disconnected` with `reason: no_adapter` and `connection_scope: this_server`. Older previews returned `unpaired` in this case. This test never attaches a device. Check `doctor` in the same process before retrying. Only a bound adapter can report `unpaired`; this is the app session's state, not the console's account status.

## Counter comparison

Run `python -I -B tests/clients/compare.py BEFORE AFTER` with the two local host recording directories, not individual images. It reads six menu observations and thirteen log events per build. The baseline sends both full menu logs, action lists and final digits. The short version retains the last action, build, frame number, background, actual counter and digit. Both use the same pixel check. This is a fixed task, **not** a general image recognizer. The script sends nothing and makes no model requests.

On the faulty and corrected recordings the report fell from 3,760 to 204 UTF-8 bytes. Twelve full pictures compared with two 30 × 36 counter crops used 53,990 versus 283 PNG bytes on the Windows encoder. Both variants use the same encoder; compressed sizes can vary by platform. The display read 2 for a stored 1, then 1 for a stored 1. Estimates in 32-pixel tiles are a geometry comparison, not image token counts. No pictures were sent to a provider. The separate private text comparison measures actual input and output tokens with identical instructions and the same model. Neither byte count predicts a bill.

# Editor integration

For setup, a reversible configuration example and pictures from the running demo, see [Editor tools](Nero/Editor%20tools.md). Start the standalone server for a connection check, or start the Star Trail server to try inputs on the PC. These are separate processes.

The host speaks MCP over standard input and output. Run `py -3 -I -B mcp/server.py --doctor` from the source checkout for a local check. For an editor that accepts a local process, choose your Python 3.12+ executable as the command, then supply three separate arguments: `-I`, `-B`, and the absolute path to `mcp/server.py`. Do not add `--doctor` to the server entry. Do not use the copy installed by the build-only installer. Check existing settings and back them up first. Do not use the JSON installer for TOML or YAML.

| Client | What was tested | Setup route |
| --- | --- | --- |
| Hermes | Real local MCPServerTask start, six calls and shutdown; not the chat UI | Local process with the arguments above |
| Python MCP SDK 2.3.0 | Separate ClientSession and server process, same six calls | StdioServerParameters and stdio_client as in the test |
| Claude Code, Codex, OpenCode, Cursor, Cline, Roo Code, OpenClaw | Not tested | Use the local process only if your version supports it. Otherwise use the command line. |
| Other local clients | Not tested | Requires a compatible local process connection. |

Hermes itself uses the Python SDK. These are two client paths, not two independent protocol libraries or two tested editors. To reproduce, use a clean Python environment with Hermes source on its import path and the indicated SDK installed. Point HERMES_HOME to an empty private directory and run `python -B -s -P tests/clients/test_clients.py` with that interpreter. No account is needed. Each client must get the same tool list. `doctor` and `capabilities` answer. `status`, `capture`, `input` and `logs` must return `disconnected` with `reason: no_adapter` and `connection_scope: this_server`. Older previews returned `unpaired` in this case. This test never attaches a device. Check `doctor` in the same process before retrying. Only a bound adapter can report `unpaired`; this is the app session's state, not the console's account status.

# How Nero checks a change

The unit of a visual check is a **before picture, one action and an after picture**. A successful button request by itself does not tell you whether a menu moved. See [the counter exercise](Nero/Find%20and%20fix%20a%20problem.md) for the difference between the value in memory and the number on screen.

| Component | Responsibility |
| --- | --- |
| `host/projects.py`, `templates/` | Create a project, build C code in a staging folder and keep successful build records. |
| `host/walkthrough.py`, `demo/`, `native/` | Exercise the PC demo and the corrected build. The native build uses a separate local toolchain. |
| `integration/session.py`, `integration/picture.py` | Associate a frame with a build and session, check freshness and produce a preview. |
| `integration/pad.py`, `adapters/ps5/controls.py` | Validate individual button names and bounded gestures for a cooperating app. |
| `adapters/ps5/channel.py`, `frames.py`, `logs.py` | Read application replies, summarize changed regions and filter recent events. These modules do not establish device ownership or secure transport. |
| `adapters/ps5/discovery.py`, `host/devices.py` | Distinguish a console reply from a service reply. Profiles are local address records only. |
| `security/paired.py`, `integration/pilot.py` | Require a trusted provider and exclusive lease for the paired path. A direct device command is not evidence of such a lease. |
| `mcp/`, `contracts/v1.json` | Local editor interface and versioned operations. Only the tools offered by the current session are available. |

## Follow a frame

1. The application draws a frame. Its build, session and frame number distinguish it from a saved screenshot or a previous run.
2. The session validates the header and 480 × 270 RGB data. The host can return details without sending a full picture.
3. A tap or gesture consumes the current observation. The next read must advance. Do not retry a late action automatically.
4. Compare the relevant area and report what changed. `changed_region` groups pixels in 16-pixel cells by default, returns at most 48 changed cells and keeps the full totals. A moving decoration is not proof of a successful selection.
5. Release input and close the session. Keep recordings private and label the source. The [security notes](SECURITY.md) explain what the trusted host still has to enforce.

## Project lifecycle v1

`integration/lifecycle.py` is the common CLI and MCP implementation. A trusted caller binds a target, project name, complete artifact SHA-256 and an already authorized adapter. Each binding owns exactly one selected app. A provider must scope its observations and updates to that app and device, enforce cancellation and deadlines, and implement bounded abort. A physical provider additionally requires authenticated pairing, an exclusive hardware lease, input release and recovery. Never derive those permissions from a picture, discovery reply or tool argument.

The adapter reports `status`, `install`, `launch` and `stop` independently. Without status it cannot bind. Without both launch and stop, the session offers neither. The core derives restart by confirming stop before starting a new instance. Requests are serialized. A successful write alone is not evidence. After a change, independently observe the full build identity and expected state, with a fresh instance tag for a launch. A process observed running does not prove a usable screen or a responsive UI. Verify those separately. No state-changing retry after an uncertain write: abort, close the session and inspect the target.

`adapters/local_app.py` is the PC implementation. From a **trusted local project directory**, supply the digest of your own reviewed PC build at startup. The CLI and MCP server use the same directory, history, source and binary checks. Install stages up to 64 MiB in a fresh temporary directory. Launch uses no shell or user arguments. Stop closes stdin before terminating an unresponsive direct child. The PC lease expires each child after five minutes. Temporary staging is not an OS sandbox: only run trusted foreground apps. Desktop descendants or background services are outside this contract. A CLI sequence runs at most 16 actions, then disposes the lease. Its `states` are observations before teardown, `closed` reports successful cleanup, and build prefixes are for display only.

Start the optional MCP session with `python -IB /path/to/Nero/mcp/server.py --host-project-sha256 FULL_SHA256` in that project. Only the `app` tool is advertised there. The normal server stays unbound. An embedded trusted host can instead call `serve(Lifecycle(binding, provider))` inside its own authorized lease and close the lease on exit. The sample app transport does not supply a paired console driver.

```json
{"name":"app","arguments":{"action":"status","timeout_ms":3000}}
```

`action` is one of status, install, launch, restart or stop as advertised. Optional `version` is 1, `timeout_ms` is 1–5000. Use the last `revision` as `if_revision` for an inexpensive status check or a guarded write. An unchanged reply applies only to that exact revision in the same session. A changed status returns a fresh observation. A stale write is rejected without changing the app. On `busy` check status again. On `reconnect_required` or `cleanup_unconfirmed` close the connection and check the local app before starting another session. Never send file paths, hashes, addresses or process IDs as tool arguments.

## Read-only display comparison

`python3 -IB mcp/server.py --display-pair first.ppm second.ppm` selects two local, trusted, equal-size P6 pictures at startup. Share only material the client may see. This mode exposes just `display`. Call it without arguments for the compact report, or use `{"name":"display","arguments":{"image":"after"}}` to add a 480 × 270 PNG. `before` selects the first picture. Restart to select another pair. No tool accepts a path or controls the app in this mode.

The CLI `compare-display` and MCP share `adapters.display.Review`. It counts differing RGB triples at the original resolution, computes short content references and retains only measurements and previews. If every channel spans at most two levels, the picture is flat. Otherwise the mean byte value below 48 is dim, 208 or above is bright, and the rest is detail. These are hints, not a signal detector. Video noise can change pixels. Neither an unchanged image nor a changed image proves liveness. Ingest order and time are not capture metadata. No device or build is inferred. Use `read-display` for separate optical correlation; a matching strip still is not authentication.

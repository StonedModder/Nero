# Trust and recovery

The standalone server has **no attached console**. It uses standard input and output, not a public network listener. A network address, saved image or project file cannot authorize a connection. There is no capture card requirement.

## Device commands and app connection

The direct device commands are separate from the paired host boundary below. They do not prove identity, reserve a device or establish a secure channel. Use `device status` or `device connect --no-auto-ftp` for diagnosis. Automatic recovery can download and request execution of an external privileged server; checking a release digest does not make it safe. App status and stop can start a helper. Use normal app exit whenever possible. See [Connect safely](Nero/Connect%20safely.md).

The native demo includes an optional app listener. Without its deployment token it stays closed. A token travels in plaintext when used. Limit access to a private isolated environment, do not reuse the token and rotate it if exposed. A reported build or session tag alone cannot authenticate a peer. Do not expose this connection to the Internet. App input does not assign a physical controller.

## Host boundary

`security.paired.Launcher` is the local implementation of the lease used by `integration.pilot.open_app`. Construct it only inside a trusted host with a reviewed driver, a pinned `Pair`, an absolute build root, one shared `hardware.lock` in a private project directory and a `Report`. Do not accept driver objects, lock paths, credentials, pairing records or approval hashes from tool messages. Keep these directories free of untrusted writers. Do not expose the lease as a remote object.

The driver must authenticate the device using the approved development facility and its private credential store. It returns the authenticated identity and exact app permissions, not a user assertion. Only `Nero.StarTrail` with launch, observe, tap and restore is accepted. Title pipes can also opt in to the distinct `pad` grant below. The sample application channel is not a pairing service, an encrypted transport or a credential store. The driver must bind operations to that identity, check focus atomically at input, limit frame size before buffering, enforce deadlines and release any held buttons independently on disconnect. A driver must mark failures by exception, never report success for queued work. For tap and cleanup only `None` or `True` confirms completion.

## Before and during a run

1. Pin the approved binary digest independently. Use an unlinked build folder directly under the configured root, containing `nero.elf` and `build.json`. The host checks target, source hashes, build ID and digest, then checks the immutable bytes it hands to the driver again.
2. Acquire one exclusive lock before calling the driver. Authenticate, save an app-only restore point, launch, and match the live app, session and build. An unsuccessful launch requires recovery too.
3. Reject old, mismatched or malformed frames and a second input on the same picture. Stop the session on lost focus. No commands target the console menu or other titles.
4. Release input and close the connection on exit. On failed launch, rejected driver operation, cancellation or an exception leaving the lease, attempt to restore only the saved app checkpoint. Cleanup is serialized behind outstanding calls. A normal exit waits at most 2.2 seconds for the final worker: one second each for release and close, plus scheduling time. A failed operation waits only 0.2 seconds for that worker before returning the error. Recovery can continue with the lock held. An overdue or failed cleanup operation leaves the lock in place. An expiry during local build verification takes no device lock.

## Recovery and privacy

If cleanup fails, the lock remains. Keep the device idle. Verify the owner and start time locally. Check that the old process and driver have stopped and the development app has released input. Only the responsible operator should retire an abandoned lock after confirming recovery. Never clear it based on age alone. Process termination is not a guarantee of rollback.

The report keeps only timestamps and approved event names. Do not export private builds, screenshots, driver logs, lock contents or tracebacks. No SDK or driver is bundled. The host checks use only Python's standard library and the local modules in this checkout.

From the project folder, run `py -3 -I -B -m unittest discover -s tests/security -v`. These are controlled driver tests, not physical device results.

## Automatic host binding

`mcp/startrail.py` exposes `connect_device` (context manager) and `serve_device` (stdio). A trusted host supplies its local enrollment registry as tuples of `(pinned_device_id, driver, use_private_pipes)`, plus its independently configured target ID, build root, device lock, report, folder, approved hash and cancellation event. Keep all of these local, outside editor tools. This selects an existing authorization; it does not grant new permissions or treat a discovered name or IP as identity. Use the same shared device lock for every path. The example below describes the host API, not a standalone console command:

```python
with connect_device(target_id, registry, builds, lock, report, folder, approved_sha, cancel) as app:
    first = app.latest.frame
```

The host driver must authenticate the peer inside the lease. Missing and duplicate enrollments fail without launching. A stale, missing or uniform initial image aborts startup. On stdio, the client must still capture before sending input. No Remote Play client is part of this path. The PC tests use a controlled driver; they do not verify a physical device.

### App gestures

`connect_device` and `serve_device` default to taps only. For a matching, updated title on private pipes, the local host can pass `pad=True` **only** if the pinned enrollment includes `Required | {'pad'}`. The peer must independently return the same grants. Neither tools nor title data can switch this on. A new host demo exposes the same gestures, labelled `host`.

A `pad` request names the last observed frame. It shares the one-action allowance with `input`. A gesture holds an app-owned `NeroPad` state; it does not create a controller on the system. In `serve_device`, use `capture(image=true)` before the first gesture. Request `image=true` on the gesture for the next decision, or capture again. No action retries. Deadline: three seconds. Closing the pipe, losing focus or cancelling the session ends input. The normal return includes the first observed post-release frame metadata, not an assertion that the scene changed.

Wire: `PAD`, session (16 hexadecimal characters), frame (8 hex), gesture (20 hex), separated by single spaces, then LF. Lowercase hex only. Gesture is a big-endian 16-bit button mask (see `NeroButton`), four one-byte stick positions offset by 100, two trigger bytes, and a big-endian 16-bit hold in milliseconds. Press and release are processed on the render loop. Use the clock of the receiving app, not the caller's round-trip time.

## Title folder handoff v1

`title inspect` checks structure and hashes, not authenticity. Only select trusted, private application output. The native `prepare` command is for the bundled builder's two-file result, not an install. `stage` requires a separately prepared complete title directory. The operator must verify the publisher and signature with the relevant development tools. No signing, package conversion, platform database editing, automatic enrollment, network command, launch, stop or importer is part of this filesystem adapter.

From the extracted preview, `python -IB mcp/server.py --title-inbox SOURCE INBOX TITLE SHA256` starts a dedicated stdio session. Supply trusted paths, the expected title ID and **full folder digest** at startup. Starting this mode authorizes publication into `INBOX/library`. Do not let the model choose startup arguments. The single `title` tool takes `action: status|stage`, optional `timeout_ms` (1–120000, default 30000), and for status only `if_revision`. The short response digest is for display, never authorization. An unchanged response follows fresh verification. The folder hash is SHA-256 of compact sorted JSON mapping relative POSIX names to `[size,sha256]` for files and `null` for directories. Names are restricted to portable ASCII. Title IDs use four uppercase letters and five digits.

The inbox and its `library` child must exist on one trusted volume with atomic no-replace rename. Only watch `library`. Copies are built in a private sibling of `library` and fully reread before publication and at their final path. The source is rehashed after scratch verification and before publication, and before reusing a verified destination. This is not a filesystem snapshot: finish exporting first and keep the source stable. Only the current scratch directory is cleaned. Existing title folders are never overwritten or removed. A crash can leave a `.nero-` scratch folder. Check status before manual cleanup. A rename is not a durability guarantee across power loss. A separate authenticated app provider is required to verify registration and execution. A staging result alone is not hardware evidence.

Use exclusive operator-controlled directories and ancestors without concurrent untrusted writers, network aliases or nested mounts. A conflicting publisher is handled, but path checks cannot secure a filesystem controlled by an adversary. No symlinks, junctions, hard-linked files, hidden dot files or device names. Limits: 16 GiB, 16,384 entries, 24 folder levels, 512-character relative paths, 1 MiB metadata. Cancellation and deadlines are checked between entries and MiB blocks, not during a blocking OS call. Publication is the commit point; check `status` after an interruption. Use a private local filesystem with healthy storage. Do not expose any unauthenticated console service.

# Capstan CLI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A `capstan` terminal command (for people and AI agents) that inspects and drives Capstan through the same `app/core` engine as the window.

**Architecture:** New console entry `app/capstan_cli.py` → `app/cli/` (argparse tree, renderers, exit codes). Logic the window and CLI share moves out of `api.py` into `core/account.py` and `core/check.py`. `core/service.py` makes exactly one process the queue owner (window, or a `--here` CLI session) behind a per-user, per-build named pipe; everyone else is a client. Packaging adds `capstan-cli.exe` beside `Capstan.exe`, a Store execution alias, and an installer `bin\capstan.exe` launcher on the user PATH.

**Tech Stack:** Python 3.14, stdlib only for new code (argparse, multiprocessing.connection, json, urllib), existing huggingface_hub / psutil / nvidia-ml-py / pywebview 6.2.1, PyInstaller 6.22.3, Inno Setup 6, MSIX, .NET Framework `csc.exe` for the launcher.

**Spec:** `docs/superpowers/specs/2026-12-01-capstan-cli-design.md`

## Global Constraints

- Version **1.6.0**; one source of truth `app/version.py` (`VERSION = "1.6.0"`), read by `api.py`, the CLI and `packaging/build.ps1`.
- No new third-party dependencies. Tests: stdlib `unittest`, run with `python -m unittest discover -s tests` with Python 3.14.
- `--json` on every command: exactly one JSON document on stdout (NDJSON for streamed progress); diagnostics to stderr. Errors as `{"error": {"code": "<slug>", "message": "<text>"}}`.
- Exit codes: `0` ok · `1` failed · `2` bad usage · `3` not found · `4` won't fit / not enough disk · `5` Hugging Face refused (gated, bad token, offline) · `6` paused, not finished · `130` interrupted elsewhere.
- Never prompt. Destructive/overriding actions need `--yes`; without it exit `2` and say what `--yes` would do. `rm` uses the Recycle Bin.
- The HF token is never an argument and never printed; `login` reads stdin (or `HF_TOKEN`).
- Pipe: `\\.\pipe\capstan-<kind>-<sha256(user SID)[:16]>`, kind ∈ `store|installer|source`; `multiprocessing.connection` with `authkey` from `<DATA_DIR>\cli.key` (32 random bytes). `PROTOCOL = 1`.
- No personal-brand names anywhere (public product). Credit is VULLKI.
- Work on branch `feat/cli`; commits as DVRRK with the Co-Authored-By line.

## Review Focus

- Hugging Face offline, rate-limited or a gated repo → exit `5` with a one-line reason, never a traceback (Task 6 test `test_offline_is_exit_5`).
- Non-ASCII text (model names, `→`, Arabic in a repo name) printed to a cp1252 console or a pipe → no `UnicodeEncodeError` (Task 5 test `test_utf8_stdout`).
- stdout not a TTY (agent) → no ANSI, no `\r` progress; `--json` streams NDJSON (Task 7 test `test_progress_ndjson_when_piped`).
- Stale owner: key file replaced, old window without the protocol, pipe that never answers → clear error within 5 s, no hang (Task 3 test `test_wrong_key_fails_fast`).
- Quant argument that matches several rows (`Q4`) or none → exit `2`/`3` listing the choices (Task 6 test `test_ambiguous_quant_lists_choices`).

---

### Task 1: One version and the install kind

**Files:**
- Create: `app/version.py`
- Modify: `app/api.py:17` (import `VERSION` from `version`), `packaging/build.ps1` (version regex reads `app\version.py`), `packaging/README.md` (two mentions of `app/api.py` VERSION)
- Test: `tests/test_version.py`

**Interfaces:**
- Produces: `version.VERSION: str`; `version.install_kind() -> str` returning `"store"` (packaged: `GetCurrentPackageFullName` returns 122), `"installer"` (`sys.frozen` and not packaged), `"source"` otherwise. `main._is_packaged` moves here as `version.is_packaged() -> bool`; `main.py` imports it.

- [ ] **Step 1: Write failing tests** — `test_version_is_semver` (`re.fullmatch(r"\d+\.\d+\.\d+", VERSION)`), `test_kind_source` (frozen False → `"source"`), `test_kind_installer` (frozen True, `is_packaged` False → `"installer"`), `test_kind_store` (`is_packaged` True → `"store"`), `test_api_reports_same_version` (`api.VERSION == version.VERSION`).
- [ ] **Step 2: Run** `python -m unittest tests.test_version -v` → FAIL (no module).
- [ ] **Step 3: Implement** `app/version.py`, keep `VERSION = "1.5.1"` for now (bumped in Task 10); point `api.py`, `main.py`, `build.ps1` at it.
- [ ] **Step 4: Run** the full suite → all pass (39 existing + new).
- [ ] **Step 5: Commit** `version: one VERSION and install_kind() for app, CLI and build`.

### Task 2: Shared account and model-check logic

**Files:**
- Create: `app/core/account.py`, `app/core/check.py`
- Modify: `app/api.py` (`hf_login`, `hf_logout`, `_whoami`, `shape`, `fit` delegate; behaviour unchanged)
- Test: `tests/test_check.py`; existing `tests/test_api_shape.py`, `tests/test_packaging.py::HfLoginTest` must still pass unchanged

**Interfaces:**
- Produces:
  - `account.whoami() -> str | None`; `account.login(token: str) -> dict` (`{"user"}` or `{"error"}`, same texts as today); `account.logout() -> dict`.
  - `check.CHAT_TYPES = {"text","vision","vision_no_proj","omni","stt"}`; `check.is_chat(types: list[str] | None) -> bool` (mirror of `isChatModel` in `app.js:60`: None/empty or contains `"unlabeled"` → True).
  - `check.shape_for(repo_id, header_file, revision=None) -> dict | None` (today's `Api.shape` cache logic; returns the shape or None).
  - `check.fit_items(items: list[dict], shape, ctx: int, judge="free", kv_type="f16", text=True) -> dict` (today's `Api.fit` return).
  - `check.check_repo(target: str, ctx: int | None = None, judge: str | None = None, kv_type: str | None = None, quant: str | None = None) -> dict`: parse link or id (`hub.parse_link`), `hub.repo`, shape from the first non-mmproj row's `header_file`, defaults from `store.settings()`. Returns `{"repo": <hub.repo minus gguf/other>, "ctx", "judge", "kv_type", "vram", "ram", "gpu", "quants": [{"key","quant","label","size","parts","mmproj","fit": <fit.estimate dict or None for mmproj>}]}`; errors as `{"error": {"code","message"}}` with codes `not_found`, `gated`, `offline`.
  - `check.pick_files(repo: dict, wanted: str, mmproj: str | None = "auto") -> dict`: `wanted` is a quant (case-insensitive exact match on `quant`, else unique prefix) or a file path in the repo. Returns `{"files": [file dicts], "quant", "size", "mmproj_file": path|None}` or `{"error": {"code": "ambiguous"|"not_found", "message", "choices": [...]}}`. Auto projector only when `repo["vision_projector"]`: prefer a row whose name contains `f16` (not `bf16`), else the smallest mmproj row; `"none"` skips; a path picks that row.

- [ ] **Step 1: Write failing tests** in `tests/test_check.py` using a fake `hub.repo` dict with rows `Q4_K_M` (2 split parts), `Q4_K_S`, `Q8_0`, `mmproj-model-f16.gguf`, `mmproj-model-bf16.gguf`:
  - `test_pick_exact_quant_takes_all_parts` → 2 files, size = sum.
  - `test_ambiguous_quant_lists_choices` → `pick_files(r, "Q4")["error"]["code"] == "ambiguous"`, choices `["Q4_K_M","Q4_K_S"]`.
  - `test_unknown_quant_not_found` → code `not_found`, choices list all quants.
  - `test_vision_adds_f16_projector` → `mmproj_file` endswith `mmproj-model-f16.gguf`, size includes it.
  - `test_mmproj_none_skips` and `test_non_vision_repo_has_no_projector`.
  - `test_is_chat_matches_ui` (None→True, ["image_gen"]→False, ["unlabeled","image_gen"]→True).
  - `test_check_repo_not_found` (hub.repo returns `{"error": "Repo not found…"}` → code `not_found`).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** both modules; make `Api` methods thin wrappers.
- [ ] **Step 4: Run** full suite → pass.
- [ ] **Step 5: Commit** `core: account and check modules shared by the window and the CLI`.

### Task 3: The queue owner service (named pipe)

**Files:**
- Create: `app/core/service.py`
- Test: `tests/test_service.py`

**Interfaces:**
- Consumes: `version.install_kind()`, `store.DATA_DIR`.
- Produces:
  - `service.PROTOCOL = 1`; `service.pipe_name(kind: str | None = None) -> str` (env `CAPSTAN_PIPE` overrides, for tests); `service.load_key() -> bytes` (create `cli.key` if missing).
  - `class Owner(role: str, handlers: dict[str, Callable[[dict], dict]])`: `start() -> bool` (binds the pipe; False if another owner holds it — `PermissionError` from the first-instance flag), `stop()`, `broadcast(event: dict)` (to every live follower). Serves each connection in a thread: request `{"protocol", "cmd", "args"}` → reply `handlers[cmd](args)`; built-in `ping` → `{"role", "version", "protocol", "kind"}`; built-in `follow` keeps the connection and sends every broadcast event until it closes.
  - `service.request(cmd: str, args: dict | None = None, timeout: float = 5.0) -> dict | None`: None when no owner; raises `ServiceError(code, message)` on wrong key (`key_mismatch`), protocol mismatch (`protocol`), or no reply in `timeout` (`no_reply`).
  - `service.follow(timeout: float = 5.0) -> Iterator[dict]` (yields events until the owner closes).
- Window-side and CLI-side handler names used later: `ping`, `queue`, `add`, `pause`, `resume`, `cancel`, `clear`, `show`, `handover`, `quit`.

- [ ] **Step 1: Write failing tests** (each test sets a unique `CAPSTAN_PIPE` and a temp `CAPSTAN_DATA`):
  - `test_request_without_owner_returns_none`.
  - `test_round_trip` (handler echoes args) and `test_ping_reports_role_and_protocol`.
  - `test_second_owner_cannot_bind` (`Owner(...).start()` twice → second False).
  - `test_follow_receives_broadcast` (thread follows, owner broadcasts `{"type":"queue"}`, follower gets it; `stop()` ends the iterator).
  - `test_wrong_key_fails_fast` (owner started, then `cli.key` rewritten → `request` raises `ServiceError` code `key_mismatch` in < 5 s).
  - `test_handler_exception_becomes_error_reply` (`{"error": {"code": "internal", ...}}`, owner keeps serving).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** `Listener(address, family="AF_PIPE", authkey=key)`; client `Client(address, family="AF_PIPE", authkey=key)` wrapped in a thread/`poll` with the timeout; `AuthenticationError` → `key_mismatch`; `FileNotFoundError` → None. Pipe name hash: SID from `whoami /user` is slow — use `os.environ["USERNAME"]` + `USERDOMAIN` hashed instead (same per-user uniqueness for our purpose).
- [ ] **Step 4: Run** full suite → pass.
- [ ] **Step 5: Commit** `core: queue-owner service over a private named pipe`.

### Task 4: The window becomes an owner (single instance, minimized, handover)

**Files:**
- Modify: `app/main.py`, `app/api.py` (owner handlers, event fan-out), `app/core/downloads.py` (`Queue.job_ids(states)` helper, `Queue.pause_ids(ids)`, `Queue.resume_ids(ids)`), `app/ui/app.js` (`onEvent` handles `{"type":"open","target","view"}` by running the same code as the `init.open`/`init.view` branch at `app.js:805-809`)
- Test: `tests/test_window_owner.py`

**Interfaces:**
- Consumes: `service.Owner`, `service.request`.
- Produces:
  - `main.py` flags: `--minimized` (pywebview `create_window(..., minimized=True)`), existing `--open`, `--view`, `--worker`, `--debug`.
  - Startup order in `main()`: (1) `service.request("ping")`; role `window` → `request("show", {"open","view"})`, exit 0; role `cli` → `request("handover")` returns `{"ids": [...]}`, remember them; (2) build `Api`, `Owner("window", api.owner_handlers())`, `start()`; if False, go back to (1) once; (3) after window shown, `queue.resume_ids(handed_ids)`.
  - `Api.owner_handlers() -> dict` with `queue` (snapshot), `add` (args `repo_id, revision, files, local_dir, quant` → `{"added": [...]}`), `pause|resume` (`{"ids": [...]|"all"}`), `cancel` (`{"id"}`), `clear`, `show` (restore + foreground the window, emit `open` event), `quit` (pause all, close window).
  - `Api._emit` also calls `owner.broadcast(event)` for `queue` and `downloaded` events; window close → `queue.shutdown()` then `owner.stop()`.
- [ ] **Step 1: Write failing tests** (Api built with `__new__`, fake window object, temp data dir): `test_add_handler_queues_files` (Queue `_start` patched out), `test_pause_all_and_resume_ids`, `test_show_emits_open_event`, `test_events_are_broadcast` (fake owner records broadcasts), `test_second_start_forwards_show` (patch `service.request` to return `{"role":"window"}` → `main.start_or_forward(argv)` returns `"forwarded"` and sent `show` with the `--open` value).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** (factor `main.start_or_forward(argv) -> str` returning `"forwarded"` or `"owner"` so it is testable).
- [ ] **Step 4: Run** full suite → pass. Manual check: start `pythonw app/main.py`, start it again with `--open bartowski/Llama-3.2-3B-Instruct-GGUF` → one window, repo opens; `pythonw app/main.py --minimized` starts in the taskbar.
- [ ] **Step 5: Commit** `window: single instance, --minimized, owner of the queue pipe`.

### Task 5: CLI skeleton and the inspect commands

**Files:**
- Create: `app/capstan_cli.py` (entry: handles `--worker` like `main.py`, then `cli.main.run(sys.argv[1:])`), `app/cli/__init__.py`, `app/cli/main.py` (parser, dispatch, exit codes, `CliError(code:int, slug:str, message:str)`), `app/cli/render.py` (human tables, sizes, JSON writer, utf-8 stdout setup), `app/cli/inspect.py` (commands below), `capstan.cmd` in repo root (dev shim: runs the Python314 interpreter on `app\capstan_cli.py`)
- Test: `tests/test_cli_inspect.py`

**Interfaces:**
- Produces:
  - `cli.main.run(argv: list[str]) -> int` (exit code; never raises).
  - `cli.main.COMMANDS` registry: each command registers `name, help, add_args(parser), fn(args, out) -> int`; `commands --json` dumps `[{"name","help","args":[{"name","help","required","choices","default"}]}]` from it.
  - `render.Out(json: bool)`: `.data(obj, human: Callable[[obj], str])`, `.error(slug, message, code)`, `.event(obj)` (NDJSON line or human progress); `render.gb(n)`.
  - Commands here: bare `capstan` (summary + command list), `status`, `machine`, `version`, `library`, `rm <path> --yes`, `settings` / `settings get <key>` / `settings set <key> <value>` (validate: `judge ∈ {free,total}`, `kv_type ∈ store.KV_BYTES`, `concurrency` 1–4, `context` 512–1048576, `type_filter` in `modeltype.BUCKETS + ["all"]`, `verify`/`gguf_only` booleans, `sort` in `hub.SORTS`, paths for `download_root`; unknown key → exit 2), `login` (stdin, or `HF_TOKEN`; TTY → `getpass`), `logout`, `whoami`, `doctor`, `help [command]`, `commands`.
  - `status --json` keys: `version, install_kind, window_running, queue {queued,running,paused,error,done}, hf_user, data_dir, download_root`.
  - `doctor --json`: `{"checks": [{"name","ok","detail"}], "paths": {...}}` with checks `gpu`, `webview2` (registry `HKLM/HKCU\SOFTWARE\...\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}` pv), `data_dir_writable`, `hub_reachable` (HEAD `https://huggingface.co/api/models?limit=1`, 5 s), `token`, `pipe` (ping), `other_build` (both a Store package and an installer install present), `sandboxed_caller` (installer build, `LOCALAPPDATA\Packages` virtualization hint when `install_kind()=="installer"` and the parent process is an MSIX app: warn only).
- [ ] **Step 1: Write failing tests** calling `run([...])` with stdout captured: `test_bare_prints_commands`, `test_version_json`, `test_status_json_keys`, `test_settings_set_validates` (`set judge maybe` → 2), `test_settings_round_trip`, `test_rm_needs_yes` (→ 2, file untouched), `test_rm_unknown_path_is_3`, `test_login_reads_stdin_not_args` (patched `account.login`; `login hf_x` positional → 2), `test_commands_json_lists_every_command`, `test_unknown_command_is_2`, `test_utf8_stdout` (library entry named `نموذج→Q4.gguf` printed with stdout as a cp1252 `TextIOWrapper` → no exception), `test_json_errors_go_to_stdout_as_object_and_exit_code` .
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** full suite → pass; manual `capstan status`, `capstan doctor` via `capstan.cmd`.
- [ ] **Step 5: Commit** `cli: capstan entry, renderer, exit codes and inspect commands`.

### Task 6: Model commands: search and check

**Files:**
- Create: `app/cli/models.py`
- Test: `tests/test_cli_models.py`

**Interfaces:**
- Consumes: `hub.search`, `check.check_repo`, `check.shape_for`, `check.fit_items`, `check.pick_files`.
- Produces: `search <words…> [--type] [--sort] [--all-files] [--fits] [--limit N=20]` (`--fits` reads headers for the first 10 results only, adds `best_fit: {"quant","size","level"}` or null); `check <repo|link> [--quant] [--ctx] [--judge] [--kv]` (human: one line per quant `Q4_K_M  2.0 GB  Fits  (weights 1.9 · KV 0.9 · overhead 0.5 GB)`; exit 3 not found, 5 gated/offline; with `--quant`, exit 4 when its level is `none`).
- [ ] **Step 1: Write failing tests** with `hub` patched: `test_search_json_rows`, `test_search_fits_caps_header_reads_at_10`, `test_check_lists_every_quant_with_level`, `test_check_quant_wont_run_is_4`, `test_offline_is_exit_5` (hub raises `requests.ConnectionError`/`httpx` error → 5, message, no traceback), `test_gated_is_5`, `test_not_found_is_3`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** full suite → pass; manual `capstan check bartowski/Llama-3.2-3B-Instruct-GGUF`.
- [ ] **Step 5: Commit** `cli: search and check`.

### Task 7: Queue commands, download, open

**Files:**
- Create: `app/cli/queue.py`, `app/cli/session.py` (the `--here` owner)
- Test: `tests/test_cli_queue.py`

**Interfaces:**
- Consumes: `service.request/follow/Owner`, `check.check_repo/pick_files`, `downloads.Queue`, `machine.free_at`, `version.install_kind`.
- Produces:
  - `download <repo|link> <quant|file> [--to DIR] [--mmproj FILE|none] [--wait] [--here] [--yes]`: resolve files; fit (level `none` → 4) and disk (`free - pending < need` → 4) unless `--yes`; destination default `<download_root>\<folder name>` (reuse `api._folder_name`, move it to `check.folder_name`). Owner present → `request("add")`. No owner and not `--here` → `launch_window(minimized=True)` (frozen: sibling `Capstan.exe --minimized`; source: `pythonw app/main.py --minimized`), poll `ping` up to 20 s (exit 1 `window_start_failed` after), then `add`. Output `{"added": [{"id","filename","size","local_dir"}], "owner": "window"}`. `--wait`: `follow()` until every added id is `done` (0), `error` (1) or `paused` (6).
  - `session.run_here(ids) -> int`: `Owner("cli", handlers)` (`queue, add, pause, resume, cancel, clear, handover`); a `Queue` whose events go to `owner.broadcast` and to the renderer; resume only `ids`; Ctrl+C → pause own jobs, exit 6; `handover` → pause own jobs, persist, reply `{"ids"}`, print "Capstan window took over the downloads", then follow through the window and exit with the real result; exit 0 when all own (and added) jobs done, 1 if any error.
  - `queue`, `pause <id|all>`, `resume <id|all> [--here] [--wait]` (no owner and not `--here` → open window minimized like download), `cancel <id> --yes`, `clear`, `open [repo|link] [--view]` (owner window → `show`; else launch normal window with flags). No owner: `queue` reads `store.load_queue()`; `pause`/`cancel`/`clear` edit it via `store.save_queue`.
  - Human progress: TTY → single `\r` line `Q4_K_M  1.2/2.0 GB  61%  18.4 MB/s`; non-TTY without `--json` → a plain line every 10%; `--json` → NDJSON events `{"type":"progress","id","done","total","speed"}`, final `{"type":"result","ids":{...states}}`.
- [ ] **Step 1: Write failing tests** with `service` faked: `test_download_with_window_owner_adds_and_returns_ids`, `test_download_without_owner_launches_minimized` (launcher patched, ping succeeds on 2nd poll), `test_window_start_timeout_is_1`, `test_wont_fit_is_4_without_yes`, `test_low_disk_is_4`, `test_wait_paused_is_6`, `test_progress_ndjson_when_piped`, `test_cancel_needs_yes`, `test_pause_without_owner_edits_queue_file`, `test_here_session_handover_returns_ids` (real `Owner` on a test pipe, Queue `_start` patched), `test_unknown_job_is_3`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** full suite → pass. Manual: with window closed, `capstan download bartowski/SmolLM2-135M-Instruct-GGUF Q4_K_M --json` returns at once and the minimized window downloads it; `--here --wait` downloads in the terminal; Ctrl+C → exit 6; reopen window mid-`--here` → handover message and the window finishes it.
- [ ] **Step 5: Commit** `cli: download, queue control and open, with window or --here ownership`.

### Task 8: upgrade

**Files:**
- Create: `app/core/upgrade.py`, `app/cli/upgrade.py`
- Test: `tests/test_upgrade.py`

**Interfaces:**
- Produces: `upgrade.latest(timeout=10) -> dict` (`GET https://api.github.com/repos/Vullki/capstan/releases/latest` → `{"version","url","setup": {"name","url","sha256"}}`; sha256 from the asset `digest` field `sha256:<hex>`, None if absent); `upgrade.newer(a: str, b: str) -> bool` (tuple compare). Command `upgrade [--yes]`: `{"current","latest","update_available","install_kind","how"}`; store → how = Store updates itself + `winget upgrade --id 9PDMZQ06VL6B --source msstore`; source → `git pull`; installer + `--yes` → download Setup to `%TEMP%`, refuse if no digest or mismatch (exit 1), `request("quit")` to a window owner, run `Setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART` detached, exit 0 with the message.
- [ ] **Step 1: Write failing tests**: `test_newer_compares_numbers` (`1.10.0 > 1.9.9`), `test_latest_parses_digest`, `test_store_kind_gives_instructions_only`, `test_installer_refuses_hash_mismatch`, `test_up_to_date` (exit 0, `update_available` false).
- [ ] **Step 2–4:** run → FAIL, implement, run → pass.
- [ ] **Step 5: Commit** `cli: upgrade`.

### Task 9: Packaging: capstan-cli.exe, Store alias, installer PATH

**Files:**
- Modify: `packaging/capstan.spec` (second `Analysis` on `app/capstan_cli.py`, `EXE(name="capstan-cli", console=True, ...)`, both EXEs in one `COLLECT`), `packaging/msix/AppxManifest.xml` (xmlns `uap3`, `desktop`; second `<Application Id="CapstanCli" Executable="capstan-cli.exe" EntryPoint="Windows.FullTrustApplication">` with `uap:VisualElements AppListEntry="none"` and `<uap3:Extension Category="windows.appExecutionAlias" Executable="capstan-cli.exe" EntryPoint="Windows.FullTrustApplication"><uap3:AppExecutionAlias><desktop:ExecutionAlias Alias="capstan.exe"/></uap3:AppExecutionAlias></uap3:Extension>`), `packaging/installer/capstan.iss` (`bin\capstan.exe` launcher, task `addtopath` checked by default, user `Path` add/remove via `[Registry]` + `[Code]` uninstall cleanup, `ChangesEnvironment=yes`), `packaging/build.ps1` (compile launcher with `C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe` before Inno; smoke-test `dist\Capstan\capstan-cli.exe version --json`)
- Create: `packaging/launcher/capstan.cs` (console app: run `..\capstan-cli.exe` with the same arguments in the same console, ignore Ctrl+C itself so the child handles it, wait, return the child's exit code)
- Test: `tests/test_packaging.py` additions

**Interfaces:**
- Consumes: Task 1 version source.
- [ ] **Step 1: Write failing tests**: `test_spec_builds_two_exes` (spec text has `name="capstan-cli"` and `console=True`), `test_manifest_has_alias` (parse XML: alias `capstan.exe` → `capstan-cli.exe`, `AppListEntry="none"`), `test_iss_adds_bin_to_user_path`, `test_cli_entry_handles_worker_flag`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.**
- [ ] **Step 4: Verify the real build:** `.\packaging\build.ps1` → `dist\Capstan\capstan-cli.exe version --json` prints `{"version": ...}`; installer built; MSIX built. Register the MSIX layout (`Add-AppxPackage -Register packaging\build\msix-layout\AppxManifest.xml`, Developer Mode) and run `capstan version` and `capstan status` from a new PowerShell; unregister afterwards and reinstall the user's Store copy state (do not touch the Store-installed Capstan's data). Run the installer to a temp folder in a new terminal: `capstan version` works via `bin`, then uninstall and confirm PATH entry is gone.
- [ ] **Step 5: Commit** `packaging: capstan-cli.exe, Store alias capstan, installer bin on PATH`.

### Task 10: Docs, version 1.6.0

**Files:**
- Modify: `app/version.py` (`1.6.0`), `README.md` (new "Command line" section: install line `winget install capstan`, command table, exit codes, and "For AI agents": use `--json`, `capstan commands --json`, downloads return a job id, poll `capstan queue --json`), `CHANGELOG.md` (`[Unreleased]` → 1.6.0 entry), `packaging/store/listing.md` (What's new 1.6.0 + one feature bullet)
- [ ] **Step 1:** write docs; every command example in README run once and checked against real output.
- [ ] **Step 2:** full suite → pass; no personal-brand name in any tracked file.
- [ ] **Step 3: Commit** `1.6.0: capstan command line (docs, changelog, listing)`.

Then: one fresh whole-branch review (most capable model), fix Critical/Important findings, report to the owner; merge, push and release are the owner's calls.

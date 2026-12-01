# Capstan CLI (`capstan` command) — design

Date: 2026-12-01 · Target version: **1.6.0** · Status: draft for approval

## Intent

A `capstan` command in the terminal that lets anyone sitting next to the user, above all an
AI agent, see what Capstan is doing and act on it without digging through
`%APPDATA%\Capstan\*.json`. "Why is my download stuck?" becomes `capstan queue --json`;
"get me a coding model that fits my GPU" becomes `capstan search … --fits` then
`capstan download …`. Humans who like the terminal get the same commands.

The CLI is not a second implementation: it drives the same `app/core` engine the window uses
(Hub search, GGUF header read, fit math, machine readings, resumable SHA-256 downloads, library).

## Goals

- Every useful thing the window does is reachable from the terminal: inspect, search, fit-check,
  download, control the queue, library, settings, Hugging Face login.
- Built for agents first: `--json` on every command, stable exit codes, never waits on a prompt,
  self-describing (`capstan help <cmd>`, `capstan commands --json`).
- Works whether the Capstan window is open or closed, with one owner of the download queue at a time.
- Ships in both distributions: Microsoft Store (command alias) and the GitHub installer (PATH).

## Non-goals

- No interactive arrow-key menu (agents can't drive one). Bare `capstan` prints a summary.
- No Ollama/ImageMagick look-alike verbs or legacy aliases (they were examples of the idea, not a spec).
- No background service. Downloads live in the window (opened minimized if needed), or in the
  terminal only when asked with `--here`.
- No running models, no hand-off to Ollama/LM Studio (not asked for).

## Anti-goals (a failure even if it works)

- Two processes writing `queue.json` at once, or two workers downloading the same file.
- A command that hangs waiting for input when an agent runs it.
- Output an agent has to guess at: human prose where data was asked for, or a 0 exit code on failure.
- Anything that deletes permanently: removing a model goes to the Recycle Bin, as in the window.
- Printing the Hugging Face token anywhere, or taking it as a command-line argument (it would land
  in shell history and agent transcripts).

## Approaches considered

1. **Window owns the queue while open; the CLI owns it while closed.** *(chosen by the owner)*
   With the window open, queue commands go to it over a private local pipe and show up live in its
   queue. With it closed, `capstan download` runs in the terminal with a progress line; Ctrl+C
   pauses (resumable later from either side). Reuses today's `Queue` class; the window is unchanged.
   Trade-off: a terminal download with the window closed stops when the terminal closes.
   Refined after the builder check: since agent commands time out, a closed window is opened
   minimized to own the download; in-terminal downloads become opt-in (`--here`).
2. **Background service owns the queue (Ollama-style).** Window and CLI both become clients.
   Unattended downloads, but the biggest rebuild, an always-running process, and more Store review.
3. **Files only.** CLI reads/writes the JSON files and refuses queue actions while the window is open.
   Simplest, but agents can't download exactly when users ask for help (window open).

## Shape of the solution

### Two executables, one install

- `Capstan.exe` stays the window app (`console=False`).
- New **`capstan-cli.exe`**, a console app (`console=True`) built from a new entry `app/cli.py`,
  sharing `_internal/` with `Capstan.exe` (one PyInstaller spec, two `EXE`s, one `COLLECT`).
  It can't be named `capstan.exe` beside `Capstan.exe`: Windows file names are case-insensitive.
- **Store (MSIX):** a second `<Application>` for `capstan-cli.exe` with `AppListEntry="none"`
  (no second Start tile) and a `windows.appExecutionAlias` extension, alias `capstan.exe`.
  Inside the package both exes see the same (virtualized) `%APPDATA%\Capstan`.
- **GitHub installer (Inno Setup):** a `{app}\bin` folder whose `capstan.exe` runs the CLI goes on
  the **user** PATH (per-user install, no admin), removed on uninstall, as a checked-by-default task.
  `{app}` itself can't go on PATH (`Capstan.exe` there would answer to `capstan`). Not a `.cmd` shim:
  Ctrl+C in a batch file asks "Terminate batch job (Y/N)?", which breaks pause-on-Ctrl+C.
  Builder's call how `bin\capstan.exe` reaches the shared `_internal\` (a tiny launcher, or a
  PyInstaller contents-directory setting); a second full copy of the bundle is the fallback.
- **From source:** `python app/cli.py …` (and `Capstan.bat`'s folder gets a `capstan.cmd` shim for dev).

### Who owns the queue

- Exactly one process owns the queue at a time: the window, or a CLI download session.
- The owner hosts a **named pipe** `\\.\pipe\capstan-<hash of the user SID>` using
  `multiprocessing.connection.Listener` with an `authkey` read from `%APPDATA%\Capstan\cli.key`
  (random 32 bytes, created on first use, user-only file). Other processes connect as clients.
- Client commands that touch the queue (`download`, `queue`, `pause`, `resume`, `cancel`, `clear`)
  first try the pipe. If nobody answers:
  - `download` and `resume` **open the Capstan window minimized** (`Capstan.exe --minimized`, a new
    flag), wait for its pipe (timeout ~20 s, then exit `1` with the reason), hand it the job and
    return the job id at once. Agents never sit on a multi-GB download; the user sees it in the
    taskbar. `--wait` follows progress until the end. `--here` instead makes this terminal the owner
    and downloads in place (Ctrl+C pauses).
  - read-only `queue` reads `queue.json` directly; `pause`/`cancel`/`clear` edit `queue.json`
    (nothing is running, so nothing to stop).
- **Window opens while a CLI session owns the queue:** the window asks the session over the pipe to
  hand over. The session pauses its workers (the `.part` files stay), persists, prints
  "Capstan window took over the downloads", releases the pipe and exits 0; the window then loads the
  queue and resumes those jobs. Partial bytes are never lost.
- **A second terminal runs `capstan download` while a CLI session owns the queue:** it is a client;
  the job is added to the running session's queue.
- Protocol: one JSON request per connection, `{"cmd": "...", "args": {...}}` → JSON reply; plus a
  `follow` request that streams queue events until the client disconnects (used by `--wait`).
  Protocol carries a version number; a mismatch (old window, new CLI) gets a clear error, not a hang.
- **One window at a time** (fixes a gap that exists today: nothing stops two `Capstan.exe`, each
  with its own `Queue`). A second start, including `capstan open`, finds the owner's pipe, sends it
  `show` with its `--open`/`--view` values, brings the first window to the front, and exits.
- **Store and installer builds on one PC** stay fully separate: the pipe name includes the build kind
  (`capstan-store-…`, `capstan-installer-…`, `capstan-source-…`) and each uses its own data folder and
  key. `doctor` reports when both are installed and which one the bare word `capstan` resolves to.

### Which jobs a CLI session runs

- A CLI owner session exists only with `--here`. It runs the jobs it was asked for
  (`download --here`, `resume <id|all> --here`) plus any job another terminal adds to it while it runs.
  Other jobs in `queue.json` stay paused and untouched. It exits when all of its jobs are done,
  failed or paused.
- `pause` and `cancel` with no owner edit `queue.json` (nothing is running, so nothing to stop).

### When the owner changes mid-download

- **CLI session → window** (window opens): the session pauses its workers and hands over, then keeps
  following those jobs through the window as a client, and exits with their real final result.
  A handover is never reported as success on its own.
- **Window closes while `capstan download --wait` follows it:** the window pauses everything on close
  (as today); the follower exits `6` ("paused, not finished") with the job ids, and the message says
  `capstan resume <id>`.

### Output rules (every command)

- Human output by default: short, aligned, no colour codes when stdout isn't a TTY.
- `--json`: exactly one JSON document on stdout (or NDJSON lines for streaming progress), nothing
  else on stdout; diagnostics go to stderr.
- Exit codes: `0` ok · `1` failed · `2` bad usage · `3` not found (repo, file, job) ·
  `4` won't fit / not enough disk (only where a command is asked to judge) · `5` Hugging Face
  refused (gated, bad token, offline) · `6` paused, not finished (owner closed, or Ctrl+C on a
  download) · `130` interrupted elsewhere.
- Never prompts. Actions that destroy or override need `--yes`; without it they exit `2` and say
  what `--yes` would do.

## Commands (v1)

| Command | What it does |
|---|---|
| `capstan` | Version, window open or not, VRAM/RAM free, queue summary, then the command list. |
| `capstan status` | Same facts as data: version, install kind (store/installer/source), window running, queue counts, HF user, data folder, download folder. |
| `capstan machine` | GPU name, VRAM total/free, which app holds VRAM, RAM, drives with free space. |
| `capstan search <words> [--type text\|vision\|…] [--sort downloads\|trending\|likes\|updated] [--all-files] [--fits] [--limit N]` | Live Hub search, same results and type badges as the window. `--fits` adds the best quant that fits this PC (costs header reads; capped). |
| `capstan check <repo\|link> [--quant Q] [--ctx N] [--judge free\|total] [--kv f16\|q8_0\|q4_0]` | Repo kind and every quant with size and fit (Fits / Partial / Won't run) and the weights/KV/overhead split. Defaults come from the user's settings. `--quant` limits to one. |
| `capstan download <repo\|link> <quant\|file> [--to DIR] [--mmproj FILE\|none] [--wait] [--here] [--yes]` | Fit and disk check, then queue it in the window (opened minimized if closed) and return the job id. `--wait` follows progress to the end. `--here` downloads in this terminal instead (Ctrl+C pauses). Won't-fit or low disk exits `4` unless `--yes`. |
| `capstan queue` | Every job: id, repo, file, state, progress, speed, error. |
| `capstan pause\|resume <id\|all>` · `capstan cancel <id> --yes` · `capstan clear` | Queue control; cancel removes the partial file, as in the window. |
| `capstan library` | Models on disk, exactly as the window's Library sees them (download folder plus the extra folders in settings), with size and origin. |
| `capstan rm <path> --yes` | Moves a model file to the Recycle Bin. |
| `capstan settings` · `settings get <key>` · `settings set <key> <value>` | Read and change the same settings the window has; values validated (e.g. `judge`, `kv_type`, `type_filter`). |
| `capstan login` · `logout` · `whoami` | Token read from stdin or `HF_TOKEN`, never an argument; same storage as the window's Settings. |
| `capstan open [repo\|link] [--view library\|queue\|settings]` | Opens the window (reuses today's `--open`/`--view`). |
| `capstan version` | Version and install kind. |
| `capstan upgrade [--yes]` | Checks GitHub Releases for a newer version. Store install: tells how (Store updates itself; `winget upgrade` line). Installer install: with `--yes`, downloads the new Setup, checks its SHA-256, runs it silently. Source: says `git pull`. |
| `capstan doctor` | GPU seen (NVML), WebView2 present, data folder writable, Hub reachable, token valid, pipe/key OK, paths of every data file. |
| `capstan help [command]` · `capstan commands --json` | Help text; the full command/option list as data for agents. |

## Code layout (proposal)

- `app/cli.py` — entry point: argparse tree, output (human/JSON), exit codes.
- `app/core/service.py` — the queue owner: pipe server + client, handover, protocol version.
  `Queue` (unchanged logic) gains a way to report events to the service as well as the window.
- `app/api.py` — the window starts the service on launch (owner) and asks a CLI owner to hand over.
- `app/core/upgrade.py` — release check and installer upgrade.
- Version string moves to one place both entries read (today `api.VERSION`).
- Tests (stdlib `unittest`, as today): argument parsing, JSON shapes per command, exit codes,
  owner/handover logic with fake queue and fake pipe, upgrade version compare, settings validation.
- Docs: README "Command line" section with an "For AI agents" part; CHANGELOG 1.6.0; Store
  listing "What's new".

## Decided by the owner

- Build a full command center for terminal users and AI agents (2026-12-01).
- Approach 1: window owns the queue while open, CLI while closed (2026-12-01).
- With the window closed, `download` (and `resume`) open Capstan minimized to own the download and
  return the job id at once; `--here` keeps it in the terminal (2026-12-01).
- Command name `capstan`; install command stays `winget install capstan` via the Store listing
  (no `winget-pkgs` entry, which would make the short name ambiguous).

## Left to the builder (design calls, open to correction)

- `capstan-cli.exe` name and the installer PATH mechanism.
- Exact human table formatting and the JSON field names (documented in `commands --json`).
- `--fits` cap on header reads in search (proposal: top 10 results).
- What `download <repo> <quant>` fetches: every split part of that quant, and for a vision repo one
  projector (mmproj) too, so image input works: F16 if present, else the smallest; `--mmproj <file>`
  picks another, `--mmproj none` skips it. The fit and disk checks count the projector. A plain file
  name instead of a quant downloads exactly that file.
- Whether `upgrade --yes` for installer builds closes a running window first (proposal: yes, after
  pausing its downloads over the pipe).

## Risks and unknowns

- MSIX: a second `Application` with an execution alias must pass Store certification and WACK.
- Data separation: Store and installer builds keep separate data (MSIX virtualizes AppData); the CLI
  of one won't see the other's queue. Acceptable; `doctor` should say which data folder it uses.
- Agents that themselves run inside an MSIX app (Claude Desktop) launching an unpackaged
  `capstan`: writes would land in the agent's virtualized AppData. The Store alias runs in Capstan's
  own package, so this hits installer builds only; `doctor` should detect and warn.
- Not testable here: Windows 10, non-NVIDIA GPUs, another PC.

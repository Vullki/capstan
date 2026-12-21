<p align="center">
  <img src="docs/images/capstan-rig.jpg" width="100%" alt="Capstan running on a desktop PC with an RTX 3060">
</p>

<p align="center">
  <img src="design/icon/capstan-256.png" width="112" alt="Capstan icon">
</p>

<h1 align="center">Capstan</h1>

<p align="center"><sub>CΛPSTΛN · by VULLKI</sub></p>

<p align="center">
  <a href="../../releases/latest"><img alt="Release" src="https://img.shields.io/github/v/release/Vullki/capstan?label=release&labelColor=111111&color=3a3a3a"></a>
  <img alt="Windows 10 | 11" src="https://img.shields.io/badge/Windows-10%20%7C%2011-3a3a3a?labelColor=111111">
  <img alt="Python 3.14" src="https://img.shields.io/badge/Python-3.14-3a3a3a?logo=python&logoColor=E6E4DF&labelColor=111111">
  <img alt="Fit lights: NVIDIA GPUs" src="https://img.shields.io/badge/fit%20lights-NVIDIA-3a3a3a?logo=nvidia&logoColor=E6E4DF&labelColor=111111">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/github/license/Vullki/capstan?label=license&labelColor=111111&color=3a3a3a"></a>
  <br>
  <a href="../../releases/latest"><img alt="Download for Windows" src="https://img.shields.io/badge/Download%20for%20Windows-1c1c1c?logo=github&logoColor=E6E4DF"></a>
  <a href="#from-source"><img alt="Run from source" src="https://img.shields.io/badge/Run%20from%20source-1c1c1c?logo=python&logoColor=E6E4DF"></a>
</p>

<p align="center">
  <a href="https://apps.microsoft.com/detail/9PDMZQ06VL6B?mode=direct"><img src="https://get.microsoft.com/images/en-us%20dark.svg" width="180" alt="Get it from Microsoft"></a>
</p>

<p align="center">
  <b>Find and download models from Hugging Face, and know whether they'll run on your PC before you download them.</b><br>
  A Windows desktop app for people who run local models with llama.cpp, LM Studio or Ollama.
</p>

<p align="center">
  <img src="docs/screenshot-search.png" width="880" alt="Capstan: live search over a moving Mist background">
</p>

---

## Why

> A **capstan** is the winch that hauls a heavy load in under tension, steadily and under control. That's the job: pull big models in, one verified byte at a time, only once you know they'll fit.

You find a GGUF repo with twenty quants. Which one fits on your GPU? At what context? Download a 10 GB file to find out, and on a 12 GB card the answer is often "not quite".

Capstan answers that **before** the download. It reads each model's header straight from Hugging Face (a few MB, not the model), then checks weights, KV cache and overhead against **what is free on your machine right now**.

## Features

- **Live Hub search** as you type. GGUF only by default; sort by downloads, trending, likes or newest.
- **Know what a model does:** every result carries type badges (Text, Vision, Speech-to-text, Text-to-speech, Music, Image gen, Video gen, Embeddings, Decision…), and a type filter narrows Search to one kind. Untagged repos are classified from their tags and files (an `mmproj` means vision), so filtering never hides them.
- **Paste any link:** a repo ID (`owner/name`), a `huggingface.co/...` URL, or a direct file link. The repo opens straight away.
- **Machine strip:** VRAM free right now and which model runner is holding it (Ollama, LM Studio, llama.cpp…), plus RAM and free space on every drive. Refreshes every 2 s.
- **A fit light on every file:**

  | Light | Meaning |
  |---|---|
  | **Fits** | Everything on the GPU, with a 5% safety margin |
  | **Partial** | Spills to RAM; shows about how many layers stay on the GPU |
  | **Won't run** | Bigger than free VRAM + RAM together |
  | **DISK** | The destination drive doesn't have room |

  A **context slider** (2K up to the model's maximum), **Free now / Total**, and **KV cache f16 / q8_0 / q4_0** update every light live.
- **Resumable, verified downloads.** Pausing keeps a `.part` file, and resuming continues from the same byte. Every file is checked against Hugging Face's SHA-256. Files keep their real names, in the folder you choose (no hashed blobs).
- **Split GGUFs** (`-00001-of-00003`) count as one model; **mmproj** vision projectors are listed separately.
- **Library** of everything in your model folders: show in folder, copy path, open the source repo, or move to the Recycle Bin.
- **Gated repos** work with your Hugging Face token (Settings, `capstan login`, or `hf auth login`).
- **A `capstan` command** for terminals, scripts and AI agents: search, fit checks, downloads, the queue, the library and settings, all with `--json`. See [Command line](#command-line).

<p align="center">
  <img src="docs/screenshot-repo.png" width="880" alt="A repo's quants, each with a fit light for this PC">
</p>

## How the fit check works

1. **Read the header.** HTTP range requests fetch only the GGUF metadata from Hugging Face: layer count, attention and KV heads, head sizes, context length, sliding-window and hybrid-layer settings.
2. **Add it up:**
   - **weights** = the file size
   - **KV cache** = full-attention layers × context, plus sliding-window layers × their window, plus the fixed recurrent state of linear-attention layers (hybrid models such as Qwen3.5)
   - **overhead** = CUDA context + compute buffer (it grows with vocabulary and context)
3. **Compare** with free VRAM (and RAM for partial offload). "Partial" estimates how many layers fit on the GPU, the way llama.cpp offloads them.

**Checked against llama.cpp:** Llama 3.2 3B at 8K context comes out at 896 MiB of KV cache, the same figure llama.cpp reports. It is still an estimate: backends differ slightly, so "Fits" keeps a margin.

## Install

**Needs:** Windows 10 (version 2004 or later) or Windows 11, 64-bit. Edge WebView2 is built into Windows 11 and arrives with updates on Windows 10; if the window stays blank on an older or LTSC Windows 10, install the [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/). An NVIDIA GPU is needed for the VRAM readings and fit lights; without one the app still searches and downloads.

### Microsoft Store (recommended)

[**Get Capstan from the Microsoft Store**](https://apps.microsoft.com/detail/9PDMZQ06VL6B) (listed as *Capstan by VULLKI*, Store ID `9PDMZQ06VL6B`). The Store build is signed by Microsoft and updates itself.

### Installer from GitHub

Download **`Capstan-<version>-Setup.exe`** from the [latest release](https://github.com/Vullki/capstan/releases/latest) and run it. It installs for your user only (no admin prompt) and adds Capstan to the Start menu. Python isn't needed: the app carries its own runtime.

The installer isn't code-signed, so Windows SmartScreen will say "Windows protected your PC" the first time. Choose **More info → Run anyway**, or get the Store build, which has no warning. Uninstalling keeps your settings and every model you downloaded.

### From source

Needs Python 3.11+ (developed and tested on 3.14).

```powershell
git clone https://github.com/Vullki/capstan.git
cd capstan
python -m pip install -r requirements.txt
```

Run it: double-click **`Capstan.bat`**, or create a Desktop shortcut with the icon:

```powershell
Set-ExecutionPolicy -Scope Process Bypass; .\tools\install-shortcut.ps1 -StartMenu
```

To build the installer and the Store package yourself, see [`packaging/README.md`](packaging/README.md).

**Launch options** (for the installed `Capstan.exe` or `Capstan.bat`):

| Option | Does |
|---|---|
| `--open <repo or link>` | Opens a repo at start, e.g. `--open bartowski/Llama-3.2-3B-Instruct-GGUF` |
| `--view library` | Starts on Library (also `queue`, `settings`) |
| `--debug` | WebView dev tools (from source, `Capstan (debug).bat` also shows a console) |

**Gated models:** paste a Hugging Face read token in **Settings → Hugging Face account**, or pipe it to `capstan login` (or run `hf auth login` once, if you have that CLI).

**First run:** Capstan downloads its display font (Satoshi) from Fontshare once, in the background, into its data folder. Until then, and if you're offline, it uses the bundled Inter Display.

## Command line

Capstan installs a **`capstan`** command (Microsoft Store build: an app alias; GitHub installer: `bin` on your PATH, a checkbox in setup; from source: `capstan.cmd` in the repo). It drives the same engine as the window, so an AI agent helping you can see what Capstan is doing instead of digging through its files.

```powershell
capstan                                   # what's going on + every command
capstan search qwen3 4b --fits            # live Hub search, with the best quant that fits this PC
capstan check bartowski/Llama-3.2-3B-Instruct-GGUF --ctx 8192
capstan download bartowski/Llama-3.2-3B-Instruct-GGUF Q4_K_M
capstan queue
capstan doctor                            # is everything OK here, and where every file lives
```

| Group | Commands |
|---|---|
| Inspect | `status` · `machine` · `queue` · `library` · `settings` · `version` · `doctor` |
| Models | `search <words> [--type] [--sort] [--fits]` · `check <repo or link> [--quant] [--ctx] [--judge] [--kv]` |
| Act | `download <repo> <quant or file> [--to] [--mmproj] [--wait] [--here]` · `pause` / `resume` / `cancel <id>` · `clear` · `rm <file>` · `settings set <key> <value>` · `login` · `logout` · `whoami` · `open [repo] [--view]` |
| Update | `upgrade [--yes]` |
| Help | `help [command]` · `commands` |

**Downloads** go to the Capstan window's queue, so they show up live there. If the window is closed, `capstan download` opens it minimized, hands it the download and returns the job id at once. `--wait` stays and reports progress until it finishes; `--here` downloads in the terminal instead (Ctrl+C pauses; if you open the window meanwhile, it takes over and the terminal keeps reporting). A vision model brings its projector (`mmproj`, F16 when there is one); split GGUFs come as one download.

**Safe by default.** Nothing ever asks a question. Anything that removes or overrides needs `--yes`: `rm` moves a model to the Recycle Bin, `cancel` deletes a partial file, and `download` refuses a quant that won't run or a drive that's too full. `login` reads the token from stdin or `HF_TOKEN`, never from the command line, and never prints it.

**Exit codes:** `0` ok · `1` failed · `2` bad usage · `3` not found · `4` won't fit or not enough disk · `5` Hugging Face refused (gated, bad token, offline) · `6` paused, not finished · `130` stopped with Ctrl+C.

### For AI agents

- Add **`--json`** to any command: one JSON document on stdout (progress with `--wait` is one JSON object per line, ending with `{"type": "result", ...}`). Errors are `{"error": {"code", "message"}}` with the exit code above.
- **`capstan commands --json`** lists every command, option and exit code in one call.
- A download returns a job id straight away; check it with `capstan queue --json`, or follow it with `--wait`.
- `capstan check <repo> --quant Q4_K_M` exits `4` when that quant won't run on this PC, so you can test before you fetch.
- `capstan doctor --json` explains a broken setup: GPU, WebView2, data folder, Hugging Face reachability, token, and every file path.

## Where things live

| What | Where |
|---|---|
| Downloads | `D:\Models\<model>` by default (`%USERPROFILE%\Models` when there's no D:). Change it in Settings. |
| Settings, queue, history, header cache, Satoshi | `%APPDATA%\Capstan\` (set `CAPSTAN_DATA` to use another folder) |
| The same, for the Microsoft Store build | Windows keeps a packaged app's data apart: `%LOCALAPPDATA%\Packages\<Capstan package>\LocalCache\Roaming\Capstan\`. It's removed when you uninstall the Store app. |

## Project layout

```
app/
  main.py            window (pywebview, frameless) + taskbar identity; one window at a time
  api.py             the bridge the UI calls; window drag/resize; queue owner for the CLI
  version.py         the version, and which build is running (store, installer, source)
  capstan_cli.py     the `capstan` command (built as capstan-cli.exe)
  cli/               its commands: inspect, models, queue (+ the --here session), upgrade
  core/
    hub.py           search (with the type filter), link parsing, file listing, quant grouping
    check.py         fit per quant and which files a download fetches (window + CLI)
    account.py       Hugging Face login (window + CLI)
    service.py       the private pipe between the window and the `capstan` command
    upgrade.py       newer release check, verified installer update
    modeltype.py     what a model does: type badges and filter buckets from Hub metadata
    gguf.py          GGUF header reader over HTTP range requests
    fit.py           memory estimate
    machine.py       GPU (NVML), RAM, drives
    downloads.py     queue: one worker process per file
    worker.py        resumable downloader with SHA-256 check
    store.py         settings, history, header cache, library scan
  ui/                index.html, app.css, app.js, mist.js, tokens.css, assets/
design/
  DESIGN.md          the Brushed Silver Noir design system the UI follows
  icon/              app icon: SVGs, .ico and PNG sizes (16–1024)
tests/               unittest suite: python -m unittest discover -s tests
packaging/
  build.ps1          one command: app bundle, GitHub installer, Store package
  capstan.spec       PyInstaller recipe (Satoshi is never bundled)
  installer/         Inno Setup script for Capstan-<version>-Setup.exe (+ bin on PATH)
  launcher/          bin\capstan.exe for the installer build (runs capstan-cli.exe)
  msix/              Store manifest, logo set and its generator
  store/             Microsoft Store listing text and privacy policy
tools/
  install-shortcut.ps1, capture.py
docs/superpowers/    design specs and implementation plans
```

## Design

The interface follows **Brushed Silver Noir**, the VULLKI design system: a pure black stage, glass surfaces, brushed-silver metal type, and almost no colour. The one exception is the crimson wolf eye, which marks "Won't run". Behind it all moves a live **Mist** shader, kept light (half resolution, 24 fps, paused when hidden) so the GPU stays free for your models. See [`design/DESIGN.md`](design/DESIGN.md).

The icon draws the capstan's job: a brushed-silver block lowered into its bay. Sources and every size are in [`design/icon/`](design/icon/).

## Limitations

- **Windows only for now.** The window handling and drive scan use Win32.
- **Fit lights are for GGUF.** Other formats download fine but show no estimate.
- **NVIDIA only** for VRAM readings (NVML).

## Feedback

Found a bug, or have an idea? Press **Feedback** in the left rail (it opens [vullki.com/feedback](https://vullki.com/feedback/?tool=capstan) in your browser), or [open an issue](https://github.com/Vullki/capstan/issues) here.

## Credits

- [huggingface_hub](https://github.com/huggingface/huggingface_hub) · [pywebview](https://pywebview.flowrl.com/) · [psutil](https://github.com/giampaolo/psutil) · [nvidia-ml-py](https://pypi.org/project/nvidia-ml-py/)
- Icons: [Phosphor](https://phosphoricons.com/) (MIT)
- Fonts: [Inter](https://rsms.me/inter/), [Plus Jakarta Sans](https://fonts.google.com/specimen/Plus+Jakarta+Sans) and [JetBrains Mono](https://www.jetbrains.com/lp/mono/) are bundled (SIL OFL 1.1). [Satoshi](https://www.fontshare.com/fonts/satoshi) by Indian Type Foundry is **not** bundled: its license doesn't allow redistribution, so Capstan fetches it from Fontshare on first run.

## License

[MIT](LICENSE) © 2026 VULLKI. Bundled fonts and icons keep their own licenses (see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)).

## Changelog

See [CHANGELOG.md](CHANGELOG.md).

---

<p align="center"><sub>Made by <b>VULLKI</b> · <a href="https://vullki.com">vullki.com</a></sub></p>

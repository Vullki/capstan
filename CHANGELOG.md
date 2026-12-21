# Changelog

All notable changes to Capstan (called DΛЯK Pull before 1.2.0). The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [Semantic Versioning](https://semver.org/).

## [1.7.0] — 2026-12-21 · decision models and a Feedback button

Design: `docs/superpowers/specs/2026-12-18-decision-model-type-design.md`; plan: `docs/superpowers/plans/2026-12-18-decision-model-type.md`.

### Released
- **GitHub:** [v1.7.0](https://github.com/Vullki/capstan/releases/tag/v1.7.0), marked Latest, on 2026-12-21 with `Capstan-1.7.0-Setup.exe` (27,516,409 bytes, SHA-256 `20670827823164e52cf191b0308bf3262e24a460e2e7286d9254e581ccaa90ca`, the same as GitHub's own digest after upload).
- **Microsoft Store:** `Capstan-1.7.0.msix` (32,758,676 bytes) sent on 2026-12-21 through the Microsoft Store Developer CLI, with "What's new" notes, set to publish as soon as it passes certification. **Passed certification and published** the same day, about 25 minutes after it was sent (Microsoft's "Your submission is processed" email; the Store API reports Published).
- **Feedback page:** the button opens `vullki.com/feedback/`, which went live the same day, before this release.

### Added
- **Decision models get their own type.** They return a probability for each option you give them instead of chatting (Clef, Bosun, Torchcast Decision, LiquidAI d1…). A **Decision** badge on search rows and repo pages, a **Decision** chip in the type filter, and `capstan search --type decision`. Hugging Face has no pipeline tag for them, so Capstan reads the community `decision-model` tag, or a decision word in the repo name plus a decision tag (`typed-decisions`, `jevbench`…). On a repo page, a GGUF port that lost the `decision-model` tag but still carries a decision tag is checked against its base models (up to two steps back).
- **Does this file declare a decision head?** After the fit check reads a decision model's GGUF header, the note under the fit light says what the file holds: "Declares a decision head (clef)", or "No decision head in this file: check the model card for how to run it". `capstan check` prints the same line. Some decision GGUFs are only the weights and need the publisher's own runtime.
- **A Feedback button** in the left rail, above Settings, so it's there from every view. It opens VULLKI's feedback page (`vullki.com/feedback/`) in your browser with Capstan and its version filled in: praise, a bug, an idea or a concern, with an optional email if you want a reply. Capstan sends nothing itself; the page sends your message only when you press Send.

### Changed
- Decision models no longer show as **Text** (or Speech-to-text / Omni); they keep **Vision** when they take images. Their fit keeps the context slider and KV cache, since they read a prompt.
- Model shapes cached by 1.6 and earlier are read again once, to learn about decision heads.

## [1.6.0] — 2026-12-03 · the `capstan` command line

Design: `docs/superpowers/specs/2026-12-01-capstan-cli-design.md`; plan: `docs/superpowers/plans/2026-12-01-capstan-cli.md`.

### Released
- **GitHub:** [v1.6.0](https://github.com/Vullki/capstan/releases/tag/v1.6.0), marked Latest, on 2026-12-03 with `Capstan-1.6.0-Setup.exe` (27,501,858 bytes, SHA-256 `10d979a743bda2efa6bd14eb86d4bd4e1c136d6bafa1777d6ccf419b07bdde04`, checked again after upload).
- **Microsoft Store:** submission 4 (`Capstan-1.6.0.msix`, 32,750,177 bytes) sent on 2026-12-03 through the Microsoft Store Developer CLI, with "What's new" notes, set to publish as soon as it passes certification. The first upload was refused: the Store treats a second app with no Start entry as a "headless app" that needs a waiver. The `capstan` alias now sits on the main app and points at `capstan-cli.exe` (same command, still one Start entry); checked with a test install before resubmitting. **Passed certification and published** (confirmed live on 2026-12-05).
- **Before the release:** a full review caught and fixed four download-queue bugs before they shipped (a cleared download reported as cancelled, a paused download counted twice in the disk check, a partly queued split model, a rare start-up race), and the repository history was cleaned of a personal name in old files, screenshots and one commit message. Code and files at every release are otherwise unchanged; tags `v1.5.0` and `v1.5.1` point to the cleaned commits, and the retired 1.5.0 installer was removed from its release.

### Added
- **The `capstan` command**, for terminals, scripts and AI agents. It runs the same engine as the window: `status`, `machine`, `queue`, `library`, `settings` (get / set, validated), `version`, `doctor`, `search` (`--fits` adds the best quant for this PC), `check` (every quant's fit, or one with `--quant`), `download`, `pause` / `resume` / `cancel` / `clear`, `rm` (to the Recycle Bin), `login` / `logout` / `whoami`, `open`, `upgrade`, `help`, `commands`.
- **Made for agents:** `--json` on every command (NDJSON for progress), fixed exit codes (0 ok, 1 failed, 2 usage, 3 not found, 4 won't fit / no disk, 5 Hugging Face refused, 6 paused), never a prompt, `--yes` for anything that removes or overrides, and `capstan commands --json` describes the whole tool.
- **Downloads from the terminal land in the window's queue.** The window and the command talk over a private named pipe (per Windows user and per build, with a key in the data folder). With the window closed, `capstan download` opens it minimized and returns the job id; `--wait` follows to the end; `--here` downloads in the terminal, and the window takes over if it opens meanwhile.
- **Vision downloads bring their projector** (mmproj, F16 first); split GGUFs come as one download; `--mmproj none` skips it.
- **`capstan upgrade`** checks GitHub Releases; installer builds update in place with `--yes` (Setup checked against the release's SHA-256 first). Store builds point to the Store / `winget upgrade`.
- **Install:** the Store package registers the alias `capstan`; the GitHub installer puts `bin\capstan.exe` on the user PATH (a setup checkbox, removed on uninstall); from source, `capstan.cmd`.

### Changed
- **One Capstan window at a time.** Starting it again (or `capstan open <repo>`) brings the open window forward and opens the repo there, instead of a second window with its own queue writing the same file.
- **New launch flag `--minimized`**, used when the command opens the window for a download.
- The version lives in `app/version.py` (read by the app, the CLI and `packaging/build.ps1`).
- **Bigger download:** the command is its own exe with its own copy of the Python modules (installer about 26 MB, Store package about 31 MB).

### Repository and listing (since 1.5.1)
- **README:** release, Windows, Python, NVIDIA and license badges; **Download for Windows** and **Run from source** buttons; Microsoft's official **Get it from Microsoft** badge, centred, 180 px wide.
- **README banner** (`docs/images/capstan-rig.jpg`): Capstan on a desktop rig with an RTX 3060. The same image now opens the Product Hunt gallery, followed by a VULLKI desk scene and the two real screenshots, and it is the link-preview image of the story page.
- **Screenshots retaken from 1.5.1** (`docs/screenshot-search.png` 1920×1080, `docs/screenshot-repo.png` 1440×1000), so they show the new title bar. Same views and same model as before. They replaced the screenshots on the [Microsoft Store listing](https://apps.microsoft.com/detail/9PDMZQ06VL6B), the [Product Hunt](https://www.producthunt.com/posts/capstan) gallery and the images on the [story page](https://vullki.com/tools/capstan/).

### Store tooling
- **Store updates without the Partner Center website** (`packaging/README.md`): the verified Microsoft Store Developer CLI recipe (upload the `.msix`, edit release notes, submit, poll) and its pitfalls (a draft started on the website blocks the API; pass the `.msix` file, not a folder; send JSON as a file).
- **`packaging/store/store_screenshots.py`**: replaces the Store listing screenshots through the Store submission API, since the CLI has no command for an MSIX app's images. It reuses the CLI's saved sign-in, never prints the secret, has a read-only `--check`, and refuses to run while another submission is pending. Run on 2026-11-27 right after 1.5.1 went live: Store submission 3 (screenshots only) passed certification and was published the same morning: the live listing now has only the two 1.5.1 screenshots, captions included (checked with `--check`).

## [1.5.1] — 2026-11-26 · VULLKI branding

### Released
- **GitHub:** [v1.5.1](https://github.com/Vullki/capstan/releases/tag/v1.5.1), marked Latest, on 2026-11-26 with `Capstan-1.5.1-Setup.exe` (20,953,846 bytes, SHA-256 `1fdde7d14c6b53eaf309174d8f336d54916476cab92c1ff99153ec94b359fc30`, checked again after upload).
- **Microsoft Store:** submission 2 (`Capstan-1.5.1.msix`, 24,744,484 bytes) sent on 2026-11-26 through the Microsoft Store Developer CLI, with "What's new" notes, set to publish as soon as it passes. Pre-processing passed; **published on 2026-11-27** (Partner Center: "Your product is now updated"). The one pre-processing note is the expected `runFullTrust` capability warning, the same as 1.5.0. 1.5.0 itself passed certification on 2026-11-26 and is live on the Store (IARC 3+).
- **Product Hunt:** the 2026-12-01 launch now links the Store listing and `releases/latest`, and its first comment points to the Store.

### Changed
- **Capstan is a VULLKI product, and now says so everywhere.** The title bar shows just the CΛPSTΛN wordmark (the personal tagline next to it is gone), and the Settings about line reads `CΛPSTΛN <version> · by VULLKI`.
- **LICENSE and README** credit VULLKI (© 2026 VULLKI, MIT). Docs and earlier changelog entries no longer carry the personal name.
- **AppUserModelID** is now `VULLKI.Capstan` in the app, the installer shortcuts and `tools/install-shortcut.ps1`. The GitHub installer rewrites its shortcuts on upgrade; the Store build is unaffected (Windows sets its ID).

## [1.5.0] — 2026-11-25 · installer and Microsoft Store

### Added
- **Installs like a normal Windows app.** No Python, pip or git needed any more. Two ways in:
  - **Microsoft Store** (MSIX), listed as **Capstan by VULLKI** ([9PDMZQ06VL6B](https://apps.microsoft.com/detail/9PDMZQ06VL6B)): Microsoft signs it and keeps it updated, with no SmartScreen warning.
  - **`Capstan-1.5.0-Setup.exe`** on GitHub Releases: a per-user install with no admin prompt, Start-menu shortcut, optional Desktop shortcut, and a clean uninstaller that keeps your settings and models. It isn't code-signed, so SmartScreen asks once ("More info → Run anyway").
- **`packaging/`**: one command (`packaging\build.ps1`) builds the app bundle (PyInstaller), the installer (Inno Setup) and the Store package (MSIX with its logo set). Build dependencies are pinned in `packaging/requirements-lock.txt`.
- **Hugging Face login in Settings.** Paste a read token to download gated models. It's checked with Hugging Face and saved where `hf auth login` keeps it, so the CLI and Capstan share it. Log out removes only that active token; the CLI's other saved tokens stay. (The installed app has no `hf` command, so this replaces "run `hf auth login`".)
- **`PRIVACY.md`**: what Capstan sends, to whom, and what it stores (no telemetry, no analytics, no account).
- **Tests** for the installed build: worker command, font migration, token check. 39 tests in all.

### Released
- **GitHub:** [v1.5.0](https://github.com/Vullki/capstan/releases/tag/v1.5.0) on 2026-11-25 with `Capstan-1.5.0-Setup.exe` (20,955,485 bytes, SHA-256 `e1a54855ae8f3702260c39dc7b58c3f89db4868c3e542e6f23a2623cff4def4a`, checked again after upload).
- **Microsoft Store:** submission 1 sent on 2026-11-25 as **Capstan by VULLKI** (package `Vullki.CapstanbyVULLKI` 1.5.0.0, x64), free in all 240 markets, category Developer tools, set to publish as soon as it passes certification. Status at submission: *In certification*. What each Partner Center page needed is in `packaging/store/listing.md`.
- **Product Hunt:** launch [Capstan](https://www.producthunt.com/posts/capstan) submitted on 2026-11-26, scheduled for 2026-12-01 at 00:00 Pacific. Free, open source, solo maker; links to the repo, the [story page](https://vullki.com/tools/capstan/) and this release. The Store link will be added once certification passes.
- **Windows App Certification Kit** on the MSIX before submitting: overall result WARNING (passes), 22 of 24 tests. The two flags are explained in `packaging/README.md`.

### Changed
- **Satoshi now lives in the data folder** (`%APPDATA%\Capstan\fonts`) instead of the app's own folder, which is read-only once installed. The UI loads it through the bridge. Existing copies are carried over on first run. It's still never bundled: the build stops if a Satoshi file ends up in the package.
- **Downloads in the installed build** run as `Capstan.exe --worker` (there's no `python.exe` to start). From source they still run `python -m core.worker`.
- Inside the Store package, Windows owns the app's taskbar identity, so Capstan no longer sets its own there.

### Notes
- In the Store build, Windows keeps the app's data in its own per-package folder (`%LOCALAPPDATA%\Packages\<Capstan package>\LocalCache\Roaming\Capstan`). Settings from a source or installer copy aren't shared with it.
- Verified on Windows 11 (RTX 3060): the bundle on cold first run, the installer (install, launch, uninstall), and the MSIX installed as a packaged app with a real download and SHA-256 check inside it. Not yet tried on Windows 10, non-NVIDIA machines, or a second PC.
- Seen once and not reproduced in two more cold starts: the first-ever launch of the bundle opened minimized.

## [1.4.1] — 2026-11-23 · imatrix files and empty headers

### Fixed
- **Wrong fit lights on unsloth repos.** `imatrix_unsloth.gguf` (importance-matrix calibration data, not a model) was listed as a model row, and being the smallest file it was the one whose header Capstan read. Its header has no layers, so the fit check counted no context cache and every quant looked lighter than it is (Qwen3.8-27B IQ1_S at 16K: 6.3 GB shown, 8.1 GB real). imatrix files now sit under **Other files**, still downloadable.
- **An empty GGUF header is never trusted or cached.** If a header reads back with no layers, the fit falls back to the rough file-size estimate and says so, and old empty entries in the shape cache are ignored.
- **Tests** for both: GGUF grouping (`tests/test_hub_group.py`) and the header guard (`tests/test_api_shape.py`). 33 tests in all.

## [1.4.0] — 2026-11-23 · model type badges and type filter

### Added
- **Type badges** on every search row and repo page: Text, Vision, Omni, Speech-to-text, Text-to-speech, Music, Audio gen (sound effects, text-to-audio), Audio, Image gen, Video gen, Embeddings, or an honest **Unlabeled** when nothing says what a model does.
  - Evidence, strongest first: Hugging Face's own type label, then the repo's tags, then its files. When the official label exists, tags only add types from the same family (a stray `feature-extraction` tag doesn't make a chat model an embedding model). An `mmproj` file means vision input, unless the model is about audio or generates media.
  - About 1 in 5 GGUF repos has no official type (including `unsloth/Qwen3.8-27B-GGUF`); these are still classified from their tags and files. On a repo page, a still-unlabeled repo borrows its base model's type.
  - **Vision · no mmproj** marks repos labeled vision that ship no projector, since image input won't work from the GGUF alone.
- **Type filter** under Sort: All · Text · Vision · Audio · Image · Video · Embeddings, remembered like Sort. A filter runs Hugging Face's own type query and a wider 200-repo search classified by Capstan, in parallel, then merges them, so repos Hugging Face left untagged still show up.

- **Test suite** in `tests/` (standard-library `unittest`, no new dependencies): the type classifier, search merging and the non-chat fit. Run `python -m unittest discover -s tests` from the repo root.

### Changed
- **Non-chat models** (image, video, music, text-to-speech, embeddings) have no context cache: their repo page hides the context slider and KV type, and the fit light counts the file plus runtime overhead.

### Known issues
- On non-chat repos, the fit-cell tooltip still mentions "KV 0.00 GB at 8K context".
- If only the wide 200-repo query fails during a filtered search, untagged repos drop out of the results without a notice.
- An invalid `type_filter` value typed into `settings.json` shows "undefined" in the results heading.
- Text encoders (e.g. `city96/umt5-xxl-encoder-gguf`) borrow Text from their base model and keep the context slider.

## [1.3.2] — 2026-11-23 · machine strip with Windows text scaling

### Fixed
- **Machine strip totals hidden on normal-size windows.** Windows' Accessibility "Text size" makes WebView2 zoom the page (at 114%, a 1264 px window has ~1109 CSS px), so window-size breakpoints misfired. The strip now uses a CSS container query on its own width and drops things in order of importance: gauge width, then drive bars, then totals, then the GPU name. Verified at 1264 px with 114% text (totals shown) and at the 980 px minimum (no overlap).

## [1.3.1] — 2026-11-23 · polish and screenshots

### Fixed
- **Fit text could contradict itself** ("Won't run · needs 11.4 GB · you have 12.0 GB"). The check keeps margins (5% of VRAM, 10% of RAM), so the text now shows the same **usable** figure the check uses. "Won't run" always means needs > usable.
- **Stale UI after updates:** the WebView now runs in private mode, so a cached old stylesheet can never mix with new code.
- **Long repo titles** (e.g. `Qwen3.5-9B-…-GGUF`) split after hyphens, so each piece carries its own metal gradient (DESIGN.md §3.4), and the header has a dark halo over bright Mist.
- **Hero headline:** a stronger, wider halo, so the ends ("model.") keep their edge over the brightest smoke. The home-screen Mist is slightly dimmer (0.32).
- **Machine strip:** near-solid background and visible empty gauge segments, so the VRAM gauge no longer looks broken where the Mist shows through.
- **Settings files with a BOM** (written by Windows PowerShell 5.1 or some editors) are read correctly instead of silently falling back to defaults.

### Added
- **README screenshots:** the search screen, and a repo at 128K context showing Partial (GPU layer counts) and Won't run.
- **`tools/capture.py --pid N --size WxH`:** captures a specific Capstan window at a set size.

## [1.3.0] — 2026-11-23 · open-source ready

### Added
- **MIT license** (`LICENSE`), with third-party font and icon licenses listed.
- **Satoshi fetched on first run** (`app/core/fonts.py`). Satoshi is a Fontshare closed-source font (ITF Free Font License) that may not be redistributed, so the repo no longer carries its files.
  - The app downloads the three weights it uses from Fontshare in the background, then swaps them in live without a restart.
  - Until then, or when offline, the UI uses the bundled Inter Display.
  - Verified: with the files removed, the app fetched all three byte-identical to the originals and switched the headline font live.

### Changed
- **`.gitignore` hardened for a public repo:** excludes the private session memory (`.remember/`), agent config (`.claude/`, `CLAUDE.md`), `.env*`, partial downloads (`*.part`), the Satoshi files, and the original icon handoff files in the root.
- **README:** License section, a first-run font note, and corrected font credits.

## [1.2.0] — 2026-11-23 · renamed to Capstan

### Changed
- **New name: Capstan** (wordmark **CΛPSTΛN**), ahead of an open-source release. A capstan is the winch that hauls heavy loads in under tension. "DΛЯK Pull" was too generic to find, and the new name was checked against PyPI and GitHub for collisions in AI tooling.
- **System-facing names use plain `Capstan`:** window title, `Capstan.lnk`, the AppUserModelID, `Capstan.bat` and `Capstan (debug).bat`, icon files `capstan*`, and the project folder.
- **Data folder:** `%APPDATA%\DARK Pull` → `%APPDATA%\Capstan`, moved automatically on first start. The WebView profile now lives inside it too. The override variable is `CAPSTAN_DATA` (was `DARKPULL_DATA`).
- **Settings → about line:** shows `CΛPSTΛN <version>` and the real data folder.
- **New app icon:** a brushed-silver block lowered into a U-shaped bay, with two motion bars above it. It's the capstan pull, drawn literally.
  - Built on the design system's exact silver stops and brushed grain.
  - The full mark is for large sizes; `capstan-icon-small.svg` is a flatter, brighter mark that stays crisp at 16–32 px.
  - The set: `capstan.ico` (16–256), 13 PNG sizes (16–1024), and black/white glyphs (`design/icon/`).
  - The 1.1.0 wolf icon is archived in `design/icon/wolf-concept/`.

## [1.1.0] — 2026-11-23 · icon, shortcut, window

### Added
- **App icon:** a faceted brushed-silver wolf head whose snout narrows into a download chevron above a landing bar, with one crimson eye (`design/icon/`).
  - `dark-pull.svg` is the full mark; `dark-pull-small.svg` is a simplified mark for 16–32 px.
  - `render.py` renders both through headless Edge into PNGs and a multi-size `.ico` (16–256 px).
- **Window and taskbar icon:** the window gets the wolf icon through `WM_SETICON`. The process sets its own AppUserModelID, so the app has its own taskbar entry instead of grouping under Python.
- **`tools/install-shortcut.ps1`:** creates a Desktop shortcut (add `-StartMenu` for a Start menu one) with the icon and the matching AppUserModelID. It uses the Unicode `IShellLinkW` API, because `WScript.Shell` saves paths as ANSI and broke the `DΛЯK Pull` folder name.
- **Resizable frameless window:** invisible edges and corners. A Win32 loop (`GetCursorPos` + `SetWindowPos`) follows the cursor and keeps the 980×640 minimum.
- **Title bar drag**, done the same way. Double-click maximizes; dragging a maximized window restores it under the cursor.
- **Launch options:** `--open <repo or link>` opens a repo at start; `--view library|queue|settings` opens a view.
- **`tools/capture.py`:** captures the app window to PNG with `PrintWindow`, even when other windows cover it (used for the README screenshots).
- **Title bar mark and favicon.**
- **`DARKPULL_DATA`** environment variable to use another data folder (for tests).

### Fixed
- **Window drag:** pywebview's built-in drag region did not move the window (Python 3.14, WebView2), so it's replaced by our own.
- **Empty-search list:** the list followed "Trending" while "Downloads" was highlighted. It now follows the selected sort, and the heading says which.
- **Hero headline:** the last word lost contrast over bright Mist. The hero now has the soft dark halo from DESIGN.md §3.4.
- **Machine strip at narrow widths:** values overlapped. Below 1180 px it drops totals and drive bars, and the gauge gets finer.
- **Destination drive marker:** the `◂` wrapped onto two lines. It's an underline now.

## [1.0.0] — 2026-11-23 · first build

### Added
- **Backend (`app/core/`):**
  - **Hub:** live search, link parsing (repo IDs, URLs, file links), and file listing with GGUF grouping (split parts merged, mmproj separated, quant detection, sorted small to large).
  - **GGUF header reader** over HTTP range requests. It fetches only the metadata (a few MB), with no extra dependency.
  - **Fit estimator:** weights + KV cache + CUDA overhead; handles hybrid linear-attention and sliding-window layers; computes partial-offload GPU layers; f16/q8_0/q4_0 KV cache.
  - **Machine stats** through NVML, psutil and disk usage, naming known model runners that hold VRAM.
  - **Download queue:** one worker process per file, pause/resume/cancel, persisted across restarts.
  - **Resumable downloader** of our own, with a `.part` file, HTTP Range, retries and a SHA-256 check.
  - **Store:** settings, history, header cache and library scan in `%APPDATA%\DARK Pull`.
- **UI (`app/ui/`):**
  - frameless window with a glass title bar, the machine strip (segmented VRAM gauge) and a side rail
  - Search, Repo, Queue, Library and Settings views
  - Mist background (half resolution, 24 fps, pauses when hidden), word-split metal headlines, blur-in rows, toasts, and a native `<dialog>` for confirmations
  - bundled fonts (Satoshi, Inter Display, Plus Jakarta Sans, JetBrains Mono) and Phosphor duotone icons
- **Launchers:** `DARK Pull.bat` and `DARK Pull (debug).bat`.

### Verified
- **GGUF headers** parsed for Qwen3.5 9B (hybrid: 8 full-attention layers of 33), Llama 3.2 3B and Gemma 3 4B (sliding window 1024). The Llama 3B KV cache at 8K is 896 MiB, the same figure llama.cpp reports.
- **Downloader:** stopped at 86 MB, resumed from byte 85,983,232, finished, and the SHA-256 matched Hugging Face.
- **Queue:** run, pause, resume and done, with history and UI events, tested headlessly with a separate data folder.
- **App window:** launches with the live machine strip, trending search results and the Settings view (seen on screen). It read a GGUF header from a repo opened in the UI, and the log is clean.

### Not verified yet
- The fit lights and context slider in the repo view were not watched on screen during this build (the window was in use at the time).
- Library delete (Recycle Bin) and the folder picker were not clicked through.

### Changed from the spec
- **Downloads use our own resumable downloader, not `hf_hub_download`.** In `huggingface_hub` 2.x, `hf_hub_download` writes each run to a new temp file and deletes it on failure, so it never resumes. With Xet the partial file stays at 0 bytes. Measured on this line: HTTP and Xet both took about 78 s for 851 MB.

## [0.0.0] — 2026-11-23 · setup

### Added — 2026-11-23
- **Project folder and structure:** `design/`, `app/core/`, `app/ui/assets/{fonts,icons}`.
- **`design/DESIGN.md`:** a pinned copy of `#DΛЯK_DESIGNS/designv2.md` (Brushed Silver Noir v2, system 1.1.0).
- **`design/reference-shaders.js`:** the Mist and liquid-chrome shader from `#DΛЯK_DESIGNS`, kept for reusing the Mist background.
- **`app/ui/tokens.css`:** DESIGN.md §2 tokens unchanged, plus app additions: dense surface steps, a compact type scale, spacing, fit-status tokens, progress-bar metal, and app motion durations.
- **`SPEC.md`:** features, architecture, the fit-estimate method, the design mapping, layout, and build order.
- **No app code yet.**

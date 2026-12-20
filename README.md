<div align="center">

# 🔄 LocalShift

**Drag a file. Pick a format. Done — entirely offline.**

An offline app for converting, compressing, organizing and protecting images and PDFs in a shared Workspace on macOS and Windows.

![Platform](https://img.shields.io/badge/platform-macOS%2014%2B-lightgrey?logo=apple)
![Python](https://img.shields.io/badge/python-3.11%2B-blue?logo=python&logoColor=white)
![UI](https://img.shields.io/badge/UI-PySide6%20(Qt)-41cd52?logo=qt&logoColor=white)
![Offline](https://img.shields.io/badge/network-none-success)
![Version](https://img.shields.io/badge/version-0.5.0-orange)
![License](https://img.shields.io/badge/license-AGPL--3.0-blue)

[Features](#-features) · [Quick start](#-quick-start) · [How to use](#-how-to-use) · [Settings](#%EF%B8%8F-settings) · [Troubleshooting](#-troubleshooting) · [Development](#-development)

</div>

<!-- Add a screenshot or GIF of the radial wheel here, e.g.:
<p align="center"><img src="docs/wheel.gif" width="640" alt="LocalShift radial wheel"></p>
-->

---

## ✨ Features

| | |
|---|---|
| 🎯 **macOS radial drag wheel** | Hold <kbd>Shift</kbd> while dragging a file and a wheel of target formats appears at your cursor. Drop onto a format to convert. |
| 🧰 **Full workspace** | Six tools in one window: convert, PDF, compress, organize, protect and inspect. |
| 🔒 **Offline processing** | LocalShift processes files locally and does not upload them. |
| 🖼️ **Many formats** | JPG, PNG, WEBP, HEIC/HEIF, AVIF, TIFF, BMP, GIF, PDF (and SVG as output). |
| 📄 **PDF tools** | Merge, split, extract, reorder, compress, password-protect, unlock, redact and remove metadata. |
| 🔎 **Offline OCR** | Read text from images and scanned PDFs. Exports `.txt` using Apple Vision on macOS or Tesseract with English data on Windows. |
| 🛡️ **File safety** | Exclusive output filenames, size and pixel limits, and separate outputs that preserve the originals. |

---

## 📋 Requirements

- **macOS 14.0 or later** with Python 3.11+
- **Windows 10 (1809 or later) or Windows 11, x64** with CPython 3.12 for development and packaging
- An internet connection *only* to install dependencies (the app itself never uses the network)

---

## 🗳️ Downloads
[![Download LocalShift](https://img.shields.io/badge/Download_LocalShift-v0.5.0-blue?style=for-the-badge&logo=apple)](https://github.com/Divyanshu-v18/LocalShift/releases/download/v0.5.0/LocalShift-0.5.0-arm64.dmg)

**macOS 14+ | Apple Silicon | 182 MB**

---

### First Launch on macOS

LocalShift is currently distributed without Apple notarization.
When opening the app for the first time, macOS may display
a security warning stating that Apple could not verify the application.

If you downloaded LocalShift from the official GitHub Releases
page and trust the application, follow these steps:

1. Open `LocalShift.app`.
2. If a security warning appears, click **Done**.
3. Open **System Settings**.
4. Navigate to **Privacy & Security**.
5. Scroll down to the **Security** section.
6. Click **Open Anyway** next to LocalShift.
7. Confirm by clicking **Open Anyway** again.

LocalShift should now launch normally. You may need to repeat
these steps after installing a new version.

For more information, see
[Apple's official support guide](https://support.apple.com/en-in/102445).

---

## 🚀 Quick start

> **Important:** the code is a Python package named `localshift_py`, so the cloned folder **must** be called `localshift_py`.

### macOS

```sh
# 1. Get the code
mkdir LocalShift && cd LocalShift
git clone https://github.com/Divyanshu-v18/LocalShift.git localshift_py

# 2. Create and activate a virtual environment
python3 -m venv .venv-localshift
source .venv-localshift/bin/activate

# 3. Install dependencies
python -m pip install -r localshift_py/requirements.txt

# 4. Launch (run from the LocalShift folder, one level above localshift_py)
python -m localshift_py.main
```

LocalShift appears as an icon in your **menu bar** (it has no Dock icon). Click it to get started.

> **Tip:** to try the wheel without any global drag detection, run `python -m localshift_py.ui.demo`.

### Windows (source)

Run these PowerShell commands from the folder containing the `localshift_py` checkout.

```powershell
py -3.12 -m venv .venv-localshift
.\.venv-localshift\Scripts\python.exe -m pip install --only-binary=:all: -r localshift_py/requirements.txt
.\.venv-localshift\Scripts\python.exe -m localshift_py.main
```

Right-click the LocalShift icon in the notification area and choose **Open LocalShift**. Workspace opens automatically if the tray is unavailable. In that mode, closing Workspace minimizes it to the taskbar. Use **Quit LocalShift** in Workspace or **Quit** in the tray to exit.

Open a Workspace tool to choose local files or drop one or more eligible files from Explorer. The Windows contextual drag wheel is deferred and has no implementation. The [W3.1 feasibility notes](WINDOWS_DRAG_WHEEL_FEASIBILITY.md) record the technical blocker.

For **File information → Read text from files**, install [Tesseract OCR for Windows](https://tesseract-ocr.github.io/tessdoc/Installation.html) and its English language data. LocalShift looks for `tesseract.exe` under Program Files or in an absolute directory on `PATH`, with `eng.traineddata` in the engine's `tessdata` subdirectory. For a custom install, set `LOCALSHIFT_TESSERACT_EXE` to the absolute executable path and `LOCALSHIFT_TESSDATA_DIR` to the absolute directory containing `eng.traineddata`. Recognition runs locally and LocalShift does not download language data.

For the future W4 bundle, stage `ocr/tesseract.exe`, its runtime DLLs alongside it, and `ocr/tessdata/eng.traineddata`. The source runner uses the local install described above.

Choose files on local drive-letter volumes, including removable drives. LocalShift accepts fully available OneDrive files when their parent folders are also available locally. Download cloud-only items first. UNC shares, mapped and substituted drive letters, symbolic links, junctions, and other unsupported reparse points are rejected for input and output. A folder managed by OneDrive may still be synced by Windows after a local save.

Windows conversion paths are limited to 259 UTF-16 code units, with up to 255 per filename or folder name. If a generated suffix or collision number exceeds the limit, choose a shorter save folder or input filename.

Windows desktop validation requires an interactive Windows 10/11 session. Check tray and taskbar access, foreground activation, restored geometry after moving between monitors at different scaling levels, and keyboard focus. With Qt 6.10 or newer, launch Workspace in a system contrast theme and check the controls and result text.

For output validation, use a standard Windows account and test concurrent saves, sharing locks, denied delete permissions, and interrupted copying on NTFS and removable volumes. Cleanup can leave a partial or temporary file when a handle is locked or ownership cannot be verified. A forced process termination may leave a partially copied output.

---

## 📖 How to use

### Option A — The drag wheel (macOS)

1. Start dragging an image or PDF from Finder.
2. **Hold <kbd>Shift</kbd>** — the radial wheel appears at your cursor.
3. Drop the file onto the format you want (e.g. `WEBP`, `PNG`, `PDF`).
4. The converted file is saved next to the original (or in your chosen folder).

Dragging several files at once works too — only formats available for *all* of them are shown.

### Option B — The workspace

1. Choose **Open LocalShift** from the macOS menu bar or Windows tray.
2. Choose a tool card, then drop in or pick your files.
3. Set the options, choose a save location, and run it.

| Tool | What it does |
|---|---|
| **Convert images** | Convert to JPG/JPEG, PNG, WEBP, HEIC/HEIF, AVIF, TIFF, BMP, GIF or raster-embedded SVG, as available. |
| **Convert PDF** | Turn images into PDFs, combined or separate, or save PDF pages as PNG/JPG/JPEG. |
| **Reduce file size** | Compress images and PDFs, or target a size in KB for supported images. |
| **Organize PDF** | Merge PDFs, split PDFs, extract pages or reorder pages. |
| **Protect files** | Password-protect or unlock PDFs, and redact areas or remove metadata from images and PDFs. |
| **File information** | View details and hidden metadata, export TXT/PDF reports, read text with OCR. |

Successfully processed files leave the queue; failed ones stay so you can retry. Closing Workspace leaves the app running in the menu bar or tray, or minimizes it to the taskbar in Windows trayless mode.

### Menu-bar menu

| Item | Purpose |
|---|---|
| *(status line)* | Shows the last result or error |
| **Open LocalShift** | Opens the workspace window |
| **Enable drag wheel** | Turn the wheel on or off |
| **Settings** | Output folder, quality, wheel trigger, notifications |
| **Quit** | Exit the app (<kbd>⌘</kbd><kbd>Q</kbd> in the workspace) |

---

## ⚙️ Settings

Open **Settings** from the menu bar, Windows tray, or Workspace.

| Setting | Default | Notes |
|---|---|---|
| Save location | Beside the original file | Or always save to a folder you choose. If that folder disappears, LocalShift falls back to the source folder. |
| Image quality | 90 | For lossy formats (1–100) |
| Drag wheel | On | macOS only |
| Wheel trigger | <kbd>Shift</kbd> | macOS only. Also supports <kbd>Option</kbd> and *Always show*. |
| Reveal after conversion | Off | Open the result in Finder or File Explorer. |
| Notifications | On | Completion and error alerts |
| Reduce Motion | Follows macOS | macOS drag-wheel accessibility setting. |
| Polling fallback | Off | macOS drag-wheel fallback. |

On macOS, settings and Workspace geometry are stored in `~/Library/Application Support/LocalShift/`.
On Windows, `settings.json` and `workspace-window.ini` are stored in `%LOCALAPPDATA%\LocalShift\`.
If `LOCALAPPDATA` is missing or does not specify a valid absolute path, LocalShift uses `AppData\Local\LocalShift\` under the Windows user profile. LocalShift reports access errors and keeps using the configured location so settings stay in one place.

---

## 🔐 macOS permissions

LocalShift asks for **nothing automatically**. If the drag wheel doesn't appear, you may need to grant:

- **System Settings → Privacy & Security → Input Monitoring** — add the app or terminal you launch it from, then relaunch.
- **Accessibility** — only if the diagnostics suggest it's needed.
- **Files and Folders** — if you work in protected folders such as Documents or Desktop.
- **Notifications** — if you want completion alerts.

No Screen Recording or Full Disk Access is ever requested.

---

## 🛠️ Troubleshooting

| Problem | Try this |
|---|---|
| The wheel never appears | Check the wheel is enabled, confirm the trigger key in Settings, grant **Input Monitoring**, relaunch, then try enabling the **polling fallback**. |
| Need to see what's happening | Run `python -m localshift_py.main --diagnose` to log raw mouse events and permission checks. |
| "File is really a …" error | The file's extension doesn't match its real contents. Rename it correctly. |
| HEIC/HEIF/AVIF won't convert | Run `python -m localshift_py.core.formats` to see which codecs are working on your machine. |
| Output folder error | The output folder must already exist. |
| PDF is rejected | Locked/encrypted PDFs must be unlocked first (use **Protect files**). |
| No notifications | Check LocalShift Settings and your system notification settings. On macOS, notification delivery can depend on the app bundle. On Windows, alerts require an available system tray. |

**Log file** on macOS is `~/Library/Logs/LocalShift/localshift.log`. On Windows it is `%LOCALAPPDATA%\LocalShift\Logs\localshift.log`, with the same user-profile fallback as settings.

Logs can contain file names and paths, so review them before sharing.

---

## 📏 Limits and good-to-know

- Animated or multi-frame images are rejected (workspace *Convert images* uses the first frame only).
- Default limits are **200 MiB** per input, **50 megapixels** per image and **200 PDF pages**. Where the Workspace offers a rendering DPI control, it starts at **120 DPI**.
- PDF redaction and cleaning create a **new image-only PDF** — searchable text, forms, links and attachments are not kept.
- Redaction and metadata-removal are best-effort tools. **Always check the saved output**, and treat the original as sensitive.
- Your original files are never overwritten; outputs get unique names.

---

## 🧪 Development

```sh
# From the localshift_py repository root
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python run_tests.py
```

The runner starts pytest from the package parent, so `localshift_py` imports
correctly and the repository's `platform` directory does not shadow Python's
standard-library `platform` module. Pass pytest options after `run_tests.py`.

### Use the conversion engine from Python

```python
from pathlib import Path
from localshift_py.core.converter import convert
from localshift_py.core.formats import available_targets
from localshift_py.core.errors import ConversionError

source = Path.home() / "Downloads" / "photo.png"
print(available_targets([source]))      # formats you can convert to

try:
    outputs = convert(source, "WEBP")   # returns list[Path]
    print(outputs)
except ConversionError as error:
    print(error)
```

### Project layout

```
localshift_py/
├── main.py              # App entry point
├── application.py       # Desktop controller
├── core/                # Conversion, compression, edit, PDF, OCR, metadata (no UI)
├── ui/                  # Radial wheel and workspace window (PySide6)
├── platform/            # macOS and Windows adapters
├── tests/               # Automated tests
├── setup.py             # py2app packaging config
└── requirements*.txt
```

### Packaging a `.app` (experimental)

```sh
python -m pip install -r localshift_py/requirements-packaging.txt
./localshift_py/build.sh      # builds only; does not launch
```

Packaging has not been fully validated yet — code signing, bundled plugins and notifications still need testing on macOS.

### Packaging for Windows

The [Windows build guide](WINDOWS_BUILD.md) covers native preflight, offline OCR staging, the portable ZIP and the optional per-user installer. A native x64 Windows build and clean-machine validation are pending.

---

## ✅ Project status

| Area | Status |
|---|---|
| Radial drag wheel and conversion | Verified on macOS (earlier build) |
| Workspace window, guard and Stage 6–9 tools | Implemented; **macOS UI verification still in progress** |
| Offline OCR | Apple Vision on macOS and Tesseract English on Windows. Native Windows verification pending. |
| `.app` packaging | Not yet validated |
| Windows | Shared Workspace with file selection and drag-and-drop, plus a system tray. The contextual drag wheel is deferred. Packaging configuration is prepared for native validation. |

<details>
<summary><strong>Technical notes (for contributors)</strong></summary>

- **Offline guarantee:** production code has no network-client imports; `tests/test_offline_imports.py` checks `socket`, `urllib`, `requests` and `http.client`. This is not an OS-level sandbox, and native dependencies are not network-audited.
- **Safe output** uses exclusive filename reservation and ownership-checked cleanup. Windows accepts eligible local drive paths and fully available cloud files under the rules above.
- **Drag detection:** uses native macOS mouse/pasteboard observation as a *candidate* signal; real drops are delivered through Qt. Only one radial job runs at a time. The wheel dismisses on drag-leave or mouse release (250 ms grace).
- **Workspace guard:** the wheel is suppressed only when the cursor is positively over the LocalShift workspace window. Unknown results allow the wheel.
- **Dependencies:** pinned in `requirements.txt` (`Pillow==13.0.0`, `pillow-heif==1.9.0`, PyMuPDF, PySide6-Essentials, pillow-avif-plugin, PyObjC frameworks). Tests have not yet been run against these exact pins.
- **Diagnostic log lines:** `WHEEL_TRIGGER`, `WORKSPACE_GUARD`, `WORKSPACE_DROP`, `WORKSPACE_QUEUE` describe each decision the app makes.
- **Settings internals:** JSON writes are atomic; malformed JSON falls back to defaults. Window geometry lives in `workspace-window.ini`.

</details>

---

## 📜 Licence and third-party notices

LocalShift is intended to be released under the **GNU Affero General Public License version 3.0 only (AGPL-3.0-only)**. The official licence text in [`LICENSE`](LICENSE) is unchanged. Copyright ownership authority for all LocalShift source contributions is not yet verified; see [`COPYRIGHT.md`](COPYRIGHT.md).

Third-party dependencies retain their own licences. The inspected dependency versions, native codec inventory, required notices, and unresolved release-specific conditions are recorded in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md). In particular, the pillow-heif 1.9.0 binary-wheel manifest describes its wheel licence as “GPLv2” while the x265 component grant permits GPL version 2 or later; the wheel-wide wording still needs authoritative clarification. Qt is intended to use its LGPL-3.0-only route, subject to replacement/relinking and notice requirements.

For binary releases, the exact release source, dependency source/provenance, build scripts, Qt replacement instructions, and applicable installation information must accompany the corresponding release. See [`legal/CORRESPONDING_SOURCE.md`](legal/CORRESPONDING_SOURCE.md). These records are not a claim that an existing app or DMG satisfies those requirements.

---

<div align="center">

Made for people who want file conversion without handing their files to the internet.

</div>

<div align="center">

# 🔄 LocalShift

**Drag a file. Pick a format. Done — entirely offline.**

A macOS menu-bar app that converts, compresses, edits and protects images and PDFs on your own Mac. Nothing is uploaded, ever.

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
| 🎯 **Radial drag wheel** | Hold <kbd>Shift</kbd> while dragging a file and a wheel of target formats appears at your cursor. Drop onto a format to convert. |
| 🧰 **Full workspace** | Six tools in one window: convert, PDF, compress, organize, protect and inspect. |
| 🔒 **100% offline** | The app contains no networking code. Your files never leave your Mac. |
| 🖼️ **Many formats** | JPG, PNG, WEBP, HEIC/HEIF, AVIF, TIFF, BMP, GIF, PDF (and SVG as output). |
| 📄 **PDF tools** | Merge, split, extract, reorder, rotate, watermark, password-protect, redact. |
| 🔎 **Offline OCR** | Read text from images and PDFs using Apple Vision, saved as `.txt`. |
| 🛡️ **Safe by design** | Atomic file writes, size/pixel limits, no overwriting your originals. |

---

## 📋 Requirements

- **macOS 14.0 or later** (Windows is not supported yet — only a stub exists)
- **Python 3.11+**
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

---

## 📖 How to use

### Option A — The drag wheel (fastest)

1. Start dragging an image or PDF from Finder.
2. **Hold <kbd>Shift</kbd>** — the radial wheel appears at your cursor.
3. Drop the file onto the format you want (e.g. `WEBP`, `PNG`, `PDF`).
4. The converted file is saved next to the original (or in your chosen folder).

Dragging several files at once works too — only formats available for *all* of them are shown.

### Option B — The workspace

1. Click the menu-bar icon → **Open LocalShift**.
2. Choose a tool card, then drop in or pick your files.
3. Set the options, choose a save location, and run it.

| Tool | What it does |
|---|---|
| **Convert images** | Change photos to JPG, PNG, WEBP, HEIC, AVIF, TIFF, BMP or GIF. |
| **Convert PDF** | Turn images into PDFs (combined or separate), or save PDF pages as PNG/JPG. |
| **Reduce file size** | Compress images/PDFs, optionally to a target maximum size in KB. |
| **Edit images** | Resize, crop, rotate and flip while keeping the original format, with a before/after preview. |
| **Organize PDF** | Merge, split, extract/reorder pages, rotate pages, add a text watermark. |
| **Protect files** | AES-256 password protection, unlock, redact areas, remove metadata. |
| **File information** | View details and hidden metadata, export TXT/PDF reports, read text with OCR. |

Successfully processed files leave the queue; failed ones stay so you can retry. Closing the window leaves the menu-bar app running.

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

Open **Settings** from the menu-bar icon.

| Setting | Default | Notes |
|---|---|---|
| Save location | Beside the original file | Or always save to a folder you choose. If that folder disappears, LocalShift falls back to the source folder. |
| Image quality | 90 | For lossy formats (1–100) |
| Drag wheel | On | Can be turned off |
| Wheel trigger | <kbd>Shift</kbd> | Also: <kbd>Option</kbd> or *Always show* |
| Reveal in Finder | Off | Show the result after converting |
| Notifications | On | Completion and error alerts |
| Reduce Motion | Follows macOS | Respects your accessibility setting |
| Polling fallback | Off | Enable only if the wheel doesn't appear (see Troubleshooting) |

Settings are stored in `~/Library/Application Support/LocalShift/settings.json`.

---

## 🔐 Permissions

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
| No notifications | Notifications may not be delivered when run from source; they depend on a proper app bundle. |

**Log file:** `~/Library/Logs/LocalShift/localshift.log`  
Logs can contain file names and paths, so review them before sharing.

---

## 📏 Limits and good-to-know

- Animated or multi-frame images are rejected (workspace *Convert images* uses the first frame only).
- Default limits: **200 MiB** per input, **50 megapixels** per image, **200 PDF pages**, PDF rendered at **144 DPI**.
- PDF redaction and cleaning create a **new image-only PDF** — searchable text, forms, links and attachments are not kept.
- Redaction and metadata-removal are best-effort tools. **Always check the saved output**, and treat the original as sensitive.
- Watermark text supports Latin-1 characters only.
- Your original files are never overwritten; outputs get unique names.

---

## 🧪 Development

```sh
# From the LocalShift folder (parent of localshift_py), venv active
python -m pip install -r localshift_py/requirements-dev.txt
python -m pytest -q -rs localshift_py/tests
```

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
├── application.py       # Menu-bar controller
├── core/                # Conversion, compression, edit, PDF, OCR, metadata (no UI)
├── ui/                  # Radial wheel and workspace window (PySide6)
├── platform/            # macOS integration (Windows = stub)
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

---

## ✅ Project status

| Area | Status |
|---|---|
| Radial drag wheel and conversion | Verified on macOS (earlier build) |
| Workspace window, guard and Stage 6–9 tools | Implemented; **macOS UI verification still in progress** |
| Offline OCR (Apple Vision) | Works; language accuracy not fully verified |
| `.app` packaging | Not yet validated |
| Windows | Not implemented |

<details>
<summary><strong>Technical notes (for contributors)</strong></summary>

- **Offline guarantee:** production code has no network-client imports; `tests/test_offline_imports.py` checks `socket`, `urllib`, `requests` and `http.client`. This is not an OS-level sandbox, and native dependencies are not network-audited.
- **Safe output:** unique filenames are reserved with `O_CREAT | O_EXCL`; failed jobs remove partial outputs where possible. Mounted cloud/network volumes work as normal paths, but LocalShift cannot detect cloud-backed files.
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

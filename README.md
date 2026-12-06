# LocalShift Python — Stages 1–9

Offline-oriented quick conversion and macOS menu-bar radial wheel. Python 3.11+; macOS 13+ is the packaging target. The original Swift project and all five Stage 2 core Python files are unchanged. The user verified the original Stages 1–5 drag-and-drop behavior on macOS (249 passed, 2 Linux-only skips in that Mac run). The integrated workspace, new guard and Stage 6–9 native UI have not been verified on macOS. The standalone demo remains independent of global drag detection.

## Installation and source run (macOS)

From the project root containing `localshift_py/`:

```sh
python3 --version
python3 -m venv .venv-localshift
source .venv-localshift/bin/activate
python -m pip install -r localshift_py/requirements-macos.txt
python -m pip install -r localshift_py/requirements-dev.txt
# Optional HEIC/HEIF support and AVIF fallback; native Pillow AVIF is preferred.
python -m pip install -r localshift_py/requirements-codecs.txt
python -m localshift_py.core.formats
python -m pytest -q -rs localshift_py/tests
python -m localshift_py.ui.demo
python -m localshift_py.main
# Run instead of the normal app to trace native mouse events:
python -m localshift_py.main --diagnose
```

`requirements.txt` is the portable core, `requirements-ui.txt` includes core + Qt, `requirements-macos.txt` includes Qt + Cocoa/Quartz/UserNotifications/Vision, `requirements-dev.txt` adds pytest to the core, `requirements-codecs.txt` adds optional plugins, and `requirements-packaging.txt` adds py2app. Installation of dependencies can require the internet; the application has no networking functionality. Do not run the Swift app and Python app simultaneously during initial drag testing.

## Native lifecycle and settings

Menu-bar actions: Open LocalShift, Enable drag wheel, Output folder, Settings, Open log, Quit. The disabled first item shows the last status or error; a completion or invalid-input notification is attempted when enabled. By default hold Shift while dragging a file to show the wheel. Settings → Drag wheel also offers Hold Option and Always show. Pressing the selected modifier after the drag begins can still show the wheel; releasing it after presentation does not cancel the drop. An unrequested drag stays unarmed; only the waiting gate polls modifier state, and mouse-up clears the wait. The existing workspace guard must also allow presentation. `WHEEL_TRIGGER required=shift held=false result=ignore` records the initial decision; a later `held=true result=show` means the modifier gate allows presentation (the workspace guard is checked next). Native drag observations are candidates only, and actual local Qt URL drops are required. The wheel is fixed at the cursor's initial position (clamped to that screen) and dismisses on drag leave or mouse release (250 ms grace to allow Qt drop delivery). Only one job is processed at once. Each physical press and drag session is tracked separately, preventing reuse after cancellation or completion. Worker completion includes its own session ID. Multiple files convert independently, and only common available targets appear.

Preferences: `~/Library/Application Support/LocalShift/settings.json`. Defaults: output beside input, quality 90, wheel enabled, Shift trigger, reveal disabled, notifications enabled, follow macOS Reduce Motion, polling fallback disabled. JSON settings writes are atomic. Malformed JSON falls back to defaults and logs a warning; settings changes use the native tray and Qt dialog. Choose “Beside the original file” or “Always save to this folder” in Settings; the tray uses the same validated preference. If the saved folder disappears, the app warns and falls back to the source directory. Window geometry is stored in workspace-window.ini. The polling fallback is selectable in Settings; even with it off, a lightweight heartbeat reconciles mouse-up and late pasteboard population after an observed drag event. Accessibility preferences are read at each wheel presentation, not live while it is visible.

## Permissions and diagnostics

No permissions are proactively requested for input monitoring or accessibility. In System Settings → Privacy & Security → Input Monitoring, grant access to the actual launching binary/app if necessary and relaunch it. `--diagnose` logs the result of the Quartz listen-event preflight and Accessibility trust check; these are hints, not proof that global mouse monitoring is blocked or working. Accessibility (Privacy & Security → Accessibility) should only be granted if needed after diagnostics; no simulated input is used. Protected folders can require Files and Folders access, and native notifications may require permission under System Settings → Notifications. No Screen Recording or Full Disk Access is requested. Source-run notification delivery may not be supported because Python does not necessarily have a proper application bundle identity; packaged notification delivery remains untested too.

The terminal and `~/Library/Logs/LocalShift/localshift.log` record state transitions, monitor registration, pasteboard change counts and URL counts, Qt entry/hover/drop/leave, conversion results and errors. Diagnostic mode also logs the observed mouse event types, timestamps, coordinates and polling state. No general clipboard contents or file bodies/passwords are intentionally logged; file names, paths and exception details can be present, so treat the logs as private. A log over 2 MB is rotated on next startup; diagnostic sessions can grow the log until restart. If the log cannot be created, terminal logging continues. The source runner on non-Darwin exits with code 2 before loading PyObjC or Qt.

A registered global monitor does not prove it sees Finder's drag tracking events. The named drag pasteboard may be inaccessible, stale or fail to expose file URLs early; polling does not bypass that restriction. The adapter never synthesizes events, reads the general clipboard or converts based on mouse release. If both observation methods fail, a different supported native integration would be needed. The user verified Finder drop delivery and nonactivating wheel behavior in the earlier build. All-Spaces/full-screen behavior and native NSVisualEffectView composition still require verification. Blur is a separate mouse-transparent native child panel ordered behind the Qt artwork; it is disabled for Reduce Transparency or Increase Contrast. If native configuration fails the code logs the failure and retains the Qt flags/painted fallback. Focus and drag behavior were verified by the user on the earlier build; stacking across Spaces, blur appearance and the integrated workspace build remain unverified.

## Core API and conversion limits

```python
from pathlib import Path
from localshift_py.core.converter import convert
from localshift_py.core.formats import available_targets, capabilities
from localshift_py.core.settings import Settings
from localshift_py.core.errors import ConversionError

source = Path.home() / 'Downloads' / 'photo.png'
print(available_targets([source]))
print(capabilities())
try:
    print(convert(source, 'WEBP'))  # list[Path], even for one output
except ConversionError as error:
    print(error)
settings = Settings(output_dir=Path.home() / 'Downloads')
# convert(source, 'PDF', settings=settings)
```

The core handles static images and PDF rasterization; animated/multiframe images are rejected, SVG is raster embedding output-only, PDF input targets PNG/JPG/JPEG. PDFs are rendered page by page, and image-to-PDF produces one PDF per input. Inputs normalize to 8-bit RGB/RGBA; metadata/ICC preservation is not guaranteed. PyMuPDF serves both PDF directions; img2pdf is not required. HEIC/HEIF depend on an operational optional plugin. AVIF prefers Pillow's built-in encoder. Default limits are 200 MiB input, 50 megapixels per image/page, 200 PDF pages and 200 megapixels across rendered pages; 144 DPI for PDF. Locked/encrypted PDFs are rejected. These limits describe the radial converter. The separate workspace also provides advanced image/PDF tools and offline OCR; see below.

The output folder must exist. Unique filenames are reserved with exclusive creation (O_CREAT | O_EXCL), then encoded data is copied into the owned descriptor. Hard links are not needed. Mounted cloud and network volumes can be used via ordinary filesystem paths; LocalShift never requests a cloud download or opens a network connection itself. The OS may synchronize or access a remote mounted volume. Final files can be visible during copying; ordinary failures remove partial outputs and temporary files, but abrupt process termination or filesystem removal can prevent cleanup. Multi-page failure rolls back the job's published outputs where possible; process-crash transactions are not guaranteed. Missing codecs, invalid files, folders, corrupt files, and permission/output failures are reported through status and logs, plus optional notifications.

## Workspace (Stages 6–9)

Choose **Open LocalShift** from the menu bar. The dark seven-card workspace shares the existing preferences but uses a separate serialized background worker pool. All tools have a picker, local file drop zone, operation options, a current-batch status line and failure details. Successfully processed sources leave the queue; failed sources remain for retry. Clear empties the queue; input order is the order files were added. File-information view reports retain their actual content until the next run or operation change. Optional automatic Reveal in Finder remains controlled by Settings. Close the window to leave the menu-bar app running. Command-Q is the workspace quit shortcut; the existing Settings dialog uses its standard acceptance action.

- Convert images: all available Stage 6 encoders; first frame only for animated/multi-image input. Convert PDF: ordered combined or separate PDFs, PNG/JPG/JPEG page exports. OCR is available under File information only.
- Reduce file size: Same-format image compression and decimal KB maximum (1–100000 KB; quality search for lossy formats, then dimensions may shrink down to a 16-pixel longest edge). JPEG/WebP/HEIC/HEIF/AVIF quality is applicable; PNG lossless optimization, TIFF Deflate, GIF palette optimization, and BMP exact palette when possible. Pillow does not encode BMP RLE. Multi-frame compression is rejected rather than silently losing frames. Transparency is checked before publication. Both image and PDF compression reject outputs that are not smaller than their sources. PDF compression still uses raster quality and DPI.
- Edit images: longest-edge resize (0 = unchanged, maximum 6000, no upscaling), crop percentages from top left, decimal clockwise rotation with expanded bounds, horizontal/vertical flip. All four edit operations keep the original format and extension, reject animated/multi-frame input, and verify encoded format, dimensions and transparency. Before/after preview caches the bounded full-resolution decode, applies the same transformation and encoder as export, then scales both images together to at most 1200 pixels. Preview is in memory, on the workspace worker, and does not save files; large/expensive codecs may take longer. The preview uses the first file added; clear the queue to choose another first file.
- Organize PDF: merge in queue order; split every page or groups such as `1,3;2,4`, optional remaining pages; extract and reorder unique numbers/ranges; individual rotations such as `1:90;2-3:180`; vector text watermark with Helvetica, Times or Courier, size 8–144 pt, color, 5–50% opacity, 10 placements, and 0/45-degree rotation. Preview uses the same watermark engine on a temporary in-memory page copy. Split/rotate use one PDF per workspace selection. Text fields substitute for Swift's graphical page selectors; Avenir Next and general Unicode watermark text are not available (Latin-1 only). Interactive document features and signatures may be lost or invalidated when rewriting PDFs.
- Protect files: AES-256 password protection (8–32 printable ASCII), authorized one-attempt unlock requiring copying or owner permission, explicit image/PDF rectangular redaction, metadata removal. Image redaction and metadata removal keep the original format and extension. Redaction replaces pixels before fresh encoding. Metadata cleanup removes standard EXIF/GPS/XMP/text metadata, verifying exact decoded oriented pixels before publication. JPEG/PNG/WebP and supported AVIF/HEIF containers can strip metadata without recompression; other files use a verified lossless copy. Some JPEGs with nonidentity EXIF orientation, unfamiliar containers, or unsupported bit depths cannot meet the exact-pixel requirement; they fail without output rather than silently changing format or pixels. Native AVIF/HEIF orientation properties may be exposed as synthetic orientation-only EXIF by a decoder, even when the physical EXIF item was removed. This is not a guarantee of color-managed appearance, arbitrary hidden data or steganography. PDF redaction and cleaning create a new raster-only document, not an overlay on the original. Searchable text, forms, links, annotations, attachments and original metadata are not copied. Visible content outside the redaction remains visible and may be recognized by OCR. Verify every page and the saved output; the original remains sensitive. Animated/multi-frame input is rejected for all six edit/redaction/metadata-clean operations. Opaque JPEG/BMP rotations use white padding; GIF has binary alpha and uses a binary mask. Unsupported transparency is rejected instead of flattened.
- File information: details, metadata and TXT/PDF reports, plus **Read text from files** (image or PDF). Apple Vision recognition accepts in-memory PNG data from the worker, not a URL. No external OCR service or downloads are implemented. OCR recognizes every page. The Convert PDF card no longer exposes a PDF-to-text operation. Output is TXT, not searchable PDF. Native Vision recognition passed the Mac test after passing an explicit NSDictionary to the request handler; manual offline OCR behavior and language accuracy remain to be verified; no Linux OCR substitute is provided.

A presentation-only guard checks Qt visibility, minimization and cursor geometry, then asks AppKit which window would receive a mouse-down at its native cursor point. It suppresses only on a positive workspace-window ID match. Missing/unknown/mismatched native results and exceptions allow the wheel. Every evaluated guard logs `WORKSPACE_GUARD cursor=... visible=... minimized=... topmost=... result=allow|suppress reason=...`. This does not change event detection. The AppKit API is a mouse hit-test, excluding transparent/ignoring-mouse windows. If a wheel was already presented outside the workspace before a drag moves toward it, the guard does not retrospectively cancel it; native drag interaction with the workspace needs manual verification. Workspace drag handlers log `WORKSPACE_DROP event=dragEnter|dragMove|dragLeave|drop urls=... file_urls=... result=... reason=... items=...`. Local copyable file URLs are accepted at the protocol level; remote/malformed URL payloads are rejected. `WORKSPACE_QUEUE file=... result=accepted|rejected reason=...` records the subsequent queue decision, including unsupported types, duplicate files and single-PDF limits. A successful queue entry is still pending worker validation. `dragLeave` acknowledges the event but adds no files. The persistent log is `~/Library/Logs/LocalShift/localshift.log` (filenames may appear; review before sharing). Workspace previews and jobs are serialized within their own pool; concurrent PDF processing with the independent radial pool has not been stress-tested. Do not assume full Mac UI verification from the Linux tests.

### Codec dependency resolution

The observed Mac environment installed pillow-heif 1.9.0, which required Pillow >=13.0.0, while LocalShift's existing tested runtime constrains Pillow >=11.3,<13. Installing dev requirements subsequently downgraded Pillow to 12.3.0, leaving pip check broken. `requirements-codecs.txt` now includes `-r requirements.txt` so the resolver sees the runtime constraint in the same transaction, and limits pillow-heif to >=0.18,<1.9. This preserves the original Pillow range and lets pip select a mutually compatible older codec. Python 3.14.2/arm64 with Pillow 12.3.0 and pillow-heif 1.8.1 passed pip check on the user’s Mac. Optional AVIF plugin remains unchanged. `requirements-macos.txt` and py2app module collection now include Vision. Packaging has not been run.

## Offline scope and packaging

Production source has no network-client imports; `tests/test_offline_imports.py` checks `socket`, `urllib`, `requests`, and `http.client`, including literal dynamic imports. Stage 2 tests also block Python sockets during selected conversions. This is not an OS network sandbox or proof about every transitive native dependency. Use genuinely local files; the current implementation cannot guarantee detection of cloud-backed files, network mounts, or all alias/symlink ancestors, and system services may fetch them independently. Network entitlements/sandboxing of the packaged app are not implemented or verified.

`setup.py`, `launcher.py`, and `build.sh` prepare py2app packaging with `LSUIElement=True`, a separate bundle identifier, and Python-only output directories (`localshift_py/build`, `localshift_py/dist`). Packaging has not been executed; framework/plugin bundling, codesigning, distribution, and native notifications require macOS validation. If you later choose to package, install the optional packaging requirements and run `localshift_py/build.sh`. It does not launch the app. Windows remains an unimplemented adapter stub.

## Test evidence

See `STAGE45_TEST_RESULTS.txt` for the actual Linux results and blockers. Stage 3 Qt widget tests and Stage 4 Qt mocked-controller tests were skipped at collection because PySide6 could not be installed. HEIC/HEIF conversions were skipped because pillow-heif could not be installed. The user later verified the earlier radial build on macOS. The packaging build remains unverified. The original Swift archive and the five original radial core source files are unchanged. `STAGE3_README.md`, `STAGE3_TEST_RESULTS.txt`, and `TEST_RESULTS.txt` retain earlier stage records.

Latest integrated Linux results: see `STAGE789_TEST_RESULTS.txt` and `STAGE789_NOTES.md`.

Camera JPEGs (including MPO, JPE and uppercase extensions) are recognized by actual decoded content. MPO uses only the primary image; output in the JPEG family contains one JPEG image with the source extension for same-format operations. Genuine mismatches identify both formats.

Workspace tool pages use a compact file queue (name, size, type; Clear only), operation selector, independently scrollable options, and fixed save-location/status/action bar. The default window is 1040×720, minimum 900×640. UI rendering and mounted-volume behavior require native verification.

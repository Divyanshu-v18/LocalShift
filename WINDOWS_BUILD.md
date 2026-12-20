# Windows build and release preparation

## GitHub Actions manual portable build

The **Build LocalShift Windows x64** workflow (`.github/workflows/build-windows.yml`) runs only through **Actions → Build LocalShift Windows x64 → Run workflow**. It uses GitHub-hosted Windows Server 2022 x64 and Python 3.12 x64. It calls the existing `packaging/windows/preflight.py` and `packaging/windows/build.py`; the build uses `LocalShift.spec` and produces the existing one-folder application and complete portable ZIP. It does not build an installer.

The workflow prepares OCR resources in the **same run**. Before staging, a native diagnostic checks Windows system DLLs and fabricated negative controls. It downloads the pinned Tesseract installer and official English model, checks SHA-256 **before extracting the installer**, extracts with the runner's 7-Zip, stages the EXE and its adjacent DLLs, checks their x64 PE headers and direct/delayed import closure, and generates `manifest.json`. DLL classification uses the native system directory, x64 PE validation, the Windows loader's KnownDLLs list, Windows Resource Protection, and Microsoft signature verification; missing redistributable DLLs still fail. The log records why each unbundled dependency was accepted or rejected. Native preflight rechecks every staged digest and performs real offline English recognition. The workflow uploads `LocalShift-reviewed-ocr-staging-windows-x64` for audit, then builds and uploads the portable ZIP. No previous run ID or repository variable is required. Missing resources or failed hashes abort the run.

Pinned inputs:

| Input | Pin | SHA-256 |
| --- | --- | --- |
| Tesseract x64 installer from `tesseract-ocr/tesseract` release 5.5.3 | `tesseract-ocr-w64-setup-5.5.3.20260724.exe` | `bee9e3434bd94fd65387d9be28cd467a41f61b1275383b55b0f59a1331270ae4` |
| English model from `tesseract-ocr/tessdata` | commit `ced78752cc61322fb554c280d13360b35b8684e4` | `daa0c97d651c19fba3b25e81317cd697e9908c8208090c94c3905381c23fc047` |
| Tesseract and tessdata Apache-2.0 licence texts | release 5.5.3 and same model commit | `cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30` |
| Leptonica BSD-style licence text | release 1.87.0 | `87829abb5bbb00b55a107365da89e9a33f86c4250169e5a1e5588505be7d5806` |

The installer URL and digest match [Microsoft's winget manifest](https://github.com/microsoft/winget-pkgs/blob/master/manifests/t/tesseract-ocr/tesseract/5.5.3/tesseract-ocr.tesseract.installer.yaml). The English model and licence hashes were independently computed from the pinned official sources. Updating Tesseract or the model requires changing the URL, revision and expected hash together, then repeating the DLL, licence and clean-Windows review. Do not replace a failed download with a mirror or remove the hash check.

To run it, commit and push the workflow to the intended branch, open the repository's **Actions** tab, select **Build LocalShift Windows x64**, choose `windows-development`, and select **Run workflow**. Monitor each job step and download the **LocalShift-Windows-x64** artifact from the completed run. Extract the uploaded ZIP fully, keeping the `LocalShift` directory and its `_internal` and `ocr` subdirectories together, then launch `LocalShift.exe` on Windows. Do not run the EXE from inside the ZIP.

The workflow runs Windows-compatible automated tests, native packaging preflight, the existing PyInstaller build, bundle and ZIP checks for the EXE, icon, Qt plugins, image/PDF libraries and OCR resources, plus a packaged startup smoke test when the runner exposes an interactive desktop. It prints a skip message otherwise. A GitHub-hosted runner cannot replace clean Windows 10/11 acceptance with a physical tray, Explorer, or display workflow. The staged notices inventory all adjacent DLLs, but the exact third-party licence obligations of each DLL and Windows runtime wheel still require human redistribution review before distributing the ZIP. The workflow does not publish a release or establish redistribution clearance.

Build LocalShift on an x64 Windows 10 (1809 or later) or Windows 11 machine using x64 CPython 3.12. The build produces a console-free PyInstaller one-folder application, a portable ZIP, and optionally a per-user Inno Setup installer. Native builds and clean Windows validation are pending. [PyInstaller build and platform requirements](https://pyinstaller.org/en/stable/usage.html)

## Prerequisites

- Use a checkout named `localshift_py` under a short local path. Run the commands below from its parent folder.
- Install CPython 3.12 x64 and create a fresh build environment. The Windows requirements reuse the application requirements and add PyInstaller. The shared requirement markers keep PyObjC on macOS and limit Qt to the Windows 10-compatible range used by this project. [Qt for Windows](https://doc.qt.io/qt-6.12/windows.html)
- For the installer, install Inno Setup 6.3 or later. Use its `ISCC.exe` from PATH or supply its full path. Setup installs under `%LOCALAPPDATA%\Programs\LocalShift`, creates a Start Menu shortcut, offers an optional desktop shortcut, and registers an uninstaller. It runs per user without elevation. [Inno Setup privileges](https://jrsoftware.org/inno-setup/documentation/topic_setup_privilegesrequired.htm) · [Architecture identifiers](https://jrsoftware.org/inno-setup/documentation/topic_archidentifiers.htm)
- Provision the reviewed OCR binaries, model, and notices below. Confirm the Microsoft Visual C++ runtime needed by the selected wheels and OCR distribution on a clean target. Use Microsoft-approved redistributable files or an officially supported offline prerequisite where needed. Setup does not fetch or install prerequisites. [Microsoft DLL redistribution guidance](https://learn.microsoft.com/en-us/cpp/windows/determining-which-dlls-to-redistribute)

```powershell
py -3.12 -m venv .venv-localshift-win
$python = '.\.venv-localshift-win\Scripts\python.exe'
& $python -m pip install --only-binary=:all: -r .\localshift_py\packaging\windows\requirements.txt
```

## Stage reviewed offline OCR resources and notices

Create `localshift_py\packaging\windows\staging\` locally. Git ignores this directory. Populate the following layout with the actual licensed release inputs.

```text
staging/
  manifest.json
  WINDOWS_THIRD_PARTY_NOTICES.md
  ocr/
    tesseract.exe
    <required adjacent x64 DLLs>
    tessdata/
      eng.traineddata
  licenses/
    ocr/
      <engine, model, and OCR dependency copyright and licence texts>
    runtime/
      <Python, Qt, Shiboken, imaging/PDF and other bundled runtime notices>
```

Select a trusted x64 Tesseract distribution identified by the [upstream installation guide](https://tesseract-ocr.github.io/tessdoc/Installation.html) or use a reviewed build from upstream source. Record the exact version, publisher/source, binary verification evidence, and chosen English model release and checksum in the Windows notice or its referenced release records. Obtain `eng.traineddata` from a pinned official model release compatible with the engine. Use the same distribution's DLLs, including Leptonica and the transitive non-system DLLs it requires. Review executable and DLL imports with a tool such as `dumpbin /IMPORTS`, including delay-loaded dependencies, and verify the entire set on a clean system. The manifest cannot discover dynamic loads or tell whether an installed system DLL hid an incomplete staging set. [Microsoft DUMPBIN documentation](https://learn.microsoft.com/en-us/cpp/build/reference/imports-dumpbin) · [Tesseract model documentation](https://tesseract-ocr.github.io/tessdoc/Data-Files.html)

Include the actual copyright and licence texts for the selected Tesseract build and English model, Leptonica, and its bundled DLLs. The upstream engine and standard model repository use Apache-2.0. Review notices for the precise runtime wheel contents, including the DLLs shipped by image codecs and MuPDF, and complete source/redistribution and Qt LGPL replacement obligations before release. The repository's existing third-party notice describes a macOS environment. Use a Windows-specific inventory for the produced bundle and include any required PyInstaller notices and bootloader exception information. Packaging preflight checks the presence and hashes of the reviewed inputs. Redistribution clearance remains a release responsibility. [Tesseract licence](https://github.com/tesseract-ocr/tesseract/blob/main/LICENSE) · [English model repository licence](https://github.com/tesseract-ocr/tessdata/blob/main/LICENSE) · [Qt licensing](https://doc.qt.io/qt-6/licensing.html) · [PyInstaller licence](https://pyinstaller.org/en/stable/license.html)

Set `manifest.json` to a JSON object mapping each staged file's slash-separated relative path to its verified SHA-256 digest. Include the Windows notice, all licence files, the executable, model, and every runtime DLL. Leave the manifest itself out of this mapping. For example, list the engine under the key `ocr/tesseract.exe`. Preserve verified upstream digests when available and record the trust source separately from the local hashes. Update the manifest only after reviewing changed inputs. The build aborts for absent, unlisted, incompatible, empty or changed inputs.

The release keeps the OCR executable and its DLLs beside one another in `LocalShift\ocr`. The frozen application discovers them relative to `LocalShift.exe`. An explicit absolute `LOCALSHIFT_TESSERACT_EXE` remains the first choice. `LOCALSHIFT_TESSDATA_DIR` overrides the model directory. A source checkout can use Program Files or an absolute PATH entry. Recognition is local and uses the staged English model without downloads. Verify custom engine overrides in the frozen build as PyInstaller's Windows DLL search path is inherited by child processes. [PyInstaller subprocess guidance](https://pyinstaller.org/en/stable/common-issues-and-pitfalls.html)

## Validate and build

```powershell
# Run preflight by itself
& $python .\localshift_py\packaging\windows\preflight.py

# Build one folder and a portable ZIP
& $python .\localshift_py\packaging\windows\build.py

# Build one folder, portable ZIP, and per-user installer in a fresh output location
& $python .\localshift_py\packaging\windows\build.py --installer --output .\installer-build --iscc 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe'
```

Without `--output`, look under `localshift_py\dist\windows\LocalShift-0.5.0-windows-x64\`. That directory contains `LocalShift\LocalShift.exe`, the complete companion folder, `LocalShift-0.5.0-windows-x64-portable.zip`, and `build-requirements-lock.txt`. Installer builds add `LocalShift-0.5.0-windows-x64-setup.exe`. PyInstaller warnings and analysis files go under `localshift_py\build\windows\`. Extract the entire portable ZIP before running the EXE. Settings and logs use the user's LocalAppData in both distributions.

The preflight checks native Python, the icon and licence inputs, Qt's Windows platform plugin, image/PDF codec round trips, staged architecture and hashes, and real English recognition using the staged engine. The output check looks for compiled runtime components and checks the copied release files against the staging manifest. The macOS build uses its existing entry points.

## Reproduce a validated build

Record the source revision and clean-tree state, Windows build, CPython patch version, exact Inno Setup version, toolchain, source and wheel hashes, staged manifest, and release artefact hashes. Retain the reviewed wheelhouse for the native tuple. Reuse `build-requirements-lock.txt` as a constraints file with the original requirements, using `--no-index --find-links <wheelhouse>` for an offline rebuild. Use the same reviewed OCR and licence inputs and a fresh output directory. Record a new artefact digest for each build. The current configuration does not establish byte-for-byte reproducibility, signing, or SmartScreen reputation.

## Clean Windows acceptance

- Run both the extracted ZIP and the installed application as a standard user on clean Windows 10 and 11 x64, with networking disabled. Check runtime prerequisites, the EXE and taskbar icon, shortcuts, uninstall, and settings/log paths.
- Verify startup with a working tray and with the tray unavailable, plus Workspace focus, close versus Quit, and completion/error states. Confirm all six tool cards, the picker, and multi-file Explorer drops inside Workspace.
- Process real local images and PDFs, including HEIC/HEIF and AVIF, and exercise compression, PDF organization, protection, and information reports. Test collisions, interrupted writes and sharing errors on supported volumes.
- Use the bundled OCR engine with no external Tesseract installation to read English images and scanned PDF pages. Check Unicode and spaced install paths, an explicit custom engine/data path, and clear errors for missing model or DLL resources.
- Confirm the Windows licence inventory matches the files in the ZIP and installed folder. Review collected Qt plugins and redistributable components against the verified Windows build inputs.

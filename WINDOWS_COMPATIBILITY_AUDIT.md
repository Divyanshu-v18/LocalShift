# LocalShift Windows compatibility audit

**18 December 2026 · Repository revision `01e2f84` · Static analysis**

## Executive summary

LocalShift cannot start on Windows 10 or 11 through its production entry point. The launcher rejects every non-Darwin host, and bypassing that check would still leave a mandatory tray initialization that the Windows adapter explicitly fails. PySide6/Qt Widgets and the local image/PDF engine are suitable foundations for a shared codebase. The Windows desktop integration, filesystem validation and executable distribution need work.

This checkout is an offline image and PDF utility. It has no peer discovery, sender, receiver, or wire protocol. The existing macOS-to-Windows, Windows-to-macOS, and Windows-to-Windows transfer capabilities are all absent. Adding transfers would change the documented offline product behavior and require a separate scope decision.

| Critical | High | Medium | Low | Total |
|---:|---:|---:|---:|---:|
| 2 | 7 | 10 | 3 | 22 |

Severity reflects the affected feature. Confidence applies to the specific behavior observed or inferred. Confirmed includes code-provable gaps and documented semantics, including defects affecting a future Windows launch once the initial guard is removed. Likely describes a plausible failure with a known trigger. Needs Windows Testing identifies platform-dependent behavior whose result requires a native test. The transfer scope gap is counted once, under WIN-021.

## Architecture and operating-system dependencies

| Layer | Implementation and OS boundary |
|---|---|
| Startup | [launcher.py](launcher.py#L1) imports the packaged entry point. The source entry is `python -m localshift_py.main` from the checkout's parent. [main.py](main.py#L38) parses diagnostics, configures logging, loads Qt and the macOS adapter, then runs a persistent Qt event loop. [ui/demo.py](ui/demo.py) is a separate wheel harness. |
| GUI and work scheduling | [application.py](application.py#L27) injects a native adapter into a Qt controller. The radial overlay and Workspace are Qt Widgets. Qt thread pools run local conversions, Workspace jobs and previews. `drag_session.py`, `wheel_trigger.py`, `file_selection.py`, `positioning.py` and `presentation.py` handle shared state, triggers, format choices, geometry and completion. |
| Native desktop | [platform/base.py](platform/base.py#L23) is the existing boundary. [platform/macos.py](platform/macos.py#L36) uses AppKit, Quartz, Foundation, PyObjC, UserNotifications and Vision for status menu, permissions, external drag observation, appearance, notifications, Finder, path checks and OCR. [platform/windows.py](platform/windows.py#L5) is a stub. |
| Processing | The `core/` package implements local conversion, PDF manipulation, protection, compression, edits, metadata, previews and OCR preparation with pathlib, Pillow and PyMuPDF. OCR injects the engine. [core/workspace_jobs.py](core/workspace_jobs.py#L52) dispatches operations and accumulates per-file outcomes. |
| Persistence and build | [preferences.py](preferences.py#L13) stores JSON, [ui/workspace/window.py](ui/workspace/window.py#L19) stores geometry in an INI, and [main.py](main.py#L10) configures plaintext logging. [setup.py](setup.py#L8) and [build.sh](build.sh#L7) build an arm64 macOS app via py2app. |

Qt 6.8 documents Windows 10 x64 from 1809 and Windows 11 x64. That is a Qt support floor, distinct from the eventual LocalShift support floor. The open-ended Qt 6 range needs a tested bound. Qt's current Windows documentation identifies 6.12 as its last Windows 10 line. Start validation with Windows 10 22H2 x64 and a supported Windows 11 x64 release. The Windows 10 general servicing end and ESU/LTSC distinctions affect release messaging. [Qt 6.8 platforms](https://doc.qt.io/qt-6.8/supported-platforms.html) · [Qt for Windows](https://doc.qt.io/qt-6/windows.html) · [Microsoft Windows 10 release information](https://learn.microsoft.com/en-us/windows/release-health/release-information)

## Detailed findings

Paths are relative to the repository root. Line references apply to the audited revision.

### WIN-001 · Critical · Confirmed — Production entry point rejects Windows

- **Evidence and behavior.** [main.py:38–69](main.py#L38), `main()`, returns 2 on any non-Darwin host before logging or importing Qt. The remaining branch imports and instantiates `MacPlatform`, and the adapter itself checks Darwin at [platform/macos.py:7–9](platform/macos.py#L7). [launcher.py:1–5](launcher.py#L1) delegates to this entry.
- **Windows effect.** Windows exits before creating `QApplication`. Removing the guard alone would move the failure to the macOS adapter import.
- **macOS impact.** The Darwin path currently controls native imports, activation and diagnostics. Preserve that initialization order.
- **Correction and ownership.** Shared bootstrap selects the native adapter lazily per supported OS, with platform-aware startup diagnostics and explicit unsupported-host handling. Native implementations stay in their adapters.
- **Verification.** Start from the documented package context on both Windows versions with PyObjC absent. Exercise invalid flags, unsupported hosts, and macOS launch with and without `--diagnose`.

### WIN-002 · Critical · Confirmed — Mandatory tray initialization fails

- **Evidence and behavior.** [application.py:58–89](application.py#L58), `Application.start()` and `_refresh_tray()`, re-raise tray failures. [main.py:55–69](main.py#L55) starts without opening Workspace and keeps the event loop alive after the last window closes. [platform/windows.py:15–16](platform/windows.py#L15) raises from `add_tray()`. [platform/macos.py:290–306](platform/macos.py#L290) builds the AppKit status item/menu. [presentation.py:8–14](presentation.py#L8) defines the shared actions.
- **Windows effect.** Selecting the Windows stub still aborts launch. A successful launch without a visible Workspace or working tray would leave users without an entry point.
- **macOS impact.** Preserve the native menu-bar entry and background lifecycle.
- **Correction and ownership.** Use a Windows adapter backed by `QSystemTrayIcon` and `QMenu`, retaining icon, menu and action lifetimes. Add a shared, platform-gated visible Workspace and accessible Quit route when a tray is unavailable. [Qt system tray integration](https://doc.qt.io/qt-6.8/qsystemtrayicon.html)
- **Verification.** Launch, route every action, change checked state repeatedly, hide/show Workspace, restart Explorer, and exercise unavailable/hidden tray behavior as a standard user.

### WIN-003 · High · Confirmed — External drag-wheel trigger has no Windows backend

- **Evidence and behavior.** [platform/macos.py:80–205](platform/macos.py#L80), `_paths()`, `start_drag_watcher()`, `_event()`, `_tick()`, and [platform/macos.py:462–471](platform/macos.py#L462) use drag pasteboard, mouse observation and modifiers. [platform/windows.py:5–14](platform/windows.py#L5) raises for the watcher and blur. [application.py:66–75](application.py#L66) catches watcher errors. The production wheel requires a candidate and [ui/radial_menu.py:277–306](ui/radial_menu.py#L277) checks it against Qt's delivered payload.
- **Windows effect.** Explorer drags cannot summon the contextual wheel through the stub. Windows OLE delivers the drag data object to a registered target when the drag enters it. A mouse monitor alone would supply no authoritative file payload. [Microsoft Shell data transfer scenarios](https://learn.microsoft.com/en-us/windows/win32/shell/datascenarios)
- **macOS impact.** Preserve native candidate/release timing, modifier behavior, actual Qt drop validation and the workspace guard.
- **Correction and ownership.** Make unsupported triggers capability-gated in shared UI and use the real Workspace drop target and picker for initial Windows support. Prototype a Windows drag design only if contextual wheel parity is required. Evaluate supported Shell/Qt drop-target flows, with explicit sign-off if the interaction differs.
- **Verification.** Exercise single/multi-file Explorer copy drops, reject virtual or unsupported items, confirm originals remain unchanged, and verify macOS wheel triggers, release grace and suppression. For any Windows wheel, additionally exercise modifier changes, canceled drags, payload identity, focus and occlusion.

### WIN-004 · High · Confirmed — Settings toggles and Quit call an undeclared method

- **Evidence and behavior.** [application.py:278–298](application.py#L278), `_save()`, commits preferences before calling `stop_watcher()`. [application.py:511–530](application.py#L511), `quit()` and `shutdown()`, stop watcher/resources, wait for radial jobs and shut down Workspace. `stop_watcher()` exists at [platform/macos.py:125–130](platform/macos.py#L125). [platform/base.py:23–64](platform/base.py#L23) and [platform/windows.py:5–20](platform/windows.py#L5) omit it. The Windows `stop()` is empty.
- **Windows effect.** With a tray-only implementation the Quit callback raises before requesting exit, and a watcher-setting toggle can save successfully before failing in the UI.
- **macOS impact.** Keep its stop/restart behavior and existing policy of finishing work before quitting.
- **Correction and ownership.** Declare the lifecycle contract in shared code. Make Windows cleanup idempotent for a disabled watcher and for any resources subsequently implemented. Keep Workspace close distinct from actual exit. Verify OS-driven session end separately from normal Quit.
- **Verification.** Quit idle and while each pool is busy, toggle settings repeatedly, close/reopen Workspace, check logoff behavior and verify one cleanup of timers, tray and adapter resources.

### WIN-005 · High · Confirmed — Windows lacks offline OCR

- **Evidence and behavior.** [core/workspace_jobs.py:32–49](core/workspace_jobs.py#L32) unconditionally advertises OCR. [ui/workspace/tool_page.py:266–275](ui/workspace/tool_page.py#L266) passes the adapter recognizer. [core/ocr.py:13–40](core/ocr.py#L13) handles image/PDF preparation and text export. [platform/base.py:46–48](platform/base.py#L46) raises for OCR and [platform/macos.py:385–405](platform/macos.py#L385) uses Apple Vision.
- **Windows effect.** The action would be offered and fail using the inherited recognizer. Windows.Media.Ocr requires desktop package identity under Microsoft's documented support conditions, so a plain PyInstaller executable cannot be assumed to support it. [Microsoft Windows.Media.Ocr](https://learn.microsoft.com/en-us/uwp/api/windows.media.ocr)
- **macOS impact.** Existing Apple Vision extraction and output remain part of the macOS product.
- **Correction and ownership.** Gate the shared operation by a backend capability. For parity, select a Windows offline engine and ship or provision its language assets under a verified deployment and licence model. Keep the common OCR pipeline.
- **Verification.** Check action availability plus image/scanned-PDF text export, errors, language setup and operation with networking disabled. Repeat Vision fixtures on macOS.

### WIN-006 · Medium · Confirmed — Explorer/open-file integration is missing

- **Evidence and behavior.** [application.py:359–375](application.py#L359), [application.py:395–415](application.py#L395) and [application.py:505–509](application.py#L505) use `adapter.open_file()` for folder and log actions. [presentation.py:17–34](presentation.py#L17) and [ui/workspace/tool_page.py:293–302](ui/workspace/tool_page.py#L293) call `reveal_in_finder()` for outputs. [platform/macos.py:346–353](platform/macos.py#L346) implements these with NSWorkspace. The Windows adapter has a throwing reveal method and no open-file method. The controller prepares a log callback, while the current shared tray menu does not place it.
- **Windows effect.** Folder buttons and optional output reveal fail; a future Open Log action would also fail. Conversion results remain on disk.
- **macOS impact.** Keep Finder selection semantics and the stored `reveal_in_finder` preference.
- **Correction and ownership.** Declare shared open/reveal operations with platform-appropriate labels. Use a Windows Shell open/reveal implementation for files and folders, preserving the preference key or explicitly migrating it.
- **Verification.** Test existing/missing paths, Unicode and spaces, grouped outputs, default file handling and macOS multi-output Finder selection.

### WIN-007 · Medium · Confirmed — Windows completion notifications are missing

- **Evidence and behavior.** [platform/windows.py:17–18](platform/windows.py#L17) raises from `notify()`. [platform/macos.py:308–344](platform/macos.py#L308) uses bundled UserNotifications with a legacy fallback. Callers catch failures and show local status in [application.py:91–97](application.py#L91), [presentation.py:17–34](presentation.py#L17) and [ui/workspace/tool_page.py:282–297](ui/workspace/tool_page.py#L282).
- **Windows effect.** Default-enabled completion notifications are unavailable. Qt tray messages are an option whose visibility depends on system configuration. [Qt tray messages](https://doc.qt.io/qt-6.8/qsystemtrayicon.html#showMessage)
- **macOS impact.** Preserve the existing notification request and fallback behavior.
- **Correction and ownership.** Implement Windows tray messages or a justified native integration. Keep shared status visible when notifications are suppressed and honor the saved toggle.
- **Verification.** Exercise success, error/status fallback, notifications disabled, Do Not Disturb, hidden tray and packaged vs source behavior.

### WIN-008 · Low · Confirmed — macOS UI text and implicit Quit binding

- **Evidence and behavior.** [application.py:317–422](application.py#L317), `edit_settings()`, uses Finder, Option and “Follow macOS” text. [ui/workspace/tool_page.py:35–44](ui/workspace/tool_page.py#L35) says “your Mac.” [ui/workspace/window.py:44](ui/workspace/window.py#L44) uses `StandardKey.Quit`. Qt documents an empty default Windows binding for Quit. [Qt shortcut bindings](https://doc.qt.io/qt-6.8/qkeysequence.html#standard-shortcuts)
- **Windows effect.** UI names the wrong shell and modifier, and the Workspace keyboard shortcut may be absent with the chosen Qt platform theme. Standard window close and explicit application Quit are different operations.
- **macOS impact.** Keep macOS wording where appropriate, the Command-based default, and existing saved modifier values.
- **Correction and ownership.** Use shared or adapter-provided labels and an explicit Windows Quit action/binding if needed. Present trigger and appearance options according to supported capabilities.
- **Verification.** Inspect visible and accessible labels, exercise explicit Quit and normal close, and confirm macOS keyboard behavior.

### WIN-009 · Medium · Confirmed — Settings and geometry use macOS locations and permission conventions

- **Evidence and behavior.** [preferences.py:13–14](preferences.py#L13) and [preferences.py:94–123](preferences.py#L94) use `~/Library/Application Support/LocalShift/settings.json`, default on unreadable/malformed JSON, and flush and replace a same-directory closed temporary file. [ui/workspace/window.py:19–28](ui/workspace/window.py#L19) and [ui/workspace/window.py:65–78](ui/workspace/window.py#L65) use explicit INI format, POSIX chmod and sync without checking QSettings status. Directory creation can raise during window construction.
- **Windows effect.** Unchanged paths create a Mac-style tree under the profile outside AppData. POSIX chmod values do not establish Windows ACLs. Failure to create the geometry directory can block Workspace opening, and sharing restrictions can interfere with writes or replacement. [Windows known folders](https://learn.microsoft.com/en-us/windows/win32/shell/knownfolderid) · [Python chmod semantics](https://docs.python.org/3.12/library/os.html#os.chmod)
- **macOS impact.** Preserve the existing JSON and INI paths/formats and permission behavior so upgrades retain settings and geometry.
- **Correction and ownership.** Resolve per-user paths centrally. Use `%LOCALAPPDATA%\LocalShift` for machine-local settings/geometry because path preferences are machine-specific. Inherit suitable per-user ACLs and surface write failures without blocking the Workspace. Retain the shared JSON replace flow and verify locking behavior.
- **Verification.** Run under a standard account, restart with preferences and geometry, test malformed JSON, missing and denied folders, locked settings, failed geometry sync and settings preservation on macOS upgrade.

### WIN-010 · Medium · Likely — Logging can become unavailable or invisible

- **Evidence and behavior.** [main.py:10–32](main.py#L10), `log_path()` and `configure_logging()`, use `~/Library/Logs/LocalShift/localshift.log`, a stderr stream and UTF-8 file handler. Startup moves an over-2,000,000-byte file to `.log.1` before opening the current log. File handling and rotation share one exception block; size is checked only at startup.
- **Windows effect.** Wrong per-user path. Another process or an open reader can interfere with rename depending on share modes. A failed rotation skips the file handler entirely. A windowed frozen launch has no standard streams, leaving the advertised terminal fallback unusable. [PyInstaller windowed mode](https://pyinstaller.org/en/stable/common-issues-and-pitfalls.html#sys-stdin-sys-stdout-and-sys-stderr-in-noconsole-windowed-applications-windows-only)
- **macOS impact.** Preserve the existing path and source-run console diagnostics. Changes to rotation or handler lifecycle can affect both hosts.
- **Correction and ownership.** Resolve Windows logs under LocalAppData. Attempt appending if rotation fails, handle missing stderr, make repeated logging setup safe, and define multi-instance log ownership. Keep available startup evidence accessible from the GUI.
- **Verification.** Seed an over-limit log and backup. Relaunch with held handles, multiple processes and denied directories, including source and windowed packaged runs. Confirm UTF-8, retention behavior and actionable diagnostics.

### WIN-011 · High · Likely — Reparse points, cloud placeholders and mounted paths need a Windows policy

- **Evidence and behavior.** [core/converter.py:33–80](core/converter.py#L33) checks symlinks, regular files and macOS `SF_DATALESS`, with POSIX ancestor exceptions. [platform/base.py:42–56](platform/base.py#L42) defaults to a no-op validation hook, inherited by Windows. Workspace jobs and previews invoke the mounted-path hook at [ui/workspace/tool_page.py:266–273](ui/workspace/tool_page.py#L266) and [ui/workspace/preview.py:13–21](ui/workspace/preview.py#L13), [ui/workspace/preview.py:40–43](ui/workspace/preview.py#L40). macOS mounted checks are at [platform/macos.py:433–460](platform/macos.py#L433). Workspace `DropArea._inspect_drop()` rejects non-localhost file URL hosts at [ui/workspace/tool_page.py:45–54](ui/workspace/tool_page.py#L45), while the picker queues returned paths and the radial URL check lacks that host filter.
- **Windows effect.** A junction is distinct from a symlink, and a regular-looking cloud placeholder can trigger provider hydration when read. An SMB share can be exposed by both UNC and a mapped drive. Picker, drop, preview, direct conversion and folder validation can therefore apply different policies. [Python pathlib junctions](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path.is_junction) · [Windows file attributes](https://learn.microsoft.com/en-us/windows/win32/fileio/file-attribute-constants)
- **macOS impact.** Preserve deliberately selected mounted real files, current link/data-less handling and no explicit cloud downloads.
- **Correction and ownership.** Define supported local, removable, mounted and cloud paths. Use Windows reparse/attribute checks at appropriate shared path boundaries and the native hook, and align eligibility across input, preview, and output routes. Reject or clearly explain unsupported cases. Keep trusted Windows volume roots functional.
- **Verification.** Compare NTFS symlinks, junctions, hydrated/dataless OneDrive files, explicit UNC/mapped pick and drop, disconnected shares and removable targets. Verify no unintended hydration and preserve the macOS mounted-path behavior.

### WIN-012 · Medium · Likely — Generated output filenames have no Windows-aware length or name policy

- **Evidence and behavior.** [core/converter.py:175–222](core/converter.py#L175), `_publish()`, builds from the input stem, app-added suffix, collision counter and extension. [core/converter.py:346–352](core/converter.py#L346) appends page suffixes. [core/ocr.py:39–40](core/ocr.py#L39) appends an OCR suffix.
- **Windows effect.** Deep destinations and near-limit components can become invalid after suffixes. Imported/mounted names can present reserved characters, trailing spaces/dots or device names such as `CON`, `NUL` and `COM1` even with an extension. Ordinary Windows filenames selected from local NTFS already obey most of these rules. Long-path operation also depends on OS settings, application manifest and the libraries used. [Windows filename rules](https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-file) · [Windows long paths](https://learn.microsoft.com/en-us/windows/win32/fileio/maximum-file-path-limitation)
- **macOS impact.** Preserve existing output names and suffix order for supported inputs, including names permitted only on macOS.
- **Correction and ownership.** Apply Windows target-component validation and an explicit length policy at shared publication, with platform-specific rules. Keep extension and collision numbering meaningful and fail clearly when the full path is unsupported.
- **Verification.** Exercise long Unicode paths, multi-page suffixes, collisions, policy-enabled/disabled long paths and reserved-name fixtures through supported input routes. Verify no overwrites.

### WIN-013 · Medium · Confirmed — Case-folded path equality can collapse distinct files

- **Evidence and behavior.** [ui/workspace/tool_page.py:218–234](ui/workspace/tool_page.py#L218), `add_files()`, tests `p in self.paths`. [core/workspace_jobs.py:52–56](core/workspace_jobs.py#L52) deduplicates using Path dictionary keys, and [core/workspace_jobs.py:100–119](core/workspace_jobs.py#L100) uses Path sets. Windows Path equality folds case, including for names on case-sensitive directories. [Python pathlib equality](https://docs.python.org/3.12/library/pathlib.html#general-properties) · [Windows case sensitivity](https://learn.microsoft.com/en-us/windows/wsl/case-sensitivity)
- **Windows effect.** Distinct files differing only in case can be silently treated as duplicates on a case-sensitive backing store. The normal case-insensitive NTFS case benefits from deduplication, and `O_EXCL` on the target filesystem already arbitrates ordinary output collisions.
- **macOS impact.** Existing POSIX path equality is lexical and case-sensitive, even on default case-insensitive APFS. A blanket lowercase comparison would alter currently supported case-sensitive APFS behavior.
- **Correction and ownership.** Use a consistent shared file identity policy when filesystem identity is available, with explicit fallback for missing/unreadable paths and preservation of per-source result attribution.
- **Verification.** Compare case-sensitive and normal NTFS, duplicate aliases to the same file and macOS on case-sensitive and case-insensitive volumes. Check queue counts, errors, and outputs.

### WIN-014 · Medium · Needs Windows Testing — Output publication, rollback and folder probes

- **Evidence and behavior.** [core/converter.py:175–244](core/converter.py#L175), `_publish()` and `_rollback()`, encode into a same-directory temp file, close the initial temp descriptor before the writer opens it, reserve a new name via `O_EXCL`, then copy and fsync. Rollback compares descriptor-derived identity against `lstat()` and unlinks best-effort. Multi-output callers use their own recorded identities, e.g. [core/converter.py:326–357](core/converter.py#L326), [core/pdf_tools.py:110–129](core/pdf_tools.py#L110) and [core/pdf_advanced.py:97–114](core/pdf_advanced.py#L97). [preferences.py:17–36](preferences.py#L17) probes write access with a temp file, while [preferences.py:76–92](preferences.py#L76) uses `os.access()` when deciding whether to fall back beside the source.
- **Windows effect.** Open-handle sharing, ACLs, antivirus scanners and filesystem-specific file IDs can affect append/replace/delete and rollback. The final file is visible while copied. File identity equivalence between open descriptor and path must be verified on supported volumes. The existing binary `fdopen(..., "wb")` uses CPython FileIO, which sets binary mode on Windows. [CPython FileIO](https://github.com/python/cpython/blob/3.12/Modules/_io/fileio.c) · [Python filesystem APIs](https://docs.python.org/3.12/library/os.html)
- **macOS impact.** Preserve no-clobber concurrent publication, existing format checks, and identity-aware cleanup. A process crash can already leave incomplete output on either platform.
- **Correction and ownership.** Keep the shared publication flow unless native tests identify specific adjustments. Where needed, adapt identity/cleanup or access diagnostics at the filesystem boundary. Use the actual write result as authoritative, and never delete a replacement or overwrite a pre-existing path during cleanup.
- **Verification.** Test output reopen and content, exclusive collision handling, simultaneous jobs, write errors and locked files, full disk, permissions and multi-page partial failure. Confirm original bytes, refusal to delete someone else's file, and predictable fallback warnings.

### WIN-015 · Medium · Needs Windows Testing — Native window behavior and appearance

- **Evidence and behavior.** [ui/radial_menu.py:97–108](ui/radial_menu.py#L97) uses a translucent, frameless, always-on-top non-activating tool window. [application.py:99–103](application.py#L99) and [application.py:142–193](application.py#L142) apply adapter accessibility, native preparation and optional blur. `accessibility()` is absent from the base/stub and is called before the blur fallback. [platform/macos.py:209–289](platform/macos.py#L209) configures NSWindow and NSVisualEffectView, and [platform/macos.py:407–431](platform/macos.py#L407) provides native hit-testing. [application.py:491–503](application.py#L491) raises and activates Workspace. [ui/workspace/guard.py:7–46](ui/workspace/guard.py#L7) allows the wheel on indeterminate hits.
- **Windows effect.** Raw Qt flags require native validation for activation, z-order, translucency, DPI and display placement. If the wheel is enabled later, the missing accessibility method is a separate deterministic failure; prepare/blur failures have catch paths. Qt window geometry and file dialogs are available, while shell behavior still needs verification.
- **macOS impact.** Preserve native accessibility, background presentation and explicit Workspace activation.
- **Correction and ownership.** Formalize safe shared adapter defaults for optional appearance hooks and platform capability for the wheel. Start with Qt rendering. Add Windows-native appearance/hit testing only for adopted behavior that requires it.
- **Verification.** Test keyboard navigation, high contrast/reduced motion, 100–200% scaling, mixed-DPI/negative-coordinate screens, focus, restored geometry, and wheel-over-Workspace behavior if supported.

### WIN-016 · Medium · Likely — Supported Python/Qt/wheel combination is unspecified

- **Evidence and behavior.** [requirements.txt:2–10](requirements.txt#L2) pins only Pillow and pillow-heif, includes an unconditional AVIF plugin dependency, and gates PyObjC by Darwin. [core/formats.py:64–113](core/formats.py#L64) loads optional plugins conditionally and probes capabilities; [core/info.py:1–12](core/info.py#L1) imports PyMuPDF unconditionally when the Workspace job stack is loaded.
- **Windows effect.** A Python version or architecture without matching wheels can require a source build or fail installation. Missing native dependencies can disable formats or block Workspace initialization. The open Qt range offers no durable Windows 10 guarantee. There is a documented wheel candidate for the Windows x64 CPython 3.12 stack below.
- **macOS impact.** A shared global repin could change currently supported macOS Python versions, formats or behavior.
- **Correction and ownership.** Publish a tested Windows dependency set via Windows constraints/build metadata. Verify whether Windows needs the AVIF fallback with pinned Pillow before making it optional there. Keep Darwin markers and a separate macOS baseline.
- **Verification.** Resolve wheels on clean Windows hosts, test importing modules and opening Workspace, verify HEIF/AVIF and PDF capabilities and behavior when optional codecs are absent, and record Python, Qt, architecture and runtime versions.

### WIN-017 · High · Confirmed — No Windows executable build exists

- **Evidence and behavior.** [build.sh:7–24](build.sh#L7) requires Darwin and an active virtualenv. [setup.py:8–79](setup.py#L8) builds an arm64 macOS `.app` with macOS plist and bundled resources. [requirements-packaging.txt:1–3](requirements-packaging.txt#L1) only adds Darwin py2app. No Windows spec, build entry or installer is tracked.
- **Windows effect.** The repository cannot produce a Windows executable with the existing scripts. Running scripts as loose files also risks relative-import failures and shadowing the standard `platform` module with the repository's own `platform/` package. [README.md:48–65](README.md#L48) documents the intended package context.
- **macOS impact.** An additive Windows build avoids changes to py2app, the existing app bundle and DMG.
- **Correction and ownership.** Add Windows-only build configuration around the shared package launcher. Source and frozen launch should resolve `localshift_py` from its parent rather than expose the package's internal `platform/` as a top-level module. Build on Windows for the target architecture. [PyInstaller operating mode](https://pyinstaller.org/en/stable/operating-mode.html)
- **Verification.** Build from a clean checkout in a supported path, launch via Explorer and arbitrary working directory on two clean Windows machines with no Python installed, and rerun the macOS package smoke test separately.

### WIN-018 · Medium · Needs Windows Testing — Frozen dependencies, diagnostics and legal resource lookup

- **Evidence and behavior.** [setup.py:17–63](setup.py#L17) lists macOS packaging inclusions and legal resources. [core/formats.py:64–113](core/formats.py#L64) loads codecs and PyMuPDF, and [application.py:442–462](application.py#L442) reads licence files from source-relative or macOS bundle paths. [main.py:14–32](main.py#L14) assumes terminal logging is available as fallback.
- **Windows effect.** Frozen startup can fail from missing `qwindows.dll`, Qt/Python DLLs or VC++ dependencies. Codec submodules and DLLs can be missed, and licence viewers show unavailable text unless the expected bundle layout exists. Qt widgets in a no-console build also need diagnostics independent of stderr.
- **macOS impact.** Preserve existing macOS resource discovery and diagnostics.
- **Correction and ownership.** Verify PyInstaller hooks before adding targeted hidden imports and native-library collections. Preserve package-relative legal source data in the Windows spec. Close logging gaps under WIN-010.
- **Verification.** Inspect the bundle and exercise all runtime imports and codecs, licence dialogs, Qt plugins, startup diagnostics and Unicode paths with Python, Qt and development tools absent. [Qt Windows deployment](https://doc.qt.io/qt-6.8/windows-deployment.html) · [PyInstaller resource lookup](https://www.pyinstaller.org/en/latest/runtime-information.html)

### WIN-019 · High · Confirmed — Public distribution prerequisites remain open

- **Evidence and behavior.** [README.md:251–257](README.md#L251) records unverified copyright authority and references `legal/CORRESPONDING_SOURCE.md`, which is absent from the checkout. [THIRD_PARTY_NOTICES.md:1–5](THIRD_PARTY_NOTICES.md#L1) describes a Mac virtualenv inventory, and [THIRD_PARTY_NOTICES.md:35–41](THIRD_PARTY_NOTICES.md#L35) records unresolved pillow-heif wheel wording and Qt replacement requirements. [application.py:423–432](application.py#L423) shows the ownership note in Settings. No Windows release signing or installer configuration is tracked.
- **Windows effect.** A working binary would still need an exact Windows release inventory, source/notice materials, release authorization and a distribution/signing decision. SmartScreen reputation and managed execution policy can affect downloaded binaries, including signed ones. [Microsoft SmartScreen for developers](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation) · [Qt licensing](https://doc.qt.io/qt-6/licensing.html)
- **macOS impact.** The corresponding-source and licence questions also apply to macOS distribution. Existing app/DMG contents and compliance were outside this audit.
- **Correction and ownership.** Resolve ownership and dependency release questions, inventory the exact bundled Windows binaries, supply applicable notices and source/replacement information, and document per-user installation, signing/timestamping and expected execution policy. These are release and Windows packaging changes.
- **Verification.** Review the built artifact and exact sources against release requirements, verify signature and timestamp, and test the downloaded installer/artifact under Defender/SmartScreen, upgrade and uninstall.

### WIN-020 · Low · Confirmed — Windows application and tray icons are absent

- **Evidence and behavior.** [platform/macos.py:290–306](platform/macos.py#L290) creates a text status item. [main.py:55–58](main.py#L55) sets application name and lifecycle only. [setup.py:41–74](setup.py#L41) supplies no explicit app icon, and no first-party icon assets are tracked.
- **Windows effect.** There is no explicit executable, taskbar or system-tray icon to ship. A visible Windows tray affordance depends on supplying a valid icon.
- **macOS impact.** Preserve the current menu-bar presentation.
- **Correction and ownership.** Supply a multi-resolution Windows `.ico` and a suitable runtime Qt icon; configure the executable and Windows tray/window paths.
- **Verification.** Inspect Explorer, taskbar, Alt+Tab, tray overflow and installer/shortcut icons under normal/high DPI and light/dark settings.

### WIN-021 · High · Confirmed — Peer discovery and file transfer are absent product features

- **Evidence and behavior.** [README.md:5–14](README.md#L5) and [README.md:236–245](README.md#L236) describe offline local processing. [tests/test_offline_imports.py:6–31](tests/test_offline_imports.py#L6), `test_no_network_imports_in_production_package()`, guards common network-client imports. [ui/worker.py:21–42](ui/worker.py#L21) and [core/workspace_jobs.py:52–97](core/workspace_jobs.py#L52) run local conversions with local output paths. Repository-wide inspection found no discovery, transport, listener or transfer state machine.
- **Windows effect.** There are no peers, socket calls, protocol versions, wire integrity checks, byte-based progress, transfer cancellation or partial-receive recovery to port. This gap affects all requested OS pairings equally.
- **macOS impact.** Adding an active network feature changes the offline contract and can trigger firewall/privacy behavior on macOS as well.
- **Correction and ownership.** Treat transfers as a separately approved product feature. If approved, specify a shared interoperable protocol and explicit opt-in networking. Keep offline conversion independent and place OS-specific firewall/permission integration at the platform boundary.
- **Verification.** Verify existing builds continue offline. Any approved transfer feature needs real peer tests for macOS → Windows, Windows → macOS and Windows → Windows, including discovery, user consent, integrity, progress, cancellation and failures with the firewall enabled.

### WIN-022 · Low · Confirmed — Tests encode current platform and POSIX assumptions

- **Evidence and behavior.** [tests/test_stage45.py:168–180](tests/test_stage45.py#L168) verifies the AppKit import guard and runs a Linux-specific diagnostic assertion on any non-Darwin host. [tests/test_converter.py:112–116](tests/test_converter.py#L112) and [tests/test_security_regressions.py:179–190](tests/test_security_regressions.py#L179) create symlinks directly. [tests/test_application_qt.py:6–8](tests/test_application_qt.py#L6) and [tests/test_workspace_qt.py:6–7](tests/test_workspace_qt.py#L6) default to offscreen Qt. [tests/test_native_ocr.py:7](tests/test_native_ocr.py#L7) gates Apple Vision.
- **Windows effect.** The diagnostic test expects “detected Linux” even on Windows and needs a platform-specific expectation after porting. Symlink tests can depend on runner permissions/Developer Mode. Offscreen tests do not exercise Explorer, tray or native window/focus behavior. [Python Windows symlink behavior](https://docs.python.org/3.12/library/os.html#os.symlink)
- **macOS impact.** Retain native tests and substantive file-validation coverage.
- **Correction and ownership.** Update only obsolete assertions, provision targeted filesystem fixtures with suitable privilege, and add Windows-native integration and clean-machine packaging checks alongside shared tests.
- **Verification.** Run the shared suite on both Windows versions and macOS, record skips and their causes, and test actual desktop behavior in interactive sessions.

## Feature compatibility matrix

Ratings describe individual paths after accounting for startup as its own row. “Compatible by code inspection” means the implementation uses portable APIs and still needs release smoke testing.

| Feature | Classification | Reason |
|---|---|---|
| Application startup | Requires modification | Darwin guard, mandatory tray stub and platform dispatch. WIN-001, WIN-002. |
| Main GUI | Requires Windows testing | Workspace uses Qt Widgets. Native focus, placement, DPI, theme and Explorer behavior require interactive testing. WIN-015. |
| Menu bar | Requires modification | Native AppKit status menu needs a Windows tray/menu and usable Workspace entry when the tray is unavailable. WIN-002, WIN-008. |
| Settings | Requires modification | JSON and INI formats are portable. Paths, failure handling, desktop labels and watcher hooks need adjustment. WIN-004, WIN-008, WIN-009. |
| File selection | Compatible by code inspection | Qt native file dialogs and pathlib support ordinary local drive paths. Explorer drag, UNC and cloud paths have separate policy/testing needs. WIN-011, WIN-013, WIN-015. |
| Output folder | Requires modification | Qt picker and default beside-source behavior are reusable. Windows path, permissions and output rules need validation and targeted changes. WIN-011, WIN-012, WIN-014. |
| File sending | Not supported | This revision has no peer sender. WIN-021. |
| File receiving | Not supported | This revision has no listener, receiver or receive destination. WIN-021. |
| Device discovery | Not supported | No LAN discovery. Native drag observation detects a desktop interaction. WIN-003, WIN-021. |
| Transfer progress | Not supported | Workspace tracks local processing work via Qt signals. No wire byte tracking. WIN-021. |
| Transfer cancellation | Not supported | Only pre-conversion drag cancellation exists. No running transfer or transfer cancel hook. WIN-021. |
| Logging | Requires modification | Python logging is portable. AppData location, no-console fallback and sharing/rotation handling need attention. WIN-010. |
| Notifications | Requires modification | Windows `notify()` is unimplemented. WIN-007. |
| Application icons | Requires modification | No Windows executable, tray or taskbar icon configuration. WIN-020. |
| Application shutdown | Requires modification | Missing watcher-stop contract and empty Windows native cleanup. WIN-004. |
| Windows executable packaging | Not supported | The existing build is Darwin-only. A Windows spec and clean-machine validation are required. WIN-017–WIN-020. |
| Contextual drag wheel | Requires modification | Native candidate, modifiers and appearance depend on the macOS adapter. The Workspace is an independent local workflow. WIN-003, WIN-015. |
| Offline OCR | Requires modification | Apple Vision is the only implementation. Windows needs a capability gate and an approved backend for parity. WIN-005. |

## Dependencies and packaging assessment

A Windows x64 CPython 3.12 candidate can be assembled from published wheel metadata. Versions shown are evidence of wheel availability within the current constraints, without asserting a lock, resolver result or installed runtime. Windows 32-bit and ARM64 coverage require a separate complete wheel and packaging check.

| Dependency and declaration | Windows evidence and native requirements |
|---|---|
| `Pillow==13.0.0`, runtime | Published CPython 3.12 win_amd64 wheel; native imaging extensions and bundled codecs. Verify built-in AVIF, JPEG, TIFF and WebP at runtime. [Pillow release files](https://pypi.org/project/pillow/13.0.0/#files) |
| `PyMuPDF>=1.24,<2`, runtime | Example 1.26.7 win_amd64 abi3 wheel; native MuPDF and Python extension modules. Upstream documents a possible missing `MSVCP140.dll` error. Verify the exact package version's layouts, runtime DLLs and PDF parity. [PyMuPDF release files](https://pypi.org/project/PyMuPDF/1.26.7/#files) · [Installation issues](https://pymupdf.readthedocs.io/en/latest/installation.html#problems-after-installation) |
| `PySide6-Essentials>=6.8,<7`, runtime | Example 6.8.3 win_amd64 abi3 wheel and corresponding Shiboken. QtCore, QtGui and QtWidgets are the app's Qt imports. Collect matching DLLs and the Windows QPA plugin. [Essentials release files](https://pypi.org/project/PySide6-Essentials/6.8.3/#files) · [Shiboken release files](https://pypi.org/project/shiboken6/6.8.3/#files) |
| `pillow-heif==1.9.0`, runtime | CPython 3.12 win_amd64 wheel exists. Inspect the actual wheel's native libheif/codec payload and licences, and verify read and write with the capability probe. [HEIF release files](https://pypi.org/project/pillow-heif/1.9.0/#files) |
| `pillow-avif-plugin>=1.4,<2`, runtime | 1.6.0 publishes a CPython 3.12 win_amd64 wheel. The code uses it if Pillow's AVIF registration is incomplete. Verify the pinned Pillow wheel and actual AVIF/libavif runtime. [AVIF release files](https://pypi.org/project/pillow-avif-plugin/1.6.0/#files) |
| `pyobjc-framework-Cocoa`, `-Quartz`, `-UserNotifications`, `-Vision` (all `>=10` and Darwin-gated) | macOS-only, including framework/bridge dependencies such as `objc`, Foundation and AppKit. Windows needs integrations for their app-level roles. Keep PyObjC out of the Windows runtime and build. |
| `pytest>=8,<10`, development | Test tooling with no production role. The requirements file includes the same runtime dependencies. Platform-sensitive test behavior is tracked in WIN-022. |
| `py2app>=0.28.8`, packaging | Darwin-only, with macOS-specific build stack and setuptools in `setup.py`. No Windows build dependency declared. |

The macOS configuration uses `launcher.py`, sets `LSUIElement` and minimum macOS 14, targets arm64 and stages licence resources. Its build script builds only. No tracked DMG-generation process or Windows installer is present.

**Windows build feasibility.** PyInstaller can create a standalone `LocalShift.exe` with its Python interpreter and dependencies. Start with a Windows-built one-directory bundle. The executable and its adjacent files form the distribution. A single-file build would add temp extraction, startup and antivirus behavior to validate and would require separate review of practical Qt component replacement. [PyInstaller bundle modes](https://pyinstaller.org/en/stable/operating-mode.html)

**Collection checklist.** Package the launcher with the package parent import path. Confirm QtCore/Gui/Widgets, matching Qt/Shiboken DLLs, `platforms/qwindows.dll` and any required style or image plugins. Verify Pillow image-plugin collection, PyMuPDF native extensions and MuPDF libraries, then inspect `pillow_heif` and `pillow_avif` codec submodules and DLLs when used. Local imports are often discovered by analysis, so treat these as collection checks and use explicit hidden imports only where the generated dependency graph or runtime shows a gap. Include the Windows icon and stage `legal/AGPL-3.0.txt`, `LICENSE`, `COPYRIGHT.md` and `THIRD_PARTY_NOTICES.md` in the package-relative layout used by Settings. Verify UCRT/MSVC runtime dependencies and provide a supported VC++ redistributable route if required. Exclude macOS frameworks and development-only tooling. [Qt Windows deployment](https://doc.qt.io/qt-6.8/windows-deployment.html) · [PyInstaller Windows runtime guidance](https://pyinstaller.org/en/stable/usage.html#windows)

**Distribution.** Test the portable build first and evaluate a per-user signed installer when install/uninstall and Start-menu integration are required. Keep settings and logs outside the install tree. Test downloaded artifacts under Defender, SmartScreen and applicable enterprise policies. Public distribution depends on the release records in WIN-019. [Microsoft SmartScreen for Windows app developers](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation)

## Cross-platform communication assessment

| Direction | Existing support | Evidence |
|---|---|---|
| macOS → Windows | Absent | No peer sender, listener or protocol in either adapter or the shared application. |
| Windows → macOS | Absent | No Windows sender and no macOS receiver. |
| Windows → Windows | Absent | No Windows peer transport or discovery implementation. |

There are no Winsock calls, multicast, Bonjour/mDNS flows, port numbers or socket options to port. A user-selected UNC share or mounted SMB volume is OS-mediated filesystem access. The Settings source link can launch an external browser at the user’s request. The static import guard covers selected direct Python imports, while mounted shares and cloud-backed folders can involve OS networking.

The existing conversion pipeline does format-specific integrity checks, e.g. encoder round trips and image/PDF reopen checks at [core/formats.py:82–113](core/formats.py#L82) and [core/converter.py:128–172](core/converter.py#L128). It reports local job counts/errors and conversion progress through [ui/workspace/worker.py:9–29](ui/workspace/worker.py#L9) and [core/workspace_jobs.py:75–97](core/workspace_jobs.py#L75). Drag cancellation acts before submission, and Quit generally waits for jobs to finish. There is no transfer checksum, byte progress, cancellation handshake, timeout/retry or partial-receive policy.

The current converter needs no LocalShift inbound firewall rule. A future listener or discovery responder would encounter Windows Firewall's default block for unsolicited inbound traffic, with profile and enterprise-policy differences. Test real Private/Public and relevant Domain policies, multicast filtering, multiple adapters, VPNs, IPv4/IPv6, and peer isolation only if networking is approved. OS-mediated access to mounted shares has its own connectivity and credential requirements. [Microsoft Windows Firewall](https://learn.microsoft.com/en-us/windows/security/operating-system-security/network-security/windows-firewall)

## Shared-code strategy

- Retain shared image/PDF processing, capability probes, worker results, Qt Workspace layout, geometry, drag/session logic, preference schema and job scheduling wherever their existing contracts hold. Validate Windows-specific path semantics where inputs and outputs cross the filesystem boundary.
- Use narrow shared changes for lazy adapter selection, required and optional adapter methods, capability-aware settings, per-user paths, write failure handling and resource discovery. Retain current modules and core algorithms.
- Implement the Windows tray/lifecycle, Explorer operations, notifications and Windows-specific file attributes in the existing adapter or a small support module when justified. Keep macOS Cocoa integration in its current adapter. Treat global drag parity and Windows OCR as explicit feature requirements with separate acceptance criteria.
- Keep native packaging per OS and the product offline by default. Any future LAN feature can share serialization/transport across systems once explicitly specified.

## Limitations and conclusion

The audit enumerated the 73 tracked repository files and statically parsed all 63 tracked Python files. It inspected production paths, test assumptions, build and dependency declarations, and public platform/vendor documentation. The ignored `report/AUDIT_REPORT.md` is an older audit and its historical observations were not used as evidence of current behavior. No application execution on Windows, dependency installation, build, Qt desktop exercise, dependency binary inspection or macOS regression run was performed. Wheel metadata provides evidence of availability only; it does not establish successful dependency resolution, loader behavior or build quality. The existing macOS app and any DMG were outside runtime validation.

Windows support is achievable with the existing architecture. Complexity is **Medium** for a Workspace-first port of the current offline utility, and **High** if Windows release parity requires a contextual Explorer drag wheel, OCR packaging, or a new LAN transfer feature. Start with W1 to enable a reachable Windows Workspace and a dependable Quit path, then validate native integrations, filesystem behavior and a distributable binary.

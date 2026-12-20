# LocalShift Windows compatibility implementation plan

**18 December 2026 · Companion to the [Windows compatibility audit](WINDOWS_COMPATIBILITY_AUDIT.md)**

## Recommended strategy

Port the offline utility using the existing PySide6 Workspace, conversion pipeline and platform adapter contract. Select the adapter at startup, retain the native macOS menu-bar experience, and give Windows a reachable Workspace, system tray and explicit Quit action. Keep persistent settings, output publication and conversion shared, with Windows-specific path and Shell handling at their existing boundaries. Start compatibility testing with x64 CPython 3.12 on Windows 10 22H2 and a supported Windows 11 release. Confirm the release floor and dependency set before advertising broader support.

Use Workspace file selection and native drop for the first usable Windows milestone. Define contextual drag-wheel and offline OCR parity as separate release decisions. The Windows UI should expose capabilities it has, and files processed in Workspace should follow the same integrity and error behavior as on macOS. The existing app contains no peer protocol. W3 includes a decision on networking scope and a verification path for the offline release. A LAN feature requires explicit approval before design or implementation.

The complexity estimate is **Medium** for the Workspace-first offline port and **High** for contextual drag-wheel parity or a new LAN transfer system. OCR complexity depends on the selected engine and distribution requirements.

## Prioritized issues

| Priority | Issues | Target |
|---|---|---|
| Startup blockers | WIN-001 platform dispatch, WIN-002 mandatory tray | W1 |
| Reachable, reliable operation | WIN-004 Quit/watcher lifecycle, WIN-016 dependency baseline, WIN-022 platform test assumptions | W1, verified in W5 |
| Filesystem and persistence | WIN-011 reparse/cloud/mounted path policy, WIN-009 settings/INI, WIN-010 logs, WIN-012 name and length rules, WIN-013 path identity, WIN-014 publication and rollback | W2, verified in W5 |
| Desktop integration and parity | WIN-003 drag trigger, WIN-005 OCR, WIN-006 Explorer integration, WIN-007 notifications, WIN-008 labels/keys, WIN-015 native GUI behavior | W1 capability gating, W2 integration, W5 native tests |
| Requested peer features | WIN-021 discovery and transfer scope gap | W3 decision and conditional work |
| Release engineering | WIN-017 build, WIN-018 frozen runtime/resources, WIN-019 distribution prerequisites, WIN-020 icons | W4, verified in W5 |

## W1 — Critical Windows startup compatibility

**Objective.** Run the production entry point and complete a real offline Workspace conversion from source on Windows.

**Expected files.** `main.py`, `application.py`, `platform/base.py`, `platform/windows.py`, `presentation.py`, potentially `ui/workspace/window.py` and `ui/workspace/tool_page.py` for reachable Quit and capability controls, Windows dependency constraints, and the affected controller/platform tests. Reuse `launcher.py` if it works in package context.

**Required modifications.**

1. Select the OS adapter lazily. Report unsupported hosts and startup errors with the correct OS and keep the existing Darwin import/diagnostic path.
2. Implement the Windows tray action and lifetime contract. Make Workspace visible if tray availability fails, and provide an accessible Quit action on both Windows paths.
3. Give the adapter explicit required lifecycle methods and safe handling for optional capabilities. Hide or disable unsupported global drag and OCR actions on Windows until their backends work.
4. Establish a Windows x64 dependency baseline, using the audited CPython 3.12 wheel candidate as a starting point. Adapt the existing non-Darwin test and keep unsupported-host coverage.

**Dependencies.** None. Native Windows access is required to validate the milestone.

**macOS regression risks.** Adapter import order, Qt startup flags, menu actions, watcher registration and cleanup. Preserve default Darwin capability behavior and avoid a global runtime repin for the Windows dependency baseline.

**Acceptance criteria.** Source startup succeeds on both Windows versions as a standard user with no PyObjC. Workspace opens from the tray and via the unavailable-tray route, a selected image or PDF produces a real output, status is visible and Quit exits idle or after work. macOS still starts in the menu bar and launches Workspace with its existing activation behavior.

## W2 — Filesystem, settings and platform integration

**Objective.** Make local conversion reliable under Windows storage and Shell conventions and resolve the desktop parity requirements.

**Expected files.** `preferences.py`, `main.py`, `application.py`, `presentation.py`, `platform/base.py`, `platform/windows.py`, `ui/workspace/window.py`, `ui/workspace/tool_page.py`, `ui/workspace/preview.py`, `core/converter.py` and `core/workspace_jobs.py` where path policy or identity needs shared handling. Touch `core/pdf_tools.py` or `core/pdf_advanced.py` only if rollback verification exposes a shared issue. Add a small path/platform module only if multiple call sites require the same behavior. Relevant settings, converter, Workspace and native OCR tests will need updates.

**Required modifications.**

1. Resolve Windows config, geometry and logs under LocalAppData. Keep the JSON/INI formats and macOS settings paths. Surface persistence failures and ensure file diagnostics survive missing stderr or rotation failures.
2. Specify Windows handling for reparse points, cloud placeholders and mounted shares. Align path eligibility for picker, drop, preview, default output and custom output. Verify AppData permissions, Unicode, path limits, reserved names, case-sensitive directories and save collisions. Preserve exclusive reservation and identity-aware cleanup, changing them only where targeted tests identify a failure.
3. Implement Explorer folder/open and result reveal, Windows notifications with in-app status fallback, accurate settings labels, keyboard behavior and accessibility/window tests.
4. Decide which Windows release requires contextual drag-wheel and OCR parity. If contextual drag is required, prove a supported Windows drag interaction and reliable candidate/drop behavior before enabling it. If OCR is required, select an offline engine and package it. Apply capability gating for any deferred feature.

**Dependencies.** W1 application and adapter lifecycle. Windows filesystem fixtures, representative cloud/mapped paths and interactive Explorer sessions.

**macOS regression risks.** Path checks could reject previously supported mounts or alter cloud handling. Naming and deduplication changes can affect case-sensitive APFS. Persistence changes can strand prior settings. Integration changes can alter Finder reveal, native accessibility, drag timing and Apple Vision availability.

**Acceptance criteria.** Standard-user Windows settings and logs survive restart. Folder selection, save-beside-input and explicit outputs behave as documented. Conversion preserves originals and avoids clobbering collisions, with understandable errors and cleanup for failed jobs. Explorer and notification actions work with their fallback behavior. Every advertised Windows wheel/OCR capability passes its native tests. macOS settings, paths, reveal and native capabilities retain their existing behavior.

## W3 — Network discovery and cross-platform file transfers

**Objective.** Resolve the mismatch between the requested interoperability features and the repository's documented offline product behavior.

**Expected files.** For the recommended offline port, no production changes are expected in W3. Verify `tests/test_offline_imports.py` and document offline behavior in the eventual release guidance. If separately approved, scope new shared discovery/transport modules, a sender/receiver model, and corresponding controllers and tests. Possible integration points are `application.py`, `platform/base.py`, `platform/windows.py`, `platform/macos.py`, the Workspace UI, Windows packaging and `README.md`. Module names and exact scope depend on the approved protocol and UI.

**Required modifications.** For the offline release, retain the current network posture and verify the packaged app starts, converts and saves with networking disabled and the firewall enabled. If LAN transfer is approved, agree first on pairing and user consent, identity and transport, discovery scope, protocol versioning, safe receiver paths, integrity, progress, cancellation, timeouts and partial-file cleanup. Keep networking opt-in, share protocol and transfer state across OSes, and isolate OS-specific firewall/permission behavior. Update the offline product claims and import guard in line with the approved scope.

**Dependencies.** W1 for Windows application lifecycle; W2 for trustworthy receiving paths and output publication. Network implementation depends on approval of the product scope and compatibility/privacy requirements.

**macOS regression risks.** An enabled listener or discovery mechanism changes privacy expectations and may trigger firewall prompts. Transfer UI and shared concurrency can interfere with local jobs. Offline mode must retain existing behavior.

**Acceptance criteria.** For the offline release, no LocalShift peer listener or firewall exception, and local workflows operate without connectivity on both OSes. If networking is approved, pass macOS → Windows, Windows → macOS and Windows → Windows interoperability, plus macOS → macOS regression. Verify discovery or clear failure with supported adapters and network profiles, exact-content integrity, byte progress, cancellation from both ends, cleanup after disconnect/timeout, rejected incoming files, and no overwrite or unsafe receive paths.

## W4 — Windows executable packaging

**Objective.** Produce a reproducible, standalone Windows artifact for the agreed Windows OS/architecture baseline.

**Expected files.** New Windows-only PyInstaller spec, build script, dependency constraints/build requirements and application icon. Add an installer definition if that distribution route is selected. Update Windows release instructions and corresponding-source/third-party notices for the exact build. Change `launcher.py`, `main.py` or `application.py` only where needed for import context, windowed diagnostics or resource layout. The existing `build.sh`, py2app config and DMG are outside the Windows build changes.

**Required modifications.**

1. Build on Windows from the agreed Python/Qt/wheel set and keep the package parent import context. Start with a console-enabled one-directory diagnostic build, then produce the chosen windowed release bundle.
2. Verify the Qt platform plugin and DLLs, matching Shiboken, Pillow, MuPDF, HEIF/AVIF and any OCR assets. Add targeted hook/spec entries where analysis or runtime tests indicate missing items. Provide applicable VC++ runtime prerequisites and package-relative legal resources.
3. Validate a multi-resolution executable icon, tray/window icons, startup diagnostics and correct LocalAppData use. Evaluate a per-user installer, Start-menu shortcuts, upgrade/uninstall behavior and Authenticode signing/timestamping. Resolve the exact Windows release inventory, copyright/licensing and corresponding-source prerequisites before distribution.

**Dependencies.** W1 launch and W2 storage/integration behavior. An offline W3 decision allows packaging to proceed. If presenting LAN support as a release feature, finish its approved acceptance scope first.

**macOS regression risks.** Shared launcher, Qt changes or resource lookup could affect the macOS build. Keep Windows-specific rules additive and run an isolated macOS packaging smoke test. Existing macOS artifacts remain outside the Windows build process.

**Acceptance criteria.** `LocalShift.exe` and any adjacent payload run from Explorer on clean Windows 10 and 11 without user-installed Python, Qt or development tools. Verify core codecs and PDF operations, icon placement, licence viewers and readable error logs. If an installer is chosen, validate install/upgrade/uninstall, signature and download-policy behavior. Record the release build inputs and artifact inventory.

## W5 — Windows 10/11 testing and macOS regression testing

**Objective.** Produce a release evidence matrix for the supported OS configuration, source runs and frozen output.

**Expected files.** Existing suites under `tests/`, especially `test_stage45.py`, `test_application_qt.py`, `test_workspace_qt.py`, `test_converter.py`, `test_publication_camera_settings.py`, `test_security_regressions.py`, `test_offline_imports.py` and `test_native_ocr.py`. Add targeted desktop/build smoke coverage where automated integration is practical. Any corrective production changes should be limited to verified failures in W1–W4 scope.

**Required modifications.** Update obsolete platform expectations and add regressions for newly supported integration and any confirmed filesystem behavior. Test real OS sessions as well as synthetic Qt events. Record builds, dependency versions, architecture, native test results and skips. Triage defects against the audit severity and rerun impacted cases on both platforms.

**Dependencies.** W1–W4 acceptance, with W3 networking tests conditional on approved scope.

**macOS regression risks.** A Windows workaround can change common shutdown, path identity, case handling, preference loading or native controller callbacks. Compare pre-port baseline behavior with the final revision against the same macOS fixture set.

**Acceptance criteria.** Windows 10 and 11 source and clean-machine executable matrices pass the advertised feature set. macOS 14 or later, including the existing arm64 build target, passes the regression matrix. Supported versions, architectures and any intentional feature differences are documented. Outstanding findings are either resolved or explicitly accepted with evidence.

## Windows testing requirements

| Area | Coverage |
|---|---|
| Hosts | Windows 10 22H2 x64 and a supported Windows 11 x64 release, each with clean user profiles and recorded build numbers. Use native interactive sessions for Shell/GUI checks and a clean desktop snapshot without Python/Qt for the bundle. Extend the matrix only for advertised architectures and editions. |
| Launch and lifecycle | Parent-package source launch, Explorer bundle launch from another working directory, notified and unavailable tray routes, tray overflow and Explorer restart, Settings/open/Quit actions, window close/reopen, quitting during radial/Workspace work, and Windows session ending. |
| GUI and accessibility | Standard and high DPI, mixed-scale dual displays, negative display coordinates, keyboard navigation, focus/foreground activation, high contrast and reduced motion, retained window geometry off disconnected monitors and notification suppression. Test actual Explorer drop for every advertised drop feature. |
| Input and disk | Unicode, spaces, multiple drive letters, ordinary and case-sensitive NTFS folders, removable storage, ACL-denied/locked/full destinations, corrupt input, disappearing folders, long paths and collision suffixes. Cover Windows symlinks, junctions, OneDrive states, UNC and mapped-drive behavior where supported. |
| Jobs and integrity | Image conversions, HEIF/AVIF, image editing/compression, metadata, image/PDF and multi-page variants, PDF protection/organization, and OCR if offered. Reopen outputs, compare original hashes, test simultaneous same-name jobs, forced write failure and rollback, and verify progress/error surfaces. |
| Persistence and logs | Settings/geometry restart, corrupt settings, locked file replacement, log backup/rotation with sharing conflicts, and diagnostics in no-console mode. |
| Distribution and network posture | Download and launch with Defender, SmartScreen and the firewall active. If installing, verify standard-user install, upgrade and uninstall, and check runtime licensing assets. Confirm offline operation, or run the W3 peer matrix with networking opt-in if approved. |

## macOS regression testing requirements

- Exercise source and isolated py2app launches on the existing arm64 support baseline, including menu bar, no unexpected Dock presence, Workspace activation, Preview and file chooser paths, and the Quit action.
- Verify Finder single/multi-file drags, Shift/Option/Always triggers, polling fallback, permission denial, release grace, Workspace overlap/occlusion, non-activation and reduced-motion/transparency handling.
- Check normal and denied notifications, Finder reveal, Apple Vision OCR, drop rejection and activation behavior. Exercise earlier settings and INI files in the same existing configuration directory.
- Cover local, removable and mounted filesystem cases, cloud placeholders, case-sensitive and case-insensitive volumes, and shared collision/rollback, conversion, metadata, compression/editing and PDF safety tests.
- Record exact dependencies, package contents and test skips. Use an isolated build output if rebuilding for validation and keep the existing released artifact available for comparison.

## Final acceptance checklist

- [ ] Production source launch and `LocalShift.exe` work as a standard user on both advertised Windows versions.
- [ ] The Windows Workspace is reachable and Quit works with or without a tray, including busy-job cleanup.
- [ ] Local selection, output handling, integrity checks, conflict handling, progress and errors pass the Windows matrix and shared suite.
- [ ] Windows settings, geometry and logs use the approved per-user locations and recover predictably from failures.
- [ ] Windows integrations and product parity decisions match the features exposed in the UI.
- [ ] Offline operation is verified, or the approved LAN feature has passed the W3 interoperability and permissions matrix.
- [ ] Windows runtime, assets, signing decision, licence/source package and installer or portable distribution pass clean-machine verification.
- [ ] macOS source and packaged regression suites pass, with recorded evidence for native features.
- [ ] The final support statement names tested OS builds, architectures, dependencies and feature scope.

This document records proposed work. No phase was implemented during the audit.

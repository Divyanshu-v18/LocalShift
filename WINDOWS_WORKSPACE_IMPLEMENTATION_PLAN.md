# Windows Workspace implementation plan

## Decision and scope

Review and approve the findings before implementation. The proposed Windows release uses the existing PySide6 Workspace and its six actual categories, with up to 32 registered operations, the same shared processing algorithms, and local Tesseract English OCR. The contextual wheel is excluded. The macOS reference remains the existing checked-in Workspace implementation, with its current Apple Vision, Finder, storage, and desktop behavior. The six-card layout and common styling are the parity target. Windows decorations, labels, Ctrl+Q, and system contrast are deliberate integration differences. [Investigation and matrix](WINDOWS_WORKSPACE_INVESTIGATION.md)

## Priorities

| Priority | Findings | Decision gate |
|---|---|---|
| Release prerequisites | **004** local OCR provisioning, **008** distributable and strict test profile, **010** mandatory native runtime and codec diagnostics | Record an installable, known-good native source tuple and real OCR outputs before certifying feature parity. Verify a packaged build separately. |
| Data integrity | **001** staging ownership fallback, **011** native publication, rollback, locking and interruption | Define behavior for supported volumes without a stable cleanup token. Confirm failure and success behavior without deleting unrelated files or weakening exclusive creation. |
| Reachability and UX correctness | **003** tray loss, **006** quality mismatch, **002** small-display reachability, **009** native input, **013** selection responsiveness, **014** native desktop acceptance | Fix the confirmed quality mismatch. Test native cases before adjusting layout, placement, input or tray recovery. |
| Operational clarity | **005** OCR failure diagnostics, **007** inaccurate catalog, **012** OCR progress and cancellation | Align documentation and diagnostics to the implemented feature set. Agree long-job UX expectations after measuring native scans. |

Issue suffixes refer to `WORKSPACE-WIN-NNN` in the investigation. A native bring-up failure takes precedence over visual tuning. Offscreen comparisons can catch shared widget regressions and cannot satisfy the Windows desktop gate.

## Implementation groups and expected files

These are proposed paths for a later approved implementation. The investigation itself changes no production code, tests, build configurations or dependencies. Conditional file changes require the reproduction or decision identified below.

### A. Establish the native source baseline

**Depends on:** approval and access to clean Windows 10/11 x64 desktop sessions. Use a standard user, CPython 3.12, a fixed tested Qt/PySide6/Shiboken6 set within the repository constraints, and a named local English Tesseract build. Record installer state, codecs, Qt platform plugin, VC runtime state, architecture and display scale. Run initial source launches with and without a visible console. Record source parity separately from any future frozen build.

**Expected files:** no production changes for initial acceptance. After approval, add `tests/test_windows_workspace_acceptance.py` for repeatable source acceptance, and update `tests/test_tesseract_ocr.py` to distinguish the optional developer smoke test from a strict native acceptance run. Fix Windows test assumptions in `tests/test_application_qt.py` or `tests/test_workspace_qt.py` only if a native run proves an issue specific to their harness. Update `README.md` with the tested environment after a pass. Use existing `tests/test_windows_desktop.py`, `tests/test_windows_paths.py`, `tests/test_storage.py`, and `tests/test_publication_rollback.py` as inputs to the acceptance run.

**Testing:** confirm a native source launch, all six cards, format probe results, one PDF and one image round trip, and native Tesseract execution with a scanned page. Log skipped tests and reasons. A strict Windows acceptance run must fail for missing required OCR/Qt/PDF resources. A Linux or macOS offscreen pass cannot substitute.

**Mac risk:** none for environment-only work. Keep ordinary macOS collection and optional test semantics when adding the strict profile.

### B. Publication and filesystem reliability

**Findings:** 001 and 011. **Depends on:** A’s native evidence, especially NTFS and removable filesystems with and without the identity token.

Establish a policy for unverified staging ownership. Prefer keeping cleanup bound to the staging object or operation-owned staging location with evidence that unrelated paths cannot be removed. If a filesystem cannot meet the policy, return an actionable error before accepting affected output work or document a clearly bounded, approved fallback. Preserve the existing exclusive final-name reservation and collision counters unless the evidence establishes a need for a different publication method. Define what can remain after hard termination and how users can identify it safely. Do not introduce an unconditional unlink for an unknown token.

**Expected files:** `core/converter.py` and `core/windows_paths.py` for publication ownership. `preferences.py` only if native output-folder diagnostics or a volume eligibility check require it. Extend `tests/test_publication_rollback.py` and `tests/test_windows_paths.py`. Modify `core/pdf_tools.py` or `core/pdf_advanced.py` only if the multi-output call sites must carry a changed ownership token. Document any support boundary in `README.md`.

**Testing:** NTFS and physical FAT32/exFAT or the supported removable fixtures, case-sensitive names, locked files, missing IDs, denied delete ACLs, disk full, concurrent outputs, collisions, name/length boundaries, replaced paths, partial multipage batch, and hard process stop in a disposable directory. Verify originals and unrelated replacement bytes remain unchanged. Confirm no staged copies remain after a normal successful publish on claimed supported volumes.

**Mac risk:** high in shared publication. Re-run single- and multi-page PDF writers, image/metadata/protection output, competing names, cleanup and replacement checks on macOS. Keep Apple storage/link validation intact.

### C. Runtime diagnostics and Windows OCR

**Findings:** 004, 005, 010 and 012. **Depends on:** A. Work can proceed in parallel with B after a native source environment is available. When output behavior changes, repeat OCR end-to-end on B’s validated publisher.

Make mandatory GUI/PDF failures actionable even from a tray-open or no-console path. Show or document independently which optional codecs are unavailable and what the user can still do. For OCR, keep explicit local provisioning and fixed English model selection. Distinguish unavailable/misconfigured resources, child launch/loader failures and recognition failures as far as vendor behavior permits. Keep diagnostics bounded and avoid logging recognition text or confidential file contents. Use real long-file timing to decide whether the current worker and Quit contract needs changes.

**Expected files:** `platform/tesseract.py`, `application.py`, `core/formats.py`, `main.py`, `README.md`, `tests/test_tesseract_ocr.py` and `tests/test_application_qt.py`. Change `requirements.txt` only if clean native results justify adjusting a Windows marker or range. If operation tables/pickers need clearer unavailable states, the expected UI file is `ui/workspace/tool_page.py` and regression coverage goes in `tests/test_workspace_qt.py`. If page progress/cancellation becomes an approved requirement after measurement, expected shared files are `core/ocr.py`, `core/workspace_jobs.py`, `ui/workspace/worker.py`, `ui/workspace/tool_page.py`, `ui/workspace/window.py`, and `application.py`, with tests in `tests/test_tesseract_ocr.py` and `tests/test_application_qt.py`.

**Testing:** no executable, no English data, wrong model, valid local sources, actual DLL loader failures, timeout, blank output, long/multipage scans, Unicode/space-containing document and runtime paths, inherited environment overrides, valid OCR and offline recognition. Check partial-job behavior if cancellation is added. Capture codec read/write probes and actual feature runs on both OS versions. Disable notifications independently from OCR. On macOS confirm Apple Vision still works in a real session and shared reports are unchanged.

**Mac risk:** low for Tesseract adapter changes and medium for changes to shared startup/worker/progress. Preserve the macOS-only PyObjC marker and adapter route.

### D. Workspace parity and desktop reachability

**Findings:** 002, 003, 006, 009, 013 and 014. **Depends on:** A. Align quality ranges based on the confirmed source defect. For other changes, retain the existing UI until native tests show the problem or the release explicitly adopts a different requirement.

Use the existing homepage and shared pages. If small work areas hide controls, address that within the existing operation grid/scroll containers and Settings dialog. Check whether Windows recovers from Explorer restart or tray loss while Workspace is closed. If the standard tray recovery cannot keep an accessible Workspace entry point, handle the fallback in the Windows adapter/controller without reworking Mac menu-bar behavior. Keep normal in-app drag-and-drop. If slow batches freeze the UI, move validation out of the signal handler without authorizing work before validation, folding case, changing path policy, or reordering files. Do not change Shell interop or path policy based on a mock alone.

**Expected files:** `ui/workspace/tool_page.py`, `application.py`, `preferences.py`, `tests/test_workspace_qt.py`, and `tests/test_application_qt.py` for quality and approved shared UI fixes. For a reproduced layout/contrast problem, use `ui/workspace/window.py`, `ui/workspace/theme.py` and `ui/workspace/cards.py` as needed. For a reproduced native tray/reveal failure, use `platform/windows.py`, `application.py`, `ui/workspace/window.py`, `tests/test_windows_desktop.py` and `tests/test_application_qt.py`. If selection timing is a confirmed problem, work in `ui/workspace/worker.py`, `ui/workspace/tool_page.py`, and `tests/test_workspace_qt.py`, preserving the Windows validator in `core/windows_paths.py`.

**Testing:** compare paired macOS/Windows screenshots at logical size, use 100/125/150/200% scaling, independent text scaling, negative-coordinate monitors and unplug/restart. Confirm Settings and Run remain reachable by mouse and keyboard, visible focus, Narrator names, successful completion and error states. Exercise drag/drop from non-elevated Explorer, window activation, tray overflow/loss/recovery, explicit Quit, ordinary close and busy exit. Validate file associations and File Explorer selection for multiple files across directories.

**Mac risk:** medium for shared UI state, layout and quality controls, lower for Windows-only tray work. Compare default dark layout, Settings and output quality, six tool pages, Finder actions, Cmd+Q, geometry, selection and OCR. Leave `platform/macos.py` and macOS wheel internals out of this group.

### E. Documentation and release packaging

**Findings:** 007 and 008, plus remaining native acceptance from 004 and 010. **Depends on:** A’s documented results to align the user guide. Packaging acceptance follows B, C and D’s release-blocking fixes or an explicit recorded disposition for each remaining gap.

Correct the README tool catalog, image-only target-size wording, platform close behavior, Windows dependency prerequisites and offline claims. For a later W4 approval, start with a Windows-specific diagnostic artifact and verify a windowed artifact only after dependency capture is known good. Bundle local English OCR resources, codec/PDF libraries, Qt Windows QPA and runtime, legal notices, and the UI’s license data.

**Expected files:** `README.md` for documentation and the verified Windows usage matrix. For W4, proposed new files are `packaging/windows/LocalShift.spec`, `requirements-windows-build.txt`, and `tests/test_windows_package_smoke.py`. Update `THIRD_PARTY_NOTICES.md` to cover the actual bundled components after verifying their provenance. Reuse `launcher.py` if it works unchanged as the package entry point. Touch `platform/tesseract.py` in this group only for a reproduced frozen lookup or child DLL environment issue. Keep `setup.py`, `build.sh`, and `requirements-packaging.txt` macOS packaging independent.

**Testing:** package a pinned, recorded native tuple and launch on a clean Windows VM/desktop without Python/dev software on PATH, then disconnected from the network. Confirm Qt platform plugins and native modules load, all shared features still open and process, licenses are accessible, locally bundled OCR works with no separate install, and bundled/external engines do not cross-load incompatible DLLs. Verify installed source instructions independently.

**Mac risk:** low if packaging stays Windows-specific. Notice updates must accurately describe both distribution contents without changing the macOS build.

## Evidence and test sequencing

1. **Inventory first.** Record the Windows version/build, architecture, Python ABI, Qt/PySide6 and Shiboken versions, Windows QPA plugin, codecs and capabilities, PyMuPDF version, and the OCR executable/model versions and provenance. Keep source-run evidence separate from bundle evidence.
2. **Source safety before visual polishing.** Cover W2 path policy, output integrity and rollback with real files/logs. Establish the behavior when cleanup identity is unavailable. Confirm user errors before extending UI behavior.
3. **Targeted tests before shared changes.** Add a regression for each confirmed behavior being corrected. Run static offline checks and Windows-mocked tests on macOS for fast feedback. Run actual file operations and Shell manually on Windows. The currently native-only checks have skips, so require positive execution in the acceptance profile.
4. **Record output assertions.** Save test input digests, expected counts/types/page orders, source and pre-existing file integrity, errors, and screenshots at each acceptance resolution. Use fixture files intended for redistribution or generated test fixtures, not personal documents. Record which formats are unavailable in the tested tuple and why.
5. **Repeat macOS checks at integration boundaries.** Recheck shared tool registry, normal appearance, quality range, file/job state, persistence, preview behavior, PDF serialization/rollback, Finder and native OCR. Compare with the current macOS reference if an existing Apple Vision smoke test fails on the development host.

## Windows Workspace acceptance checklist

- [ ] Clean Windows 10 x64 (1809 or later, record the exact build) and Windows 11 x64 can launch the source app as a standard user with the recorded CPython 3.12/native dependencies. The claimed supported OS versions are tested directly.
- [ ] Shared dark homepage matches the reference structure, including the title/logo, Settings, two-column layout, six cards, icons, descriptions, hover/checked states, navigation and reachable controls. Approved platform differences are documented.
- [ ] All 6 categories and all expected buttons for the installed codecs open. Up to 32 operations are accounted for. Any unavailable codec is identified with evidence and clear user feedback.
- [ ] Execute every registered shared operation using real inputs. Verify image types/extensions, alpha, image/PDF sizes, PDF order/pages, authorized protection and unlock, redaction/metadata cleaning, metadata viewing, TXT/PDF exports, and successful and failed entries in a mixed batch.
- [ ] Actual English Tesseract processes image and multipage scanned-PDF inputs offline with locally staged trained data. Verify spaced/Unicode document, executable and data paths, no-model/no-engine paths, blank recognition, and timeout/error cleanup. An OCR skip is not a release pass.
- [ ] Native Explorer picker and in-window drag/drop accept eligible single/multiple local files, reject unsupported cases, preserve the originals, and use the same path policy through preview, conversion and output. Test multi-file and interrupted interactions on the actual desktop.
- [ ] Tray and trayless startup, close versus Quit, Ctrl+Q, Shell restart, focus, default file opening, grouped reveal, notifications on/off/suppressed, and busy-job exit are verified. In-app results stay available when notifications are suppressed.
- [ ] Scaling, monitor movement/restoration and unplug, negative origins, small work area, Settings and page scroll, keyboard and Narrator, and Windows contrast behavior are verified at the chosen Qt baseline.
- [ ] Per-user settings, geometry and logs survive restart, and unavailable paths, permission changes, user-profile fallback and locked log rotation are handled with useful diagnostics.
- [ ] Output tests cover native concurrency, ownership, replacements, sharing locks, permissions, interrupted stages, eligible removable volumes and collisions. Original data and unrelated files are unchanged. Successful operation leaves no unexplained staging files on claimed filesystems.
- [ ] Windows release artifact runs on a clean machine without a separate developer environment. Qt Windows platform plugin, native DLLs/codecs, OCR and English data, license resources and third-party notices are present and verified.
- [ ] macOS Workspace, Apple Vision, Finder, normal dark-theme behavior, native Quit and all shared operations pass regression checks. Existing macOS functionality remains the reference.

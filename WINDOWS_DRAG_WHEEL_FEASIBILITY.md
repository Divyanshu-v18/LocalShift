# W3.1 Windows drag-wheel feasibility

**Status: Blocked at the native activation boundary.** The parity target remains the existing PySide6 wheel and Workspace. The Windows adapter needs a supported way to recognize an actual File Explorer file drag and identify its complete selection before the cursor enters a LocalShift target. That candidate allows the shared controller to evaluate the trigger, choose valid conversion formats, and position the wheel. A later Qt drop still authorizes the conversion.

## Supported Windows interfaces

- **OLE drag and drop.** Explorer gives OLE an `IDataObject` for the active drag. A consumer registers a window with `RegisterDragDrop` and receives the data object in `IDropTarget::DragEnter` when the cursor first enters that target. This supports one or more files through normal Explorer drag and drop. It provides no documented way for a separate app outside that drag route to obtain the object. Qt uses this same OLE target model on Windows. [Microsoft Shell drag scenarios](https://learn.microsoft.com/en-us/windows/win32/shell/datascenarios) · [IDropTarget::DragEnter](https://learn.microsoft.com/en-us/windows/win32/api/oleidl/nf-oleidl-idroptarget-dragenter) · [Qt drag and drop](https://doc.qt.io/qt-6/dnd.html)
- **Accessibility drag events.** WinEvent drag-start and drag-end events are emitted by participating applications. UI Automation's Drag pattern can expose a provider's grabbed elements, including multiple elements. Those contracts do not guarantee that File Explorer exposes the complete local file paths for every relevant drag. Neither contract supplies the OLE data object. [WinEvent constants](https://learn.microsoft.com/en-us/windows/win32/winauto/event-constants) · [UI Automation drag support](https://learn.microsoft.com/en-us/windows/win32/winauto/ui-automation-support-for-drag-and-drop) · [Grabbed elements](https://learn.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationdragpattern-getcurrentgrabbeditems)
- **Mouse events and Explorer selection.** A mouse callback can report pointer activity, and Explorer can report the currently selected items in a view. These APIs do not identify which items belong to an active drag. Placing a target under an unverified gesture would insert LocalShift into the normal Explorer drop route. [Low-level mouse event data](https://learn.microsoft.com/en-us/windows/win32/api/winuser/ns-winuser-msllhookstruct) · [Explorer view selection](https://learn.microsoft.com/en-us/windows/win32/api/shldisp/nf-shldisp-ishellfolderviewdual-selecteditems) · [OLE target registration](https://learn.microsoft.com/en-us/windows/win32/api/ole2/nf-ole2-registerdragdrop)

The closest supported behavior is the existing shared Workspace drop area. Open Workspace from the Windows tray, select a conversion tool, and drag one or more eligible files from Explorer into its drop area. The tray remains a launcher. Workspace drop is an interim Windows workflow and does not satisfy the contextual-wheel parity gate. The Windows wheel remains disabled while the native activation boundary is unresolved.

## Native acceptance gate

A future Windows implementation needs a documented drag source signal with a verified, complete file payload before LocalShift becomes the drop target. Validate it in interactive File Explorer sessions on Windows 10 and 11 before enabling the capability:

- Drag one file and multiple files from Explorer. Verify the wheel appears by the cursor with the shared design, hover feedback, and formats valid for the complete payload.
- Exercise the configured Shift trigger before and during a drag, the alternate modifier if supported, and the always-show setting. Verify that ordinary Explorer drags without the configured trigger keep their normal behavior.
- Cancel with Escape, leave the wheel, and release outside a valid petal. Verify that the wheel dismisses and nothing converts. Complete a valid drop and verify it submits once and preserves the sources.
- Check Explorer folder moves and copies with LocalShift running. Check wheel placement on mixed-DPI displays and confirm the existing macOS drag workflow still works.

The feasibility review used the documented API contracts and the shared Qt code on macOS. There was no native Windows Explorer session. Offscreen Qt checks cover shared behavior only.

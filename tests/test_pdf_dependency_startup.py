"""Isolated PyMuPDF import failures with offscreen Workspace integration."""
import os
from pathlib import Path
import subprocess
import sys

import pytest


def run_isolated(mode, tmp_path, tray=False):
    return subprocess.run(
        [sys.executable, '-m', 'localshift_py.tests.test_pdf_dependency_startup',
         mode, str(tmp_path), str(int(tray))],
        cwd=Path(__file__).resolve().parents[2],
        env={**os.environ, 'QT_QPA_PLATFORM': 'offscreen'},
        capture_output=True, text=True, timeout=30,
    )


@pytest.mark.parametrize(('mode', 'tray', 'diagnostic'), [
    ('missing', False, 'PyMuPDF unavailable: No module named'),
    ('dll-import', True, 'PyMuPDF native library load failed: DLL load failed'),
    ('dll-oserror', False, 'PyMuPDF native library load failed: system loader error'),
])
def test_workspace_survives_pdf_import_failure(mode, tray, diagnostic, tmp_path):
    pytest.importorskip('PySide6')
    result = run_isolated(mode, tmp_path, tray)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stderr.count(diagnostic) == 1, result.stderr
    assert 'Workspace operation failed' not in result.stderr


@pytest.mark.parametrize('mode', ['unexpected-import', 'unexpected-module', 'unexpected-oserror'])
def test_unexpected_import_errors_are_not_optional_dependency_failures(mode, tmp_path):
    result = run_isolated(mode, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'PyMuPDF unavailable' not in result.stderr
    assert 'PyMuPDF native library load failed' not in result.stderr


def isolated_check(mode, folder, tray):
    import importlib.abc
    from unittest.mock import patch

    native_error = OSError('system loader error')
    native_error.winerror = 126
    failures = {
        'missing': ModuleNotFoundError("No module named 'pymupdf'", name='pymupdf'),
        'dll-import': ImportError('DLL load failed while importing _extra: missing module',
                                  name='pymupdf._extra'),
        'dll-oserror': native_error,
        'unexpected-import': ImportError('cannot import name helper', name='unrelated'),
        'unexpected-module': ModuleNotFoundError('unrelated module', name='unrelated'),
        'unexpected-oserror': OSError('unrelated application error'),
    }
    failure = failures[mode]

    class BrokenPdfImport(importlib.abc.MetaPathFinder):
        attempts = 0

        def find_spec(self, fullname, path=None, target=None):
            if fullname == 'pymupdf':
                self.attempts += 1
                raise failure

    assert 'pymupdf' not in sys.modules
    finder = BrokenPdfImport()
    sys.meta_path.insert(0, finder)

    from localshift_py.core.formats import capabilities

    if mode.startswith('unexpected-'):
        try:
            capabilities()
        except (ImportError, OSError) as exc:
            assert exc is failure
        else:
            raise AssertionError('The unexpected import failure was suppressed.')
        assert finder.attempts == 1
        return

    from PIL import Image
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QSystemTrayIcon
    from localshift_py.application import Application
    from localshift_py.core.workspace_jobs import run_jobs
    from localshift_py.main import platform_adapter
    from localshift_py.platform.windows import WindowsPlatform
    from localshift_py.preferences import Preferences
    from localshift_py.ui.workspace.cards import ToolCard
    from localshift_py.ui.workspace.window import WorkspaceWindow

    assert finder.attempts == 0, 'Importing the Workspace must not load PyMuPDF.'
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    adapter = platform_adapter('Windows')()
    assert isinstance(adapter, WindowsPlatform)
    prefs = Preferences(notifications=False, reveal_in_finder=False)
    controller = Application(app, adapter, prefs=prefs, preference_path=folder / 'settings.json')
    try:
        with patch.object(QSystemTrayIcon, 'isSystemTrayAvailable', return_value=tray):
            controller.start()
        assert controller.workspace_only is not tray
        if tray:
            assert controller.workspace is None and adapter._tray.isVisible()
            next(action for action in adapter._menu.actions() if action.text() == 'Open LocalShift').trigger()
            app.processEvents()
        window = controller.workspace
        assert isinstance(window, WorkspaceWindow) and window.isVisible()
        keys = ('convert', 'pdf', 'compress', 'organize', 'protect', 'info')
        cards = window.findChildren(ToolCard)
        assert tuple(card.key for card in cards) == keys
        assert all(card.isVisible() for card in cards)
        for key in keys:
            window.open_group(key)
            assert window.current.options

        image = folder / 'Input image.png'
        with Image.new('RGB', (40, 40), 'white') as sample:
            sample.save(image, compress_level=0)
        pdf = folder / 'Input document.pdf'
        pdf.write_bytes(b'%PDF-1.4\n')
        original_paths = (image.read_bytes(), pdf.read_bytes())

        def run_page(group, operation, path):
            window.open_group(group)
            page = window.current
            page.select_operation(operation)
            page.add_files((path,))
            page.run_button.click()
            for _ in range(500):
                if not page.busy:
                    break
                QTest.qWait(10)
            assert not page.busy
            return page

        page = run_page('convert', 'JPG', image)
        assert page.notice.text() == '1 file converted'
        with Image.open(folder / 'Input image-converted.jpg') as output:
            assert output.format == 'JPEG' and output.size == (40, 40)

        page = run_page('pdf', 'combined', image)
        assert page.errors.isVisible()
        error = page.errors.toPlainText()
        message = capabilities()['PDF'].detail
        assert 'PyMuPDF' in message and message in error
        assert 'Traceback' not in error
        assert ('Install PyMuPDF' if mode == 'missing' else 'the log') in error
        assert not (folder / 'Images.pdf').exists()

        window.open_group('organize')
        page = window.current
        page.select_operation('split')
        page.add_files((pdf,))
        for _ in range(500):
            if page.preview.status.text() == message:
                break
            QTest.qWait(10)
        assert page.preview.status.text() == message

        settings = controller.conversion_settings()
        blocked = [
            (image, 'separate', 'VIEW'), (pdf, 'pdf:PNG', 'VIEW'),
            (pdf, 'pdf_compress', 'VIEW'), (pdf, 'merge', 'VIEW'),
            (pdf, 'split', 'VIEW'), (pdf, 'extract', 'VIEW'), (pdf, 'reorder', 'VIEW'),
            (pdf, 'protect_pdf', 'VIEW'), (pdf, 'unlock_pdf', 'VIEW'),
            (pdf, 'pdf_redact', 'VIEW'), (pdf, 'clean_pdf', 'VIEW'),
            (pdf, 'info', 'VIEW'), (pdf, 'metadata', 'TXT'), (image, 'info', 'PDF'),
            (pdf, 'ocr', 'VIEW'),
        ]

        def recognize(data):
            assert data.startswith(b'\x89PNG')
            return 'Offline recognizer result'

        for path, operation, report in blocked:
            result, = run_jobs((path,), operation, settings, report,
                               options={'password': 'a password', 'redact': True}, recognize=recognize)
            assert not result.success and result.text == message and not result.outputs, (operation, result)

        for operation, report in [('compress_image', 'VIEW'), ('clean_image', 'VIEW'),
                                  ('metadata', 'TXT'), ('ocr', 'VIEW')]:
            result, = run_jobs((image,), operation, settings, report, recognize=recognize)
            assert result.success and all(path.is_file() for path in result.outputs), result
        results = run_jobs((image, pdf), 'info', settings)
        assert results[0].success and 'Dimensions: 40' in results[0].text
        assert not results[1].success and results[1].text == message
        assert (image.read_bytes(), pdf.read_bytes()) == original_paths
        assert finder.attempts == 1
    finally:
        controller.shutdown()


if __name__ == '__main__':
    isolated_check(sys.argv[1], Path(sys.argv[2]), bool(int(sys.argv[3])))

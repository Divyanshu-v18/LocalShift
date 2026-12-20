"""Workspace-only colors and layout. The radial theme is untouched."""
WIDTH, HEIGHT = 1040, 720
MIN_WIDTH, MIN_HEIGHT = 900, 640
TEAL = '#45c9c2'
SYSTEM_CONTRAST_STYLE = '''
QFrame[card="true"], QFrame[drop="true"] { border: 1px solid palette(window-text); }
QFrame[card="true"]:focus { border: 2px solid palette(highlight); }
QLabel[heading="true"] { font-size: 23px; font-weight: 700; }
QLabel[section="true"] { font-size: 15px; font-weight: 600; }
'''
STYLE = '''
QWidget#workspace, QWidget#workspaceBody { background: #202124; color: #f1f1f3; }
QWidget { color: #f1f1f3; font-size: 13px; }
QLabel[muted="true"] { color: #adb0b6; }
QLabel[heading="true"] { font-size: 23px; font-weight: 700; }
QLabel[section="true"] { font-size: 15px; font-weight: 600; }
QPushButton { background: #33353a; border: 1px solid #45474c; border-radius: 8px; padding: 6px 12px; min-height: 22px; }
QPushButton:focus, QComboBox:focus, QLineEdit:focus, QAbstractSpinBox:focus { border-color: #45c9c2; }
QPushButton:pressed { background: #254c4b; }
QPushButton:hover { background: #42454a; }
QPushButton:checked { background: #244a4a; border-color: #45c9c2; }
QPushButton[primary="true"] { background: #268b86; border-color: #389c97; font-weight: 600; }
QPushButton[primary="true"]:hover { background: #309e98; }
QPushButton[link="true"] { color: #75c8b7; background: transparent; border-color: transparent; }
QPushButton[link="true"]:hover, QPushButton[link="true"]:focus { border-color: #45c9c2; }
QPushButton:disabled { color: #777980; background: #2a2b2f; border-color: #36373a; }
QFrame[card="true"] { background: #292b2f; border: 1px solid #3c3e43; border-radius: 16px; }
QFrame[card="true"]:hover { border-color: #62666c; background: #303237; }
QFrame[drop="true"] { background: #233334; border: 1px dashed #45918e; border-radius: 18px; }
QListWidget, QPlainTextEdit { background: #292b2f; color: #f1f1f3; border: 1px solid #414349; border-radius: 7px; padding: 3px; }
QComboBox, QLineEdit { background: #292b2f; color: #f1f1f3; border: 1px solid #414349; border-radius: 6px; padding: 4px 8px; min-height: 26px; }
QComboBox { padding-right: 24px; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right; width: 22px; }
QSpinBox, QDoubleSpinBox { min-height: 30px; min-width: 100px; }
QSlider { min-height: 30px; }
QCheckBox { min-height: 28px; }
/* Restore the earlier tool-page style without affecting cards or header. */
QWidget#toolPage QLabel[heading="true"] { font-size: 27px; font-weight: 700; }
QWidget#toolPage QPushButton { padding: 9px 13px; min-height: 22px; }
QWidget#toolPage QPushButton:disabled,
QWidget#toolPage QPushButton[primary="true"]:disabled,
QWidget#toolPage QPushButton[link="true"]:disabled { color: #adb0b6; background: #2a2b2f; border-color: #45474c; }
QWidget#toolPage QFrame#actionBar { background: transparent; border: none; }
QComboBox:disabled, QLineEdit:disabled, QAbstractSpinBox:disabled, QCheckBox:disabled { color: #85888d; }
QListWidget::item { padding: 5px; }
QListWidget::item:selected { background: #285655; }
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { width: 9px; background: transparent; }
QScrollBar::handle:vertical { background: #53565c; border-radius: 4px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QProgressBar { border: 1px solid #414349; border-radius: 5px; text-align: center; }
QProgressBar::chunk { background: #268b86; border-radius: 4px; }
'''

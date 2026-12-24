import re
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

from config.settings import ASSETS_DIR


COLORS = {
    "day": dict(canvas="#F3F1EB", surface="#FFFEFA", raised="#FFFFFF",
                recess="#EAE7DF", text="#232733", secondary="#4E5668",
                muted="#636C80", border="#D8DBE2", accent="#324C83",
                action="#324D85", accent_fill="#E3EAF8", danger="#A7303C",
                success="#496383", warning="#85541B", ink="28, 39, 62"),
    "night": dict(canvas="#171A20", surface="#20242D", raised="#2A303B",
                  recess="#13161C", text="#EDF0F6", secondary="#C7CEDD",
                  muted="#A4AFC5", border="#3A4354", accent="#A6BBF4",
                  action="#405D9D", accent_fill="#2D3B59", danger="#FF9EA7",
                  success="#AEC5E8", warning="#EFC388", ink="225, 233, 255"),
}

# Compatibility roles for widget-level styles inherited from the original desktop UI.
_GROUPS = {
    "canvas": "090A0F 090B11 0B0D14 0E1017 0D1018 0F1117 0F111A 0E1119 10131C",
    "surface": "12141C 131724 141722 161922 151823 171A24 151922 181B25 161A24 161A23 121621 151821 13151D 131620 141824 0F121B",
    "raised": "1B1F2A 1E2230 1A1D29 1A1E2A 181C27 202534 222636 1B1F2C 1C2030 171B27",
    "recess": "0F172A 111827 0B1220 0A0C12 09090B 101219 020617",
    "border": "334155 27272A 1E293B 252938 242837 262C3C 2A3040 252B3B",
    "text": "E4E6EB F4F4F5 F8FAFC FAFAFA F1F5F9 E2E8F0 E5E7EB F3F4F6",
    "secondary": "CBD5E1 A1A1AA A1A7B4 D1D5DB B8BEC9 D4D4D8",
    "muted": "52525B 64748B 94A3B8 71717A 6B7280 9CA3AF 475569",
    "accent": "60A5FA 93C5FD 38BDF8 A5B4FC BFDBFE 818CF8 7DD3FC",
    "action": "2563EB 3B82F6 1D4ED8 2563EB 4F46E5",
    "danger": "F87171 FECACA EF4444 FB7185",
    "success": "34D399 10B981 22C55E 4ADE80",
    "warning": "FBBF24 F59E0B FACC15 FDE68A",
}
_ROLES = {f"#{value}": role for role, values in _GROUPS.items() for value in values.split()}
_LITERAL = re.compile(r"#[0-9a-f]{6}(?![0-9a-f])", re.IGNORECASE)
_WHITE_OVERLAY = re.compile(r"rgba\(\s*255\s*,\s*255\s*,\s*255\s*,", re.IGNORECASE)
_BLUE_OVERLAY = re.compile(r"rgba\(\s*(?:59\s*,\s*130\s*,\s*246|37\s*,\s*99\s*,\s*235|96\s*,\s*165\s*,\s*250)\s*,")
_SUCCESS_OVERLAY = re.compile(r"rgba\(\s*16\s*,\s*185\s*,\s*129\s*,")
_mode = "night"
_families = ("Segoe UI", "Georgia")
_fonts_loaded = False


def palette_color(role):
    return COLORS[_mode][role]


def themed_hex(value):
    role = _ROLES.get(value.upper())
    return palette_color(role) if role else value


def ink(value):
    return QColor(themed_hex(value))


def load_fonts():
    global _families, _fonts_loaded
    if _fonts_loaded:
        return
    font_dir = Path(ASSETS_DIR, "fonts")
    families = []
    for file, fallback in (("Inter.ttf", "Segoe UI"), ("Literata.ttf", "Georgia")):
        font_id = QFontDatabase.addApplicationFont(str(font_dir / file))
        names = QFontDatabase.applicationFontFamilies(font_id) if font_id != -1 else []
        families.append(names[0] if names else fallback)
    _families = tuple(families)
    _fonts_loaded = True


def font_family(editorial=False):
    return _families[1 if editorial else 0]


def _local_qss(source, literal_colors=()):
    source = _LITERAL.sub(
        lambda match: match[0] if match[0] in literal_colors else themed_hex(match[0]), source
    )
    source = _WHITE_OVERLAY.sub(f"rgba({palette_color('ink')},", source)
    rgb = QColor(palette_color("accent"))
    source = _BLUE_OVERLAY.sub(f"rgba({rgb.red()}, {rgb.green()}, {rgb.blue()},", source)
    success = QColor(palette_color("success"))
    source = _SUCCESS_OVERLAY.sub(f"rgba({success.red()}, {success.green()}, {success.blue()},", source)
    return source.replace("@editorial", f'"{font_family(True)}"')


def set_style(widget, source, *, literal_colors=()):
    if source and "{" not in source:
        # A bare stylesheet on a container otherwise affects all its children.
        scope = str(id(widget))
        widget.setProperty("luminaStyleScope", scope)
        source = f'*[luminaStyleScope="{scope}"] {{ {source} }}'
    widget.setProperty("_luminaStyle", source)
    widget.setProperty("_luminaLiteralColors", list(literal_colors))
    widget.setStyleSheet(_local_qss(source, literal_colors))


def set_icon_label(label, icon, size):
    label.setProperty("_luminaIcon", icon)
    label.setProperty("_luminaIconSize", QSize(size, size))
    label.setPixmap(icon.pixmap(QSize(size, size), label.devicePixelRatioF()))


def apply_theme(preference):
    global _mode
    app = QApplication.instance()
    system_dark = app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    _mode = ("night" if system_dark else "day") if preference == "system" else preference
    if _mode not in COLORS:
        _mode = "night"
    palette = QPalette()
    for qt_role, color_role in {
        QPalette.Window: "canvas", QPalette.WindowText: "text",
        QPalette.Base: "surface", QPalette.AlternateBase: "canvas",
        QPalette.Text: "text", QPalette.Button: "surface", QPalette.ButtonText: "text",
        QPalette.ToolTipBase: "raised", QPalette.ToolTipText: "text",
        QPalette.Highlight: "action", QPalette.Link: "accent",
        QPalette.PlaceholderText: "muted",
    }.items():
        palette.setColor(qt_role, QColor(palette_color(color_role)))
    palette.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
    palette.setColor(QPalette.Disabled, QPalette.Text, QColor(palette_color("muted")))
    palette.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(palette_color("muted")))
    app.setPalette(palette)
    font = QFont(font_family(), 10)
    font.setFamilies([font_family(), "Segoe UI", "Segoe UI Symbol", "Arial"])
    app.setFont(font)
    app.setStyleSheet(_app_qss())
    for widget in app.allWidgets():
        source = widget.property("_luminaStyle")
        if source is not None:
            widget.setStyleSheet(_local_qss(source, widget.property("_luminaLiteralColors") or ()))
        icon = widget.property("_luminaIcon")
        if icon is not None:
            widget.setPixmap(icon.pixmap(widget.property("_luminaIconSize"), widget.devicePixelRatioF()))
        widget.update()


def _app_qss():
    qss = """
    QWidget { color: @text; }
    QMainWindow, QStackedWidget, QDialog, QMessageBox { background: @canvas; }
    QLabel { background: transparent; }
    QFrame#AppNavigation, QFrame#ReaderTopBar, QFrame#ReaderBottomBar {
        background: @surface; border-bottom: 1px solid @border;
    }
    QPushButton#ReaderPageArrow {
        background: @surface; border: 1px solid @border; border-radius: 21px; padding: 0;
    }
    QPushButton#ReaderPageArrow:hover { border-color: @accent; background: @accent_fill; }
    QFrame#FullscreenBar {
        background: @surface; border: 1px solid @border; border-radius: 16px;
    }
    QFrame#FullscreenBar QPushButton {
        background: transparent; color: @text; border: 1px solid transparent;
        border-radius: 9px; padding: 3px; font-size: 13px;
    }
    QFrame#FullscreenBar QPushButton:hover, QFrame#FullscreenBar QPushButton:checked {
        background: @accent_fill; color: @accent;
    }
    QFrame#FullscreenBar QPushButton#FullscreenPage { padding: 3px 7px; background: @recess; }
    QFrame#FullscreenBar QPushButton#FullscreenPage:hover { border-color: @accent; }
    QFrame#FullscreenBar QPushButton#FullscreenExit {
        color: @accent; background: @accent_fill; font-size: 12px;
    }
    QFrame#FullscreenBar QPushButton#FullscreenExit:hover { border-color: @accent; }
    QFrame#FullscreenBar QPushButton:focus { border-color: @accent; }
    QLabel#FullscreenPercent { color: @secondary; font-size: 12px; font-weight: 600; }
    QFrame#AppearancePopover { background: @surface; border: 1px solid @border; }
    QWidget#AppearanceContent { background: @surface; }
    QLabel#ReaderFormat {
        color: @accent; background: @accent_fill; border-radius: 5px; padding: 3px 7px;
        font-size: 10px; font-weight: 700;
    }
    QLabel#ScaleValue { color: @accent; font-size: 14px; font-weight: 700; }
    QFrame#AppearanceTabs { background: @recess; border-radius: 9px; }
    QFrame#AppearanceTabs QPushButton {
        background: transparent; color: @secondary; border: none; padding: 6px 8px;
    }
    QFrame#AppearanceTabs QPushButton:hover { background: @surface; }
    QFrame#AppearanceTabs QPushButton:checked {
        background: @raised; border: 1px solid @border; color: @accent;
    }
    QFrame#AppearanceTabs QPushButton:focus { border: 1px solid @accent; }
    QWidget#AppearanceContent QCheckBox { spacing: 8px; font-size: 12px; }
    QWidget#AppearanceContent QCheckBox::indicator {
        width: 32px; height: 20px; border: none; background: transparent;
    }
    QWidget#AppearanceContent QFrame#SegmentedControl QPushButton {
        padding: 5px 7px; font-size: 12px;
    }
    QSlider#ReadingScale::groove:horizontal { height: 5px; border-radius: 2px; background: @border; }
    QSlider#ReadingScale::sub-page:horizontal { background: @accent; border-radius: 2px; }
    QSlider#ReadingScale::handle:horizontal {
        width: 14px; margin: -5px 0; border: 1px solid @accent; background: @accent; border-radius: 7px;
    }
    QSlider#ReadingScale::handle:horizontal:hover, QSlider#ReadingScale::handle:horizontal:focus {
        background: @raised; border: 2px solid @accent;
    }
    QLabel#PopoverSectionTitle { color: @secondary; font-size: 12px; font-weight: 700; }
    QLabel#AppWordmark, QLabel#EditorialTitle { font-family: "@display"; font-weight: 600; }
    QLabel#AppWordmark { font-size: 19px; }
    QLabel#EditorialTitle { font-size: 32px; color: @text; }
    QLabel#PageDescription { font-size: 13px; color: @secondary; }
    QFrame#LibrarySidebar, QFrame#TocDrawer {
        background: @surface; border-right: 1px solid @border;
    }
    QFrame#SidebarDivider { background: @border; }
    QLabel#SidebarSectionLabel { font-weight: 700; font-size: 11px; color: @muted; }
    QFrame#SidebarNavItem { border-radius: 8px; border: 1px solid transparent; }
    QFrame#SidebarNavItem:hover, QFrame#SidebarNavItem:focus { border-color: @accent; }
    QFrame#SidebarNavItem[dropTarget="true"] { border: 2px solid @accent; background: @accent_fill; }
    QFrame#SidebarSectionToggle { border: 1px solid transparent; border-radius: 5px; }
    QFrame#SidebarSectionToggle:focus { border-color: @accent; }
    QFrame#SidebarNavItem[active="true"] { background: @accent_fill; border-color: @border; }
    QLabel#NavItemBadge { color: @secondary; font-size: 11px; padding: 2px 6px; }
    QFrame#SettingsCard, QFrame#SidebarFolderCard, QFrame#BufferingCard,
    QFrame#EmptyState, QFrame#BookCard, QFrame#HeroContinueCard {
        background: @surface; border: 1px solid @border; border-radius: 13px;
    }
    QFrame#HeroContinueCard { background: @accent_fill; }
    QFrame#BookCard:hover, QFrame#BookCard:focus { border-color: @accent; }
    QFrame#BookCard[selected="true"] { background: @accent_fill; border: 2px solid @accent; }
    QCheckBox#BookSelection { background: @raised; border: 1px solid @border; border-radius: 7px; padding-left: 5px; }
    QCheckBox#BookSelection::indicator { width: 16px; height: 16px; }
    QFrame#BulkBar { background: @accent_fill; border: 1px solid @border; border-radius: 9px; }
    QLabel#LibraryDrop { background: @accent_fill; color: @accent; border: 2px dashed @accent;
        border-radius: 12px; font-size: 17px; font-weight: 600; }
    QLabel#SettingsSectionTitle { color: @text; font-size: 17px; font-weight: 700; }
    QPushButton, QToolButton {
        background: @surface; border: 1px solid @border; border-radius: 7px;
        padding: 6px 12px; font-weight: 600; min-height: 20px;
    }
    QPushButton:hover, QToolButton:hover { background: @raised; border-color: @accent; }
    QPushButton:focus, QToolButton:focus { border: 2px solid @accent; }
    QPushButton:disabled, QToolButton:disabled { color: @muted; background: @recess; }
    QPushButton#NavDestination { background: transparent; border-color: transparent; padding: 6px 10px; }
    QPushButton#NavDestination:hover, QPushButton#NavDestination:focus { border-color: @accent; }
    QPushButton#ReaderMore::menu-indicator { image: none; }
    QPushButton#NavDestination:checked, QPushButton#SegmentBtn:checked,
    QPushButton#IconToolBtn:checked, QToolButton:checked {
        color: @accent; background: @accent_fill; border-color: @border;
    }
    QPushButton#PrimaryBtn, QPushButton#TtsPlayBtn {
        background: @action; color: white; border-color: @action;
    }
    QPushButton#PrimaryBtn:hover, QPushButton#PrimaryBtn:focus,
    QPushButton#TtsPlayBtn:hover, QPushButton#TtsPlayBtn:focus {
        background: @action; border-color: @accent; color: white;
    }
    QPushButton#PrimaryBtn:disabled { color: @muted; background: @recess; border-color: @border; }
    QPushButton#IconToolBtn, QPushButton#ClusterBtn { padding: 4px; }
    QLineEdit, QSpinBox, QDateEdit, QComboBox, QPlainTextEdit, QTextEdit {
        background: @surface; border: 1px solid @border; border-radius: 7px; padding: 6px 9px;
        selection-background-color: @action; selection-color: white;
    }
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {
        border-color: @accent;
    }
    QMenu, QComboBox QAbstractItemView, QToolTip {
        background: @raised; border: 1px solid @border; border-radius: 7px; padding: 5px;
    }
    QMenu::item { padding: 7px 15px; }
    QMenu::item:selected { background: @accent_fill; color: @text; }
    QScrollArea, QTabWidget::pane { border: none; background: transparent; }
    QScrollBar:vertical { background: transparent; width: 10px; margin: 3px; }
    QScrollBar:horizontal { background: transparent; height: 10px; margin: 3px; }
    QScrollBar::handle { border-radius: 3px; background: @muted; min-height: 20px; min-width: 20px; }
    QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
    QHeaderView::section {
        background: @recess; color: @secondary; border: none;
        border-bottom: 1px solid @border; padding: 9px 10px; font-weight: 700;
    }
    QTableView, QTreeView, QListView {
        background: @surface; alternate-background-color: @canvas;
        border: 1px solid @border; gridline-color: @border;
        selection-background-color: @accent_fill; selection-color: @text;
    }
    QTabBar::tab { padding: 9px 12px; color: @secondary; border-bottom: 2px solid transparent; }
    QTabBar::tab:selected { color: @accent; border-color: @accent; }
    QProgressBar { background: @recess; border: none; border-radius: 4px; text-align: center; }
    QProgressBar::chunk { background: @action; border-radius: 4px; }
    """
    return re.sub(r"@(\w+)", lambda match: font_family(True) if match[1] == "display"
                  else palette_color(match[1]), qss)

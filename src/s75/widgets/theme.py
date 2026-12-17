from pathlib import Path
from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QAbstractButton, QApplication, QWidget

from s75.widgets.icons import icon

ASSETS = Path(__file__).resolve().parents[1] / "assets"
LIGHT = {
    "desk": "#eceef2",
    "surface": "#fbfcfe",
    "field": "#ffffff",
    "rail": "#f8f9fb",
    "ink": "#202635",
    "muted": "#566275",
    "subtle": "#6b7789",
    "line": "#d8dfe8",
    "border": "#c7cfda",
    "hover": "#e9edf4",
    "track": "#dbe1ec",
    "focus": "#1e4cc7",
    "accent": "#2b56d4",
    "pressed": "#1d3fa6",
    "action": "#ffffff",
    "tint": "#e4ecff",
    "disabled": "#818b9c",
    "success": "#126b4f",
    "notice": "#e1f4ec",
    "warning": "#92480e",
    "error": "#fff0df",
    "led": "#159166",
}
DARK = {
    "desk": "#191b20",
    "surface": "#23262d",
    "field": "#2c3038",
    "rail": "#202329",
    "ink": "#eef1f7",
    "muted": "#b2bccd",
    "subtle": "#9da8bb",
    "line": "#363c48",
    "border": "#484f5e",
    "hover": "#333945",
    "track": "#434b5b",
    "focus": "#aec5ff",
    "accent": "#9db9ff",
    "pressed": "#80a3f6",
    "action": "#101d3c",
    "tint": "#2e4067",
    "disabled": "#828b9c",
    "success": "#73dcaf",
    "notice": "#1d3a33",
    "warning": "#ffc88f",
    "error": "#443223",
    "led": "#56d3a1",
}
colors = LIGHT.copy()


def font_family() -> str:
    available = set(QFontDatabase.families())
    return next(
        (
            font
            for font in ("Inter", "Adwaita Sans", "Noto Sans", "DejaVu Sans")
            if font in available
        ),
        QApplication.font().family(),
    )


def set_symbol(button: QAbstractButton, name: str, role: str = "muted") -> None:
    button.setProperty("symbol", name)
    button.setProperty("iconRole", role)
    button.setIcon(icon(name, colors[role], button.iconSize().width()))


def repolish(widget: QWidget):
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def apply_theme(app: QApplication, choice: str) -> None:
    dark = choice == "dark" or (
        choice == "system" and app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    )
    colors.update(DARK if dark else LIGHT)
    palette = QPalette()
    for role, token in {
        "Window": "desk",
        "Base": "field",
        "AlternateBase": "surface",
        "Button": "surface",
        "WindowText": "ink",
        "Text": "ink",
        "ButtonText": "ink",
        "Highlight": "accent",
        "HighlightedText": "action",
        "PlaceholderText": "subtle",
        "ToolTipBase": "surface",
        "ToolTipText": "ink",
        "Link": "focus",
        "BrightText": "ink",
    }.items():
        palette.setColor(getattr(QPalette, role), QColor(colors[token]))
    app.setPalette(palette)
    family = font_family()
    font = QFont(family)
    font.setPixelSize(14)
    app.setFont(font)
    style = Template((ASSETS / "theme.qss").read_text(encoding="utf-8"))
    app.setStyleSheet(
        style.substitute(
            **colors,
            family=family,
            down=(ASSETS / "chevron.svg").as_posix(),
            up=(ASSETS / "up.svg").as_posix(),
        )
    )
    for button in app.allWidgets():
        if isinstance(button, QAbstractButton) and button.property("symbol"):
            set_symbol(button, button.property("symbol"), button.property("iconRole"))

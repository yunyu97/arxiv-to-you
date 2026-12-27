"""Look and small widgets."""
import threading
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPalette
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QSizePolicy, QVBoxLayout, QWidget)

LIGHT = dict(bg="#ffffff", rail="#f2f5f8", text="#1c2630", soft="#55616d", line="#dde3e9", accent="#0f4c81",
             on="#ffffff", tint="#e4eef7", field="#ffffff", edge="#b4bfca", warn="#9a3412", hover="#e9eef3")
DARK = dict(bg="#14191f", rail="#1b222a", text="#e7ecf1", soft="#a6b2be", line="#2c3640", accent="#86bdeb",
            on="#0d1b28", tint="#213549", field="#1b222a", edge="#4d5a67", warn="#f0a37c", hover="#26303a")
ASSETS = Path(__file__).parent / "assets"
SERIF = ["Cambria", "Charter", "Noto Serif", "DejaVu Serif", "Georgia"]


def colours():
    return DARK if QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark else LIGHT


def apply_look(app):
    c = colours()
    pal = QPalette()
    for role, key in ((QPalette.Window, "bg"), (QPalette.Base, "field"), (QPalette.AlternateBase, "rail"),
                      (QPalette.Text, "text"), (QPalette.WindowText, "text"), (QPalette.ButtonText, "text"),
                      (QPalette.Button, "rail"), (QPalette.Highlight, "accent"), (QPalette.HighlightedText, "on"),
                      (QPalette.ToolTipBase, "rail"), (QPalette.ToolTipText, "text"),
                      (QPalette.PlaceholderText, "soft"), (QPalette.Link, "accent")):
        pal.setColor(role, QColor(c[key]))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor(c["soft"]))
    pal.setColor(QPalette.Disabled, QPalette.WindowText, QColor(c["soft"]))
    app.setPalette(pal)
    app.setStyleSheet("""
    QWidget { font-size: 10.5pt; color: %(text)s; }
    QLabel[role="soft"], QCheckBox[role="soft"] { color: %(soft)s; }
    QLabel[role="warn"] { color: %(warn)s; }
    QLabel[role="h1"] { font-size: 19pt; font-weight: 600; }
    QLabel[role="h2"] { font-size: 12.5pt; font-weight: 600; }
    QLabel[role="why"] { background: %(tint)s; border-radius: 4px; padding: 2px 7px; font-size: 9.5pt; }
    QScrollArea, QScrollArea > QWidget > QWidget { background: %(bg)s; border: 0; }
    #rail { background: %(rail)s; }
    #rail QPushButton[role="nav"] { text-align: left; padding: 9px 14px; border: 0; border-radius: 6px; background: transparent; }
    #rail QPushButton[role="nav"]:hover { background: %(hover)s; }
    #rail QPushButton[role="nav"]:checked { background: %(tint)s; color: %(accent)s; font-weight: 600; }
    QPushButton { padding: 6px 14px; border: 1px solid %(edge)s; border-radius: 6px; background: %(field)s; }
    QPushButton:hover { background: %(hover)s; }
    QPushButton:focus { border: 1px solid %(accent)s; }
    #rail QPushButton[role="nav"]:focus { border: 1px solid %(accent)s; padding: 8px 13px; }
    QPushButton:disabled { color: %(soft)s; border-color: %(line)s; }
    QPushButton[role="main"] { background: %(accent)s; color: %(on)s; border-color: %(accent)s; font-weight: 600; }
    QPushButton[role="main"]:disabled { background: %(line)s; color: %(soft)s; border-color: %(line)s; }
    QPushButton[role="link"] { border: 1px solid transparent; background: transparent; color: %(accent)s; padding: 4px 6px; }
    QPushButton[role="link"]:hover { text-decoration: underline; }
    QPushButton[role="link"]:focus { border-color: %(accent)s; }
    QPushButton[role="title"] { border: 1px solid transparent; background: transparent; text-align: left; padding: 0; }
    QLineEdit, QPlainTextEdit, QComboBox { background: %(field)s; border: 1px solid %(edge)s;
        border-radius: 6px; padding: 5px 8px; selection-background-color: %(accent)s; selection-color: %(on)s; }
    QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border-color: %(accent)s; }
    QCheckBox, QRadioButton { spacing: 8px; }
    QCheckBox::indicator, QRadioButton::indicator { width: 15px; height: 15px; border: 1px solid %(edge)s; background: %(field)s; }
    QCheckBox::indicator { border-radius: 4px; }
    QRadioButton::indicator { border-radius: 8px; }
    QCheckBox::indicator:checked { background: %(accent)s; border-color: %(accent)s; image: url(%(tick)s); }
    QRadioButton::indicator:checked { background: %(field)s; border: 5px solid %(accent)s; width: 7px; height: 7px; }
    QCheckBox::indicator:focus, QRadioButton::indicator:focus, QCheckBox::indicator:hover, QRadioButton::indicator:hover { border-color: %(accent)s; }
    QScrollBar::handle:vertical:disabled { background: transparent; }
    QComboBox::drop-down { border: 0; width: 22px; }
    QComboBox::down-arrow { image: url(%(arrow)s); width: 10px; height: 10px; }
    QScrollBar:vertical { background: transparent; width: 12px; margin: 0; }
    QScrollBar::handle:vertical { background: %(edge)s; border-radius: 4px; min-height: 36px; margin: 2px; }
    QScrollBar::handle:vertical:hover { background: %(soft)s; }
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background: transparent; height: 0; }
    QComboBox QAbstractItemView { background: %(field)s; border: 1px solid %(edge)s; }
    #undo { background: %(tint)s; border-radius: 6px; }
    QFrame[role="line"] { background: %(line)s; max-height: 1px; min-height: 1px; border: 0; }
    """ % dict(c, arrow=(ASSETS / ("arrow-dark.png" if c is DARK else "arrow-light.png")).as_posix(),
                   tick=(ASSETS / ("tick-dark.png" if c is DARK else "tick-light.png")).as_posix()))


def label(text="", role="", wrap=True, select=False):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setWordWrap(wrap)
    if role:
        w.setProperty("role", role)
    if select:
        w.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return w


class Message(QLabel):
    """A line of feedback that takes no room while it is empty."""

    def __init__(self, role="soft"):
        super().__init__()
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)
        self.setProperty("role", role)
        self.hide()

    def setText(self, text):
        super().setText(text)
        self.setVisible(bool(text))


def button(text, slot, role="", tip=""):
    b = QPushButton(text)
    b.setCursor(Qt.PointingHandCursor)
    if role:
        b.setProperty("role", role)
    if tip:
        b.setToolTip(tip)
    b.clicked.connect(lambda *_: slot())
    return b


def line():
    f = QFrame()
    f.setProperty("role", "line")
    return f


def row(*items, gap=8, stretch=True):
    h = QHBoxLayout()
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(gap)
    for i in items:
        if isinstance(i, int):
            h.addSpacing(i)
        elif isinstance(i, tuple):
            h.addWidget(i[0], i[1])
        else:
            h.addWidget(i)
    if stretch:
        h.addStretch(1)
    return h


class NoWheel:
    """Scrolling the page must not change a setting under the pointer."""

    def wheelEvent(self, e):
        e.ignore()


class Combo(NoWheel, QComboBox):
    pass


class Page(QScrollArea):
    """Scroll area that always gives wrapped text the height it needs."""

    def __init__(self, content):
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)        # a stable width, so no reflow
        self.setWidget(content)
        self.timer = QTimer(self, singleShot=True, interval=0)
        self.timer.timeout.connect(self.fit)
        content.installEventFilter(self)
        self.verticalScrollBar().rangeChanged.connect(lambda _, top: self.verticalScrollBar().setEnabled(top > 0))

    def eventFilter(self, obj, e):
        if e.type() == QEvent.LayoutRequest:
            self.timer.start()
        return super().eventFilter(obj, e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit()

    def fit(self):
        w = self.widget()
        w.layout().activate()
        need = w.layout().totalHeightForWidth(self.viewport().width())
        if need != w.minimumHeight():
            w.setMinimumHeight(need)


def page(width=820, centre=False):
    """A scrolling page with a comfortable reading width: (scroll area, layout)."""
    outer, inner = QWidget(), QWidget()
    inner.setMaximumWidth(width)
    inner.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    h = QHBoxLayout(outer)
    h.setContentsMargins(32, 26, 32, 32)
    if centre:
        h.addStretch(1)
    h.addWidget(inner, 1000)
    h.addStretch(1)
    v = QVBoxLayout(inner)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(10)
    return Page(outer), v


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear(item.layout())


def serif(points, bold=False):
    f = QFont()
    f.setFamilies(SERIF)
    f.setPointSizeF(points)
    f.setBold(bold)
    return f


class TitleLabel(QLabel):
    """A wrapping title that opens the paper on click or Enter."""
    opened = Signal()

    def __init__(self, text):
        super().__init__(text)
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)
        self.setFont(serif(13.5, True))
        self.setStyleSheet("font-family: %s; font-size: 13.5pt; font-weight: 600;" % ", ".join(f'"{f}"' for f in SERIF))
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAccessibleName("Open on arXiv: " + text)

    def _mark(self, on):
        c = colours()["accent" if on else "text"]
        self.setStyleSheet(self.styleSheet().split(" color:")[0] + f" color: {c};")

    def enterEvent(self, e):
        self._mark(True)

    def leaveEvent(self, e):
        self._mark(self.hasFocus())

    def focusInEvent(self, e):
        self._mark(True)

    def focusOutEvent(self, e):
        self._mark(False)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.opened.emit()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.opened.emit()
        else:
            super().keyPressEvent(e)


def check(text, on, slot):
    c = QCheckBox(text)
    c.setChecked(bool(on))
    c.toggled.connect(slot)
    return c


class _Signals(QObject):
    progress = Signal(str)
    done = Signal(object)
    failed = Signal(str)


class Job:
    """Runs work(progress) off the interface thread; results come back on the interface thread."""
    alive = set()

    def __init__(self, work, done, failed, progress=lambda s: None):
        self.work, self.sig = work, _Signals()
        self.sig.progress.connect(progress, Qt.QueuedConnection)
        self.sig.done.connect(done, Qt.QueuedConnection)
        self.sig.failed.connect(failed, Qt.QueuedConnection)
        for s in (self.sig.done, self.sig.failed):
            s.connect(self.finished, Qt.QueuedConnection)
        Job.alive.add(self)                        # keeps the signals alive until the thread has ended
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def finished(self, _):
        self.thread.join(5)
        Job.alive.discard(self)

    def run(self):
        from .net import NetError
        from .notify import NotifyError
        from .sources import SourceError
        try:
            result = self.work(self.sig.progress.emit)
        except (NetError, SourceError, NotifyError) as e:
            self.sig.failed.emit(str(e))
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.sig.failed.emit(f"Something went wrong: {type(e).__name__}: {e}")
        else:
            self.sig.done.emit(result)

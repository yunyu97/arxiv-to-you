"""Records the demo video: the real app, driven by a script on a virtual 30 fps clock.

    python demo/record_demo.py demo.mp4            (needs ffmpeg on the PATH, or FFMPEG=path)

The papers and the profile are real, saved in data.json.gz so every recording is the same.
Desktop notification, email and calendar event are drawn by this script from the app's own text.
"""
import gzip
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ["ARXIV_TO_YOU_HOME"] = tempfile.mkdtemp()
os.environ["QT_SCALE_FACTOR"] = "1.5"
if sys.platform.startswith("linux"):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap, QPolygonF,  # noqa: E402
                           QTextDocument)
from PySide6.QtWidgets import QApplication, QCheckBox, QPushButton, QScrollArea, QWidget  # noqa: E402

from arxivtoyou import app as A, arxiv, autostart, notify, widgets  # noqa: E402

W, H, FPS, SCALE = 1280, 720, 30, 1.5
WIN = QRectF(70, 30, 1140, 590)                        # the app window on the canvas
BAR = 34
DATA = json.loads(gzip.decompress((HERE / "data.json.gz").read_bytes()))
MINT, INK, BLUE = QColor("#c9ffe0"), QColor("#17332a"), QColor("#0f4c81")

jobs = []


class HeldJob:
    """Background work waits until the script lets it finish, so timing is exact."""

    def __init__(self, work, done, failed, progress=lambda s: None):
        jobs.append((work, done, progress))
        progress("Reading INSPIRE…" if not jobs[1:] and not win.store.settings["setup_done"] else "Reading new arXiv titles…")


A.Job = HeldJob
autostart.set_enabled = lambda on: None
arxiv.fetch_new = lambda *a, **k: DATA["papers"]
A.sources.load = lambda *a, **k: json.loads(json.dumps(DATA["profile"]))
A.Window.toast = lambda self, title, text: None
A.Window.tick = lambda self: None
notify.has_password = lambda user: True
notify.outlook_installed = lambda: False
widgets.colours = lambda: widgets.LIGHT

qt = QApplication([])
qt.setStyle("Fusion")
face = QFont("Open Sans" if sys.platform.startswith("linux") else "Segoe UI")
qt.setFont(face)
widgets.apply_look(qt)
win = A.Window(A.Store())
win.tray.hide()
win.setAttribute(Qt.WA_DontShowOnScreen)
win.setFixedSize(int(WIN.width()), int(WIN.height()) - BAR)
win.show()

ffmpeg = subprocess.Popen(
    [os.environ.get("FFMPEG", "ffmpeg"), "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgra",
     "-s", f"{int(W * SCALE)}x{int(H * SCALE)}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "fast",
     "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", sys.argv[1]], stdin=subprocess.PIPE)
mouse, ripple, caption, overlay, frames = QPointF(900, 660), 0.0, "", None, 0
shot, fresh = None, 0                                  # last picture of the window; frames left to redraw it


def font(size, bold=False):
    f = QFont(face)
    f.setPixelSize(size)
    f.setWeight(QFont.DemiBold if bold else QFont.Normal)
    return f


def card(p, r, radius=10):
    p.setPen(Qt.NoPen)
    for i in range(8, 0, -1):
        p.setBrush(QColor(10, 50, 35, 7))
        p.drawRoundedRect(r.adjusted(-i, -i + 4, i, i + 4), radius + i, radius + i)
    p.setBrush(QColor("white"))
    p.drawRoundedRect(r, radius, radius)


def frame(show_window=True, redraw=False):
    global frames, ripple, shot, fresh
    if redraw or fresh or shot is None:
        for _ in range(3):
            qt.processEvents()
        shot, fresh = win.grab(), max(fresh - 1, 0)
    img = QImage(int(W * SCALE), int(H * SCALE), QImage.Format_RGB32)
    img.setDevicePixelRatio(SCALE)
    img.fill(MINT)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
    if show_window:
        card(p, WIN)
        path = QPainterPath()
        path.addRoundedRect(WIN, 10, 10)
        p.save()
        p.setClipPath(path)
        p.fillRect(QRectF(WIN.x(), WIN.y(), WIN.width(), BAR), QColor("#e6ecf1"))
        p.drawPixmap(QRectF(WIN.x() + 10, WIN.y() + 8, 18, 18), LOGO, QRectF(LOGO.rect()))
        p.setPen(QColor("#1c2630"))
        p.setFont(font(13))
        p.drawText(QRectF(WIN.x() + 36, WIN.y(), 400, BAR), Qt.AlignVCenter, "arXiv to you")
        p.drawPixmap(QPointF(WIN.x(), WIN.y() + BAR), shot)
        p.restore()
    if overlay:
        overlay(p)
    if caption:
        p.setPen(INK)
        p.setFont(font(25, True))
        p.drawText(QRectF(40, 636, W - 80, 66), Qt.AlignCenter | Qt.TextWordWrap, caption)
    if show_window and mouse.y() < 715:
        if ripple > 0:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(242, 167, 27, int(150 * ripple)))
            p.drawEllipse(mouse, 26 * (1.2 - ripple), 26 * (1.2 - ripple))
            ripple -= 0.09
        p.setPen(QPen(QColor("white"), 1.4))
        p.setBrush(QColor("black"))
        x, y = mouse.x(), mouse.y()
        p.drawPolygon(QPolygonF([QPointF(x + a, y + b) for a, b in (
            (0, 0), (0, 19), (4.6, 14.8), (7.7, 21.8), (10.8, 20.4), (7.8, 13.6), (14, 13.4))]))
    p.end()
    ffmpeg.stdin.write(img.constBits())
    frames += 1


def hold(seconds, **k):
    global fresh
    fresh = 3                                          # let the layout settle, then reuse the picture
    for _ in range(round(seconds * FPS)):
        frame(**k)


def find(kind, text):
    return next(w for w in win.findChildren(kind) if w.isVisible() and w.text().replace("&", "") == text)


def spot(w, x=None):
    pt = w.mapTo(win, QPoint(w.width() // 2 if x is None else x, w.height() // 2))
    return QPointF(WIN.x() + pt.x(), WIN.y() + BAR + pt.y())


def move(target, seconds=0.6):
    global mouse, fresh
    fresh = 2
    start, n = mouse, round(seconds * FPS)
    for i in range(1, n + 1):
        t = i / n
        mouse = start + (target - start) * (t * t * (3 - 2 * t))
        frame()


def click(w, x=None, seconds=0.6):
    global ripple
    move(spot(w, x), seconds)
    hold(0.12)
    ripple = 1.0
    w.click() if hasattr(w, "click") else w.setFocus()
    hold(0.35)


def finish_job():
    work, done, progress = jobs.pop(0)
    done(work(progress))


def area():
    return next(a for a in win.stack.currentWidget().findChildren(QScrollArea) if a.isVisible())


def scroll(to, seconds=0.8):
    bar, n = area().verticalScrollBar(), round(seconds * FPS)
    start = bar.value()
    for i in range(1, n + 1):
        t = i / n
        bar.setValue(round(start + (to - start) * (t * t * (3 - 2 * t))))
        frame(redraw=True)


LOGO = QPixmap(str(HERE.parent / "arxivtoyou/assets/icon.png"))


def title(lines):
    def draw(p):
        card(p, QRectF(505, 120, 270, 270), 28)
        path = QPainterPath()
        path.addRoundedRect(QRectF(505, 120, 270, 270), 28, 28)
        p.save()
        p.setClipPath(path)
        p.drawPixmap(QRectF(505, 120, 270, 270), LOGO, QRectF(LOGO.rect()))
        p.restore()
        p.setPen(INK)
        p.setFont(font(50, True))
        p.drawText(QRectF(0, 420, W, 70), Qt.AlignCenter, "arXiv to you")
        p.setFont(font(25))
        p.drawText(QRectF(140, 495, W - 280, 110), Qt.AlignHCenter | Qt.TextWordWrap, lines)
    return draw


# ---------------------------------------------------------------- the tour
overlay = title("The new arXiv papers you should read,\nbrought to you every morning")
hold(2.6, show_window=False)
overlay = None

caption = "Paste your INSPIRE, Google Scholar, ORCID, arXiv or website link"
hold(0.5)
box = win.setup.findChild(A.SourceBox)
click(box.edit, 120, 0.7)
for ch in ["https://", "inspire", "hep.net", "/authors", "/2069", "319"]:
    box.edit.insert(ch)
    hold(0.16)
hold(0.3)
click(box.ok)
hold(0.7)
finish_job()
caption = "It works out your topics and arXiv categories from your papers"
hold(3.0)
caption = "Choose when and how to be reminded"
page = win.setup.findChild(QScrollArea)
bar = page.verticalScrollBar()
for i in range(20):
    bar.setValue(round(bar.maximum() * (i + 1) / 20))
    frame(redraw=True)
move(spot(find(QCheckBox, "With a desktop notification"), 10), 0.6)
hold(1.2)
click(find(QPushButton, "Find my first papers"))
caption = "It reads every new title and abstract in your categories"
hold(1.6)
finish_job()
mouse = QPointF(mouse)
n_new, n_hit = win.store.settings["last_new"], win.store.count("status='unread'")
caption = f"{n_new} new papers read, {n_hit} picked for you, each with the reason why"
hold(3.4)
caption = "Read the abstract, then open the paper"
click(find(QPushButton, "Abstract"))
hold(2.4)
caption = "Papers stay on your list until you mark them as read"
click(find(QPushButton, "Mark as read"))
hold(1.8)
caption = "Teach it what you like, and what you don’t"
click(find(QPushButton, "More like this"))
hold(1.8)

top = win.store.papers("status='unread'", order="score DESC", limit=3)
slide = 0.0


def toast(p):
    r = QRectF(W - 440 * min(slide, 1.0), 470, 420, 142)
    card(p, r, 8)
    p.drawPixmap(QRectF(r.x() + 16, r.y() + 14, 18, 18), LOGO, QRectF(LOGO.rect()))
    p.setPen(QColor("#55616d"))
    p.setFont(font(13))
    p.drawText(QRectF(r.x() + 42, r.y() + 11, 300, 24), Qt.AlignVCenter, "arXiv to you")
    p.setPen(QColor("#1c2630"))
    p.setFont(font(16, True))
    p.drawText(QRectF(r.x() + 16, r.y() + 42, 390, 24), Qt.AlignVCenter, notify.headline(top, len(top)))
    p.setFont(font(14))
    for i, q in enumerate(top[:2]):
        p.drawText(QRectF(r.x() + 16, r.y() + 70 + 26 * i, 392, 24), Qt.AlignVCenter,
                   p.fontMetrics().elidedText(notify.readable(q["title"]), Qt.ElideRight, 390))


caption = "Every weekday: a desktop notification, and another later if papers are still unread"
overlay = toast
for i in range(10):
    slide = 1 - (1 - (i + 1) / 10) ** 3
    frame()
hold(3.4)
overlay = None

caption = "Get the same list by email, and a reading slot in your calendar"
_, body = notify.digest(top, [])
doc = QTextDocument()
doc.setDefaultFont(font(15))
doc.setHtml(body.rsplit("<p", 1)[0] + "</div>")
doc.setTextWidth(610)
start, end = notify.event_time(win.store.settings, A.dt.datetime(2027, 1, 4, 9, 0))


def mail(p):
    r = QRectF(70, 90, 670, 460)
    card(p, r)
    p.setPen(QColor("#1c2630"))
    p.setFont(font(20, True))
    p.drawText(QRectF(r.x() + 28, r.y() + 20, 600, 30), Qt.AlignVCenter, notify.headline(top, len(top)))
    p.setPen(QColor("#55616d"))
    p.setFont(font(14))
    p.drawText(QRectF(r.x() + 28, r.y() + 52, 600, 24), Qt.AlignVCenter, "From arXiv to you, 9:00")
    p.save()
    p.translate(r.x() + 28, r.y() + 78)
    doc.drawContents(p, QRectF(0, 0, 612, 370))
    p.restore()
    c = QRectF(780, 150, 430, 330)
    card(p, c)
    p.setPen(QColor("#1c2630"))
    p.setFont(font(18, True))
    p.drawText(QRectF(c.x() + 24, c.y() + 16, 380, 30), Qt.AlignVCenter, "Monday")
    for i, hour in enumerate(("9:00", "10:00", "11:00", "12:00")):
        y = c.y() + 66 + i * 64
        p.setPen(QColor("#dde3e9"))
        p.drawLine(QPointF(c.x() + 78, y), QPointF(c.right() - 20, y))
        p.setPen(QColor("#55616d"))
        p.setFont(font(13))
        p.drawText(QRectF(c.x() + 20, y - 12, 50, 24), Qt.AlignRight | Qt.AlignVCenter, hour)
    e = QRectF(c.x() + 82, c.y() + 132, 320, 46)
    p.setPen(Qt.NoPen)
    p.setBrush(BLUE)
    p.drawRoundedRect(e, 6, 6)
    p.setPen(QColor("white"))
    p.setFont(font(15, True))
    p.drawText(e.adjusted(12, 2, 0, -21), Qt.AlignVCenter, notify.event_text(top)[0])
    p.setFont(font(13))
    p.drawText(e.adjusted(12, 21, 0, -3), Qt.AlignVCenter, f"{start:%H:%M} to {end:%H:%M}")


overlay = mail
hold(4.2, show_window=False)
overlay = None
win.undo.hide()

caption = "Fine-tune topics, people to follow and words to avoid"
click(win.nav["research"], seconds=0.5)
hold(0.6)
scroll(280)
hold(2.0)
win.store.settings["email_to"] = ""
caption = "Decide how picky it should be"
click(win.nav["reminders"], seconds=0.5)
hold(2.6)

caption = ""
overlay = title("Free for Windows, macOS and Linux")
hold(2.8, show_window=False)
ffmpeg.stdin.close()
code = ffmpeg.wait()
print(f"{frames / FPS:.1f} s, {n_new} new, {n_hit} picked")
sys.stdout.flush()
os._exit(code)

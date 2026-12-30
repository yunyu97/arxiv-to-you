"""The desktop app: window, tray icon and the daily schedule."""
import datetime as dt
import getpass
import hashlib
import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QLockFile, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QPainter
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFileDialog, QGridLayout, QHBoxLayout, QLineEdit,
                               QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QRadioButton, QStackedWidget,
                               QSystemTrayIcon, QVBoxLayout, QWidget)

from . import APP_NAME, __version__, arxiv, autostart, net, notify, service, sources
from .rank import LEVELS
from .store import Store
from .text import norm, parse_time, readable
from .widgets import (Combo, Job, Message, TitleLabel, apply_look, button, check, clear, label, line, page, row)

ASSETS = Path(__file__).parent / "assets"
PAGE = 40


def match_word(score):
    return "Strong match" if score >= 70 else "Good match" if score >= 52 else "Possible match" if score >= 36 else ""


def nice_date(iso):
    try:
        d = dt.date.fromisoformat(iso[:10])
    except ValueError:
        return ""
    return f"{d.day} {d:%b}" + ("" if d.year == dt.date.today().year else f" {d.year}")


class PaperRow(QWidget):
    def __init__(self, paper, win, view):
        super().__init__()
        self.p, self.win = paper, win
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 16, 0, 12)
        v.setSpacing(6)
        title = TitleLabel(readable(paper["title"]))
        title.opened.connect(lambda: self.open("abs"))
        v.addWidget(title)
        bits = [notify.people(paper), paper["primary"], nice_date(paper["published"]), match_word(paper["score"])]
        v.addWidget(label(f"arXiv:{paper['id']} · " + readable("  ·  ".join(b for b in bits if b)), "soft", select=True))
        reasons = notify.why(paper)
        if reasons:
            tags = QHBoxLayout()
            tags.setSpacing(6)
            used = 0
            for r in reasons:
                text = notify.shorten(r, 58)
                used += len(text) + 4
                if used > 105 and tags.count():
                    break
                t = label(text, "why", wrap=False)
                t.setToolTip(r)
                tags.addWidget(t)
            tags.addStretch(1)
            v.addLayout(tags)
        self.abstract = label(readable(paper["abstract"]), select=True)
        self.abstract.hide()
        v.addWidget(self.abstract)
        self.more = button("Abstract", self.toggle, "link")
        acts = [self.more, button("arXiv page", lambda: self.open("abs"), "link"),
                button("PDF", lambda: self.open("pdf"), "link")]
        if view == "saved":
            acts.append(button("Download PDF", lambda: win.save_pdf(paper), "link", "Put the PDF in your Downloads folder"))
        acts.insert(0, button("Unsave" if paper["saved"] else "Save",
                              lambda: win.act(paper, saved=0 if paper["saved"] else 1), "link",
                              "Take it off your Saved list" if paper["saved"] else "Keep it on your Saved list"))
        if view == "unread":
            acts = [button("Mark as read", lambda: win.act(paper, status="read"))] + acts
        elif view == "read":
            acts = [button("Move back to To read", lambda: win.act(paper, status="unread", told=1))] + acts
        elif paper["status"] in ("other", "no") and view != "saved":
            acts = [button("Add to To read", lambda: win.act(paper, status="unread", told=1))] + acts
        if paper["status"] != "no" and view != "saved":
            acts.append(button("Stop favouring this" if paper["liked"] else "More like this",
                               lambda: win.act(paper, liked=0 if paper["liked"] else 1), "link",
                               "Teach the ranking to look for papers like this one"))
        if paper["status"] in ("unread", "other") and view != "saved":
            acts.append(button("Not for me", lambda: win.act(paper, status="no", liked=0), "link",
                               "Hide it and rank similar papers lower"))
        v.addLayout(row(*acts, gap=4))
        v.addWidget(line())

    def toggle(self):
        self.abstract.setVisible(self.abstract.isHidden())
        self.more.setText("Abstract" if self.abstract.isHidden() else "Hide abstract")

    def open(self, kind):
        QDesktopServices.openUrl(QUrl(f"https://arxiv.org/{kind}/{self.p['id']}"))


class ListPage(QWidget):
    TITLES = {"unread": "To read", "all": "All new papers", "read": "Finished", "saved": "Saved"}

    def __init__(self, win, view):
        super().__init__()
        self.win, self.view, self.shown = win, view, PAGE
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        area, v = page()
        outer.addWidget(area)
        self.area = area
        v.setSpacing(4)
        v.addWidget(label(self.TITLES[view], "h1"))
        self.sub = label("", "soft")
        v.addWidget(self.sub)
        self.find = QLineEdit()
        self.find.setPlaceholderText("Search titles, authors, abstracts and arXiv numbers")
        self.find.setClearButtonEnabled(True)
        self.find.setVisible(view != "unread")
        self.wait = QTimer(self, singleShot=True, interval=250)
        self.wait.timeout.connect(self.refresh)
        self.find.textChanged.connect(lambda *_: self.wait.start())
        v.addSpacing(4)
        v.addWidget(self.find)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(0)
        v.addLayout(self.rows)
        v.addStretch(1)

    def refresh(self):
        s, st = self.win.store, self.win.store.settings
        where, args, order = {
            "unread": ("status='unread'", (), "score DESC, published DESC"),
            "all": ("seen>=?", ((dt.date.today() - dt.timedelta(days=14)).isoformat(),), "score DESC, published DESC"),
            "read": ("status='read'", (), "seen DESC, score DESC"),
            "saved": ("saved=1", (), "published DESC")}[self.view]
        papers = s.papers(where, args, order)
        words = norm(self.find.text()).split()
        if words:
            papers = [p for p in papers if all(
                w in norm(p["title"] + " " + " ".join(p["authors"]) + " " + p["abstract"] + " arXiv:" + p["id"]) for w in words)]
        clear(self.rows)
        for p in papers[:self.shown]:
            self.rows.addWidget(PaperRow(p, self.win, self.view))
        if len(papers) > self.shown:
            self.rows.addSpacing(12)
            self.rows.addLayout(row(button(f"Show more ({len(papers) - self.shown} left)", self.show_more)))
        n = len(papers)
        if self.view == "unread":
            self.sub.setText("Best matches first. Papers stay here, and in your reminders, until you mark them as read."
                             + self.win.reading_time())
            if not n:
                self.rows.addSpacing(24)
                self.rows.addWidget(label("Reading the new papers. This takes a few seconds." if self.win.busy and
                                          not st["last_check"] else "Nothing waiting. The next check is " + self.win.next_check() + "." if
                                          st["last_check"] else "No check has run yet. Press “Check now” to start."))
        elif self.view == "all":
            self.sub.setText(f"{n:,} recent papers in "
                             + ", ".join(s.profile.get("categories", [])) + ", best matches first.")
        elif self.view == "saved":
            self.sub.setText(f"{n} paper{'s' * (n != 1)} you saved. They stay here until you remove them." if n or words else
                             "Press “Save” under any paper to keep it here.")
        else:
            self.sub.setText(f"{n} paper{'s' * (n != 1)} you marked as read.")
        if words and not n:
            self.rows.addSpacing(24)
            self.rows.addWidget(label("No paper matches that search."))

    def show_more(self):
        self.shown += PAGE
        self.refresh()


class SourceBox(QWidget):
    """The link field used both at first start and under My research."""

    def __init__(self, win, done, first=False):
        super().__init__()
        self.win, self.done = win, done
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Paste a link, for example https://inspirehep.net/authors/…")
        self.edit.setAccessibleName("Profile link")
        self.edit.returnPressed.connect(self.go)
        self.ok = button("Continue" if first else "Add", self.go, "main")
        v.addLayout(row((self.edit, 1), self.ok, stretch=False))
        self.msg = label("INSPIRE, Google Scholar, ORCID, an arXiv author page, your own website, or a single arXiv paper.", "soft")
        v.addWidget(self.msg)
        extra = [button("Load a BibTeX file…", self.file, "link")]
        v.addLayout(row(*extra))

    def go(self):
        text = self.edit.text().strip()
        if text:
            self.run(lambda say: sources.load(text, say))

    def file(self):
        name, _ = QFileDialog.getOpenFileName(self, "Load a BibTeX file", "", "BibTeX (*.bib *.txt)")
        if name:
            self.run(lambda say: sources.load_bibtex(name, say))

    def say(self, text, role="soft"):
        self.msg.setProperty("role", role)
        self.msg.style().unpolish(self.msg)
        self.msg.style().polish(self.msg)
        self.msg.setText(text)

    def run(self, work):
        self.setEnabled(False)
        self.say("Reading…")

        def finished(got):
            self.setEnabled(True)
            self.edit.clear()
            n = len(got["papers"])
            self.say(f"Read {n} paper{'s' * (n != 1)}" + (f" by {got['name']}" if got["name"] else "") + ".")
            self.done(got)

        def failed(why):
            self.setEnabled(True)
            self.say(why, "warn")
            self.edit.setFocus()
        Job(work, finished, failed, self.say)


class SetupPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        area, self.v = page(680, centre=True)
        outer.addWidget(area)
        self.step_one()

    def step_one(self):
        clear(self.v)
        self.v.addSpacing(30)
        self.v.addWidget(label("What do you work on?", "h1"))
        self.v.addWidget(label("arXiv to you reads the new arXiv papers every day and reminds you about the ones close "
                               "to your research. Give it a page that lists your papers and it works out your topics."))
        self.v.addSpacing(12)
        self.v.addWidget(SourceBox(self.win, self.step_two, first=True))
        self.v.addSpacing(12)
        self.v.addLayout(row(button("I have no profile page; let me type topics", self.by_hand, "link")))
        self.v.addStretch(1)

    def by_hand(self):
        self.step_two({"kind": "topics", "url": "", "name": "", "email": "", "papers": [], "topics": [],
                       "authors": [], "categories": []})

    def step_two(self, got):
        p, s = self.win.store.profile, self.win.store.settings
        p.clear()
        if got["url"]:
            sources.apply(p, got)
        if got["email"] and not s["email_to"]:
            s["email_to"] = s["smtp_user"] = got["email"]
            self.win.guess_smtp()
        clear(self.v)
        self.v.addSpacing(30)
        self.v.addWidget(label(f"Welcome, {p['name']}" if p.get("name") else "Your topics", "h1"))
        self.v.addWidget(label("These are the topics I'll look for. Remove or add lines freely; you can fine-tune "
                               "wording and importance later." if p.get("topics") else
                               "Write one topic per line, for example “sterile neutrino” or “neutron lifetime”."))
        topics = QPlainTextEdit("\n".join(t["name"] for t in p.get("topics", [])))
        topics.setAccessibleName("Topics, one per line")
        topics.setMinimumHeight(220)
        self.v.addWidget(topics)
        self.v.addWidget(label("arXiv categories to read, separated by commas"))
        cats = QLineEdit(", ".join(p.get("categories", [])))
        cats.setPlaceholderText("hep-ph, hep-ex")
        self.v.addWidget(cats)
        self.v.addSpacing(10)
        self.v.addWidget(label("Remind me", "h2"))
        time = TimeField(s["time"])
        self.v.addLayout(row(label("Every weekday at", wrap=False), time))
        desktop = check("With a desktop notification", True, lambda *_: None)
        email = check("By email", False, lambda *_: None)
        cal = check("With a reading time" if sys.platform == "win32" else "With a reading slot in my calendar", False, lambda *_: None)
        auto = check("Start with the computer, so reminders arrive without opening the app", True, lambda *_: None)
        for w in (desktop, email, cal, auto):
            self.v.addWidget(w)
        warn = Message("warn")
        self.v.addWidget(warn)

        def finish():
            names = [t.strip() for t in topics.toPlainText().splitlines() if t.strip()]
            wanted, bad = read_categories(cats.text())
            if not wanted or bad:
                warn.setText(f"“{bad[0]}” isn't an arXiv category. They look like hep-ph or astro-ph.HE." if bad else
                             "Enter at least one arXiv category, such as hep-ph.")
                return
            if not names and not p.get("papers"):
                warn.setText("Enter at least one topic.")
                return
            old = {t["name"]: t for t in p.get("topics", [])}
            p["removed"] = [norm(n) for n in old if n not in names]
            p["topics"] = [old.get(n) or new_topic(n) for n in names]
            p["categories"] = wanted
            s.update(time=time.value(), desktop=desktop.isChecked(), email=email.isChecked(),
                     calendar=cal.isChecked(), autostart=auto.isChecked(), setup_done=True,
                     last_sync=dt.date.today().isoformat())
            self.win.setup_finished(email.isChecked())
        self.v.addLayout(row(button("Find my first papers", finish, "main"), button("Back", self.step_one, "link")))
        self.v.addStretch(1)


def new_topic(name):
    return {"name": name, "weight": 2, "on": True, "phrases": [name]}


def read_categories(text):
    names = [c.strip() for c in text.replace(";", ",").split(",") if c.strip()]
    return list(dict.fromkeys(c for c in names if arxiv.CAT_RE.match(c))), [c for c in names if not arxiv.CAT_RE.match(c)]


class TimeField(QLineEdit):
    def __init__(self, value, slot=lambda v: None):
        super().__init__(value)
        self.good, self.slot = value, slot
        self.setFixedWidth(76)
        self.setAccessibleName("Time, hours and minutes")
        self.setToolTip("For example 9:00 or 4:30 pm")
        self.editingFinished.connect(self.settle)

    def settle(self):
        new = parse_time(self.text())
        if new and new != self.good:
            self.good = new
            self.slot(new)
        self.setText(self.good)                    # shows what was understood, or puts back the old time

    def value(self):
        self.settle()
        return self.good


def number(value, low, high, slot):
    e = QLineEdit(str(value))
    e.setFixedWidth(70)

    def settle():
        n = min(max(int(e.text()), low), high) if e.text().isdigit() else value
        e.setText(str(n))
        slot(n)
    e.editingFinished.connect(settle)
    return e


class ResearchPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        area, self.v = page()
        outer.addWidget(area)
        self.area = area

    def refresh(self):
        pos = self.area.verticalScrollBar().value()
        clear(self.v)
        p, v = self.win.store.profile, self.v
        v.addWidget(label("My research", "h1"))
        v.addWidget(label("Papers are ranked by your topics, by likeness to your own papers, and by people you follow.", "soft"))
        v.addSpacing(10)
        v.addWidget(label("Profile pages", "h2"))
        for s in p.get("sources", []):
            v.addLayout(row(label(f"{sources.KINDS.get(s['kind'], '')}: {notify.shorten(s['url'], 60)}  ·  "
                                  f"{s['papers']} paper{'s' * (s['papers'] != 1)}", wrap=False),
                            button("Remove", lambda s=s: self.drop_source(s), "link")))
        v.addWidget(SourceBox(self.win, self.add_source))
        v.addSpacing(14)
        v.addWidget(label("Topics", "h2"))
        v.addWidget(label("Separate alternative wordings with commas. “muon collider + neutrino” needs both parts to "
                          "appear. Plurals, hyphens and Greek letters are handled for you.", "soft"))
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setColumnStretch(0, 3)
        g.setColumnStretch(1, 5)
        for i, text in enumerate(("Topic", "Wordings to look for", "Importance")):
            g.addWidget(label(text, "soft", wrap=False), 0, i)
        for i, t in enumerate(p.get("topics", []), 1):
            name, words = QLineEdit(t["name"]), QLineEdit(", ".join(t["phrases"]))
            for w in (name, words):
                w.setCursorPosition(0)
            name.setAccessibleName("Topic name")
            words.setAccessibleName("Wordings for " + t["name"])
            name.editingFinished.connect(lambda t=t, w=name: self.rename(t, w.text()))
            words.editingFinished.connect(lambda t=t, w=words: self.edit(
                t, "phrases", [x.strip() for x in w.text().split(",") if x.strip()] or [t["name"]]))
            imp = Combo()
            imp.addItems(["Off", "Low", "Normal", "High"])
            imp.setCurrentIndex(t["weight"] if t.get("on", True) else 0)
            imp.setAccessibleName("Importance of " + t["name"])
            imp.currentIndexChanged.connect(lambda n, t=t: self.importance(t, n))
            for j, w in enumerate((name, words, imp, button("Remove", lambda t=t: self.drop_topic(t), "link"))):
                g.addWidget(w, i, j)
        v.addLayout(g)
        self.new = QLineEdit()
        self.new.setPlaceholderText("Add a topic")
        self.new.returnPressed.connect(self.add_topic)
        v.addLayout(row((self.new, 1), button("Add topic", self.add_topic), stretch=False))
        v.addSpacing(14)
        v.addWidget(label("arXiv categories", "h2"))
        cats, warn = QLineEdit(", ".join(p.get("categories", []))), Message("warn")

        def set_cats():
            good, bad = read_categories(cats.text())
            problem = f"“{bad[0]}” isn't an arXiv category." if bad else "" if good else "Enter at least one category."
            warn.setText(problem)
            if not problem and good != p.get("categories"):
                p["removed"] = sorted(set(p.get("removed", [])) | (set(p["categories"]) - set(good)))
                p["categories"] = good
                self.changed()
        cats.editingFinished.connect(set_cats)
        v.addWidget(cats)
        v.addWidget(warn)
        v.addSpacing(14)
        for key, title, text in (
                ("authors", "People to follow", "One name per line. A new paper by one of them ranks higher."),
                ("muted", "Words to avoid", "One per line. Papers that mention them drop to the bottom.")):
            v.addWidget(label(title, "h2"))
            v.addWidget(label(text, "soft"))
            items = p.get(key, [])
            box = QPlainTextEdit("\n".join(i["name"] if key == "authors" else i for i in items))
            box.setAccessibleName(title)
            box.setTabChangesFocus(True)
            box.setFixedHeight(130 if key == "authors" else 76)
            box.focusOutEvent = lambda e, box=box, key=key: (QPlainTextEdit.focusOutEvent(box, e), self.set_lines(key, box))
            v.addWidget(box)
            v.addSpacing(14)
        v.addLayout(row(button("Start over with another profile…", self.start_over, "link")))
        v.addStretch(1)
        QTimer.singleShot(0, lambda: self.area.verticalScrollBar().setValue(pos))

    def changed(self, rebuild=False):
        self.win.store.save()
        self.win.rescore_soon()
        if rebuild:
            self.refresh()

    def add_source(self, got):
        sources.apply(self.win.store.profile, got)
        self.changed()
        QTimer.singleShot(1200, self.refresh)

    def drop_source(self, s):
        p = self.win.store.profile
        p["sources"] = [x for x in p["sources"] if x["url"] != s["url"]]
        p["papers"] = [x for x in p["papers"] if x.get("src") != s["url"]]
        self.changed(True)

    def edit(self, t, key, value):
        if t.get(key) != value:
            t[key] = value
            self.changed()

    def rename(self, t, name):
        name = name.strip()
        if name and name != t["name"]:
            if t["phrases"] == [t["name"]]:
                t["phrases"] = [name]
            self.forget(t["name"])
            t["name"] = name
            self.changed()

    def importance(self, t, n):
        t["on"] = n > 0
        if n:
            t["weight"] = n
        self.changed()

    def forget(self, name):
        p = self.win.store.profile
        p["removed"] = sorted(set(p.get("removed", [])) | {norm(name)})

    def drop_topic(self, t):
        self.forget(t["name"])
        self.win.store.profile["topics"].remove(t)
        self.changed(True)

    def add_topic(self):
        name = self.new.text().strip()
        if name:
            self.win.store.profile.setdefault("topics", []).append(new_topic(name))
            self.changed(True)
            self.new.setFocus()

    def set_lines(self, key, box):
        p = self.win.store.profile
        names = list(dict.fromkeys(x.strip() for x in box.toPlainText().splitlines() if x.strip()))
        old = [i["name"] if key == "authors" else i for i in p.get(key, [])]
        if names != old:
            for n in set(old) - set(names):
                self.forget(n)
            p[key] = [{"name": n, "on": True} for n in names] if key == "authors" else names
            self.changed()

    def start_over(self):
        if QMessageBox.question(self, APP_NAME, "Replace your topics, people and profile pages with a new profile? "
                                "Your reading list stays.") == QMessageBox.Yes:
            self.win.start_setup()


class RemindersPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        area, self.v = page(720)
        outer.addWidget(area)

    def set(self, key, value):
        self.win.store.settings[key] = value
        self.win.store.save()

    def refresh(self):
        clear(self.v)
        s, v = self.win.store.settings, self.v

        def section(text):
            v.addSpacing(14)
            v.addWidget(label(text, "h2"))
        v.addWidget(label("Reminders", "h1"))
        section("Daily check")
        v.addLayout(row(label("Check arXiv at", wrap=False), TimeField(s["time"], lambda t: self.set("time", t))))
        v.addWidget(check("Also check at weekends", s["weekends"], lambda on: self.set("weekends", on)))
        v.addWidget(check("Start with the computer", s["autostart"], self.autostart))
        v.addWidget(label("If the computer is off at that time, the check runs as soon as it is on again.", "soft"))
        section("How picky to be")
        group = QButtonGroup(self.v.parentWidget())
        for key, text in (("strict", "Only strong matches"), ("balanced", "Balanced"),
                          ("broad", "Broad: include loosely related papers")):
            n = self.win.store.count("seen>=? AND score>=? AND status!='no'",
                                     ((dt.date.today() - dt.timedelta(days=14)).isoformat(), LEVELS[key]))
            b = QRadioButton(f"{text}  ({n} of the recent papers)" if s["last_check"] else text)
            b.setChecked(s["level"] == key)
            b.toggled.connect(lambda on, key=key: on and (self.set("level", key), self.win.rescore_soon()))
            group.addButton(b)
            v.addWidget(b)
        section("Desktop notification")
        v.addWidget(check("Notify me about new papers", s["desktop"], lambda on: self.set("desktop", on)))
        v.addLayout(row(check("Remind me again if papers are still unread at", s["nudge"], lambda on: self.set("nudge", on)),
                        TimeField(s["nudge_time"], lambda t: self.set("nudge_time", t))))
        v.addLayout(row(button("Send a test notification", lambda: self.win.toast("This is a test", "Reminders will look like this."))))
        section("Email")
        v.addWidget(check("Email me new papers", s["email"], lambda on: (self.set("email", on), self.refresh())))
        if s["email"]:
            self.email_form()
        section("Reading time")
        v.addWidget(check("Set aside time on days with new papers", s["calendar"],
                          lambda on: (self.set("calendar", on), self.refresh())))
        if s["calendar"]:
            self.calendar_form()
        v.addStretch(1)

    def email_form(self):
        s, v = self.win.store.settings, self.v
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setColumnMinimumWidth(0, 130)
        user, to, host = QLineEdit(s["smtp_user"]), QLineEdit(s["email_to"]), QLineEdit(s["smtp_host"])
        pw = QLineEdit()
        pw.setEchoMode(QLineEdit.Password)
        pw.setPlaceholderText("Saved" if notify.has_password(s["smtp_user"]) else "App password")
        port = number(s["smtp_port"], 1, 65535, lambda n: self.set("smtp_port", n))
        sec = Combo()
        sec.addItem("SSL", "ssl")
        sec.addItem("STARTTLS", "starttls")
        sec.setCurrentIndex(0 if s["smtp_security"] == "ssl" else 1)
        state = Message()

        def save_user():
            new = user.text().strip()
            if new != s["smtp_user"]:
                self.set("smtp_user", new)
                if self.win.guess_smtp():
                    host.setText(s["smtp_host"])
                    port.setText(str(s["smtp_port"]))
                    sec.setCurrentIndex(0 if s["smtp_security"] == "ssl" else 1)
                pw.setPlaceholderText("Saved" if notify.has_password(new) else "App password")

        def save_password():
            if pw.text():
                try:
                    notify.set_password(s["smtp_user"], pw.text().strip())
                    pw.clear()
                    pw.setPlaceholderText("Saved")
                except notify.NotifyError as e:
                    state.setText(str(e))
        user.editingFinished.connect(save_user)
        to.editingFinished.connect(lambda: self.set("email_to", to.text().strip()))
        host.editingFinished.connect(lambda: self.set("smtp_host", host.text().strip()))
        sec.currentIndexChanged.connect(lambda *_: self.set("smtp_security", sec.currentData()))
        pw.editingFinished.connect(save_password)

        def test():
            save_user()
            save_password()
            state.setText("Sending…")
            text, body = notify.digest([], [])
            Job(lambda say: notify.send_email(dict(s), "arXiv to you test", "Email reminders work.\n\n" + text,
                                              "<p>Email reminders work.</p>" + body),
                lambda _: state.setText(f"Sent to {s['email_to'] or s['smtp_user']}."), state.setText)
        for i, (name, w) in enumerate((("Send from", user), ("App password", pw), ("Send to", to), ("Mail server", host))):
            g.addWidget(label(name, wrap=False), i, 0)
            g.addWidget(w, i, 1)
            w.setAccessibleName(name)
        v.addLayout(g)
        v.addLayout(row(140, label("Port", wrap=False), port, label("Security", wrap=False), sec))
        v.addWidget(label("Use an app password, not your normal one. For Gmail and other Google accounts, create it at "
                          "myaccount.google.com/apppasswords. It is kept in this computer's password store.", "soft"))
        v.addLayout(row(button("Send a test email", test), button("Open Google app passwords", lambda: QDesktopServices.openUrl(
            QUrl("https://myaccount.google.com/apppasswords")), "link")))
        v.addWidget(state)

    def calendar_form(self):
        s, v = self.win.store.settings, self.v
        via = Combo()
        if sys.platform != "darwin":
            via.addItem("Remind me from this app, no calendar needed", "here")
        if notify.outlook_installed():
            via.addItem("Add straight to Outlook (classic)", "outlook")
        if sys.platform != "win32":                    # there, .ics files only ever open Outlook
            via.addItem("Add straight to Apple Calendar" if sys.platform == "darwin" else
                        "Open the event in my calendar app, ready to save", "app")
        via.addItem("Invitation by email (Google Calendar, Outlook.com…)", "email")
        via.setCurrentIndex(max(0, via.findData(s["calendar_via"])))
        self.set("calendar_via", via.currentData())
        mins = number(s["calendar_minutes"], 5, 240, lambda n: self.set("calendar_minutes", n))
        note = Message()

        def explain():
            self.set("calendar_via", via.currentData())
            note.setText("The invitation travels with the email, so set up Email above too."
                         if via.currentData() == "email" and not s["email"] else "")
        via.currentIndexChanged.connect(lambda *_: explain())
        v.addLayout(row(via))
        v.addLayout(row(label("Read at", wrap=False), TimeField(s["calendar_time"], lambda t: self.set("calendar_time", t)),
                        label("for", wrap=False), mins, label("minutes", wrap=False)))
        v.addWidget(note)
        explain()

        def test():
            papers = self.win.store.papers("status='unread'", order="score DESC", limit=3)
            if s["calendar_via"] == "email":
                note.setText("Use “Send a test email” above to check this one.")
            elif not papers:
                note.setText("There are no papers waiting to try this with.")
            else:
                self.win.calendar(papers, note.setText)
        v.addLayout(row(button("Try it with the papers waiting now", test)))

    def autostart(self, on):
        self.set("autostart", on)
        self.win.apply_autostart()


class Window(QMainWindow):
    def __init__(self, store):
        super().__init__()
        self.store, self.busy, self.retry_at, self.quitting = store, False, None, False
        self.mail_at, self.again, self.problem = None, False, ""
        self.icon = QIcon(str(ASSETS / "icon.png"))
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(self.icon)
        self.resize(1080, 760)
        self.setMinimumSize(900, 520)
        self.tray = QSystemTrayIcon(self.icon, self)
        menu = QMenu()
        for text, slot in (("Open arXiv to you", self.reveal), ("Check now", lambda: self.check()),
                           ("Quit", self.quit)):
            a = QAction(text, menu)
            a.triggered.connect(lambda *_, slot=slot: slot())
            menu.addAction(a)
        self.menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda why: why != QSystemTrayIcon.Context and self.reveal())
        self.tray.messageClicked.connect(self.reveal_list)
        self.tray.show()
        self.root = QStackedWidget()
        self.setCentralWidget(self.root)
        self.build_main()
        self.later = QTimer(self, singleShot=True, interval=900)
        self.later.timeout.connect(self.rescore)
        self.clock = QTimer(self, interval=30_000)
        self.clock.timeout.connect(self.tick)
        self.clock.start()
        QApplication.styleHints().colorSchemeChanged.connect(lambda *_: (apply_look(QApplication.instance()), self.show_page()))
        if store.settings["setup_done"]:
            self.root.setCurrentWidget(self.main)
            self.go("unread")
            if getattr(sys, "frozen", False):      # after an update or a move, start this copy with the computer
                self.apply_autostart()
            QTimer.singleShot(1500, self.tick)
        else:
            self.start_setup()

    # ------------------------------------------------------------ layout
    def build_main(self):
        self.main = QWidget()
        h = QHBoxLayout(self.main)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        rail = QWidget(objectName="rail")
        rail.setAttribute(Qt.WA_StyledBackground)
        rail.setFixedWidth(216)
        r = QVBoxLayout(rail)
        r.setContentsMargins(12, 22, 12, 16)
        r.setSpacing(3)
        self.pages, self.nav = {}, {}
        self.stack = QStackedWidget()
        group = QButtonGroup(self)
        for key, text, w in (("unread", "To read", ListPage(self, "unread")), ("all", "All new papers", ListPage(self, "all")),
                             ("saved", "Saved", ListPage(self, "saved")),
                             ("read", "Finished", ListPage(self, "read")), ("research", "My research", ResearchPage(self)),
                             ("reminders", "Reminders", RemindersPage(self))):
            b = button(text, lambda key=key: self.go(key), "nav")
            b.setCheckable(True)
            group.addButton(b)
            if key == "research":
                r.addSpacing(16)
            r.addWidget(b)
            self.pages[key], self.nav[key] = w, b
            self.stack.addWidget(w)
        r.addStretch(1)
        self.status = label("", "soft")
        self.status.setStyleSheet("font-size: 9.5pt;")
        r.addWidget(self.status)
        r.addSpacing(6)
        self.check_btn = button("Check now", lambda: self.check())
        r.addWidget(self.check_btn)
        h.addWidget(rail)
        side = QVBoxLayout()
        side.setSpacing(0)
        side.addWidget(self.stack, 1)
        self.undo = QWidget(objectName="undo")
        self.undo.setAttribute(Qt.WA_StyledBackground)
        u = QHBoxLayout(self.undo)
        u.setContentsMargins(14, 6, 8, 6)
        self.undo_text = label("", wrap=False)
        u.addWidget(self.undo_text)
        u.addStretch(1)
        u.addWidget(button("Undo", self.do_undo, "link"))
        self.undo.hide()
        self.undo_timer = QTimer(self, singleShot=True, interval=9000)
        self.undo_timer.timeout.connect(self.undo.hide)
        wrap = QHBoxLayout()
        wrap.setContentsMargins(32, 0, 32, 12)
        wrap.addWidget(self.undo)
        side.addLayout(wrap)
        h.addLayout(side, 1)
        self.root.addWidget(self.main)

    def go(self, key):
        self.nav[key].setChecked(True)
        self.stack.setCurrentWidget(self.pages[key])
        self.show_page()

    def show_page(self):
        if self.root.currentWidget() is self.main:
            self.stack.currentWidget().refresh()
        self.update_status()

    def update_status(self, text=None):
        n = self.store.count("status='unread'")
        self.nav["unread"].setText(f"To read ({n})" if n else "To read")
        self.tray.setToolTip(f"{APP_NAME}: {n} to read" if n else APP_NAME)
        pix = self.icon.pixmap(64, 64)
        if n:
            q = QPainter(pix)
            q.setRenderHint(QPainter.Antialiasing)
            q.setPen(QColor("white"))
            q.setBrush(QColor("#d92d20"))
            q.drawEllipse(36, 1, 26, 26)
            q.end()
        self.tray.setIcon(QIcon(pix) if n else self.icon)
        if text is None:
            s = self.store.settings
            if self.problem:
                text = self.problem
            elif s["last_check"]:
                t = dt.datetime.fromisoformat(s["last_check"]).astimezone()
                day = "today" if t.date() == dt.date.today() else nice_date(t.date().isoformat())
                text = f"Last check {day} at {t:%H:%M}. {s['last_new']:,} new titles read."
            else:
                text = ""
        self.status.setText(text)

    def next_check(self):
        s, now = self.store.settings, dt.datetime.now()
        day = now.date()
        if s["last_done"] == day.isoformat():
            day += dt.timedelta(days=1)
        while day.weekday() >= 5 and not s["weekends"]:
            day += dt.timedelta(days=1)
        gap = (day - now.date()).days
        return {0: "today", 1: "tomorrow"}.get(gap, f"on {day:%A}") + f" at {s['time']}"

    def reveal(self):
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()

    def reveal_list(self):
        self.reveal()
        if self.store.settings["setup_done"]:
            self.go("unread")

    # ------------------------------------------------------------ setup
    def start_setup(self):
        self.setup = SetupPage(self)
        self.root.addWidget(self.setup)
        self.root.setCurrentWidget(self.setup)

    def setup_finished(self, needs_email):
        self.store.save()
        self.apply_autostart()
        self.root.setCurrentWidget(self.main)
        self.root.removeWidget(self.setup)
        self.check(first=True)
        self.go("reminders" if needs_email else "unread")

    def guess_smtp(self):
        s = self.store.settings
        known = notify.smtp_for(s["smtp_user"])
        if known:
            s["smtp_host"], s["smtp_port"], s["smtp_security"] = known
            self.store.save()
        return bool(known)

    def apply_autostart(self):
        try:
            autostart.set_enabled(self.store.settings["autostart"])
        except OSError as e:
            self.problem = f"Couldn't change the start-up setting: {e}"
            self.update_status()

    # ------------------------------------------------------------ papers
    def act(self, paper, **values):
        self.undo_state = (paper["id"], {k: paper[k] for k in values})
        self.store.set(paper["id"], **values)
        said = ("Saved." if values["saved"] else "Removed from Saved.") if "saved" in values else {"read": "Marked as read.", "no": "Hidden. Similar papers will rank lower.",
                "unread": "Added to To read."}.get(values.get("status")) or (
            "Papers like this will rank higher." if values.get("liked") else "No longer favoured.")
        self.undo_text.setText(said)
        self.undo.show()
        self.undo_timer.start()
        self.show_page()
        if "liked" in values or values.get("status") == "no":
            self.rescore_soon()

    def save_pdf(self, paper):
        folder = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
        self.update_status("Downloading the PDF…")
        Job(lambda _: net.save_pdf(paper["id"], readable(paper["title"]), folder),
            lambda f: self.update_status(f"PDF saved in your {f.parent.name} folder."), self.update_status)

    def do_undo(self):
        pid, values = self.undo_state
        self.store.set(pid, **values)
        self.undo.hide()
        self.show_page()
        if "liked" in values:
            self.rescore_soon()

    def rescore_soon(self):
        self.later.start()

    def rescore(self):
        if self.busy:
            self.again = True
            return
        self.busy = True

        def finish(_):
            self.busy = False
            if isinstance(self.stack.currentWidget(), ListPage):
                self.show_page()
            else:
                self.update_status()
            if self.again:
                self.again = False
                self.rescore_soon()
        Job(lambda say: service.rescore(self.store), finish, finish)

    # ------------------------------------------------------------ the daily check
    def tick(self):
        now = dt.datetime.now()
        if service.due(self.store, now) and not self.busy and (not self.retry_at or now >= self.retry_at):
            self.check()
        elif service.nudge_due(self.store, now):
            self.store.settings["last_nudge"] = now.date().isoformat()
            self.store.save()
            top = self.store.papers("status='unread'", order="score DESC", limit=1)[0]
            self.toast(notify.headline([], self.store.count("status='unread'")), readable(top["title"]))
        papers = service.take_slot(self.store, now)
        if papers:
            n = len(papers)
            self.toast(f"Time to read {n} arXiv paper{'s' * (n != 1)}",
                       "\n".join(notify.shorten(readable(p["title"]), 90) for p in papers[:2]))
            if self.stack.currentWidget() is self.pages["unread"]:
                self.show_page()
        if self.store.settings["outbox"] and (not self.mail_at or now >= self.mail_at):
            self.send_mail()

    def check(self, first=False):
        if self.busy or not self.store.settings["setup_done"]:
            return
        self.busy = True
        self.check_btn.setEnabled(False)

        def work(say):
            self.sync(say)
            return service.check(self.store, say)

        def done(new):
            self.busy, self.retry_at, self.problem = False, None, ""
            self.check_btn.setEnabled(True)
            self.store.settings["last_done"] = dt.date.today().isoformat()
            self.store.save()
            self.deliver(new, first)
            self.show_page()
            if self.again:
                self.again = False
                self.rescore_soon()

        def failed(why):
            self.busy = False
            self.retry_at = dt.datetime.now() + dt.timedelta(minutes=15)
            self.check_btn.setEnabled(True)
            self.problem = why.rstrip(".") + ". I'll try again in 15 minutes."
            self.update_status()
        Job(work, done, failed, self.update_status)

    def sync(self, say):
        """Once a week, look at the profile pages again for new publications."""
        s, today = self.store.settings, dt.date.today()
        if s["last_sync"] and (today - dt.date.fromisoformat(s["last_sync"])).days < 7:
            return
        for src in list(self.store.profile.get("sources", [])):
            if src["kind"] != "bibtex":
                try:
                    sources.apply(self.store.profile, sources.load(src["url"], say))
                except Exception:
                    continue                       # the profile already here still works
        s["last_sync"] = today.isoformat()

    def deliver(self, new, first=False):
        s, waiting = self.store.settings, self.store.count("status='unread'")
        if waiting and s["desktop"]:
            top = new or self.store.papers("status='unread'", order="score DESC", limit=2)
            self.toast(notify.headline(new, waiting), "\n".join(notify.shorten(readable(p["title"]), 90) for p in top[:2]))
        self.store.told([p["id"] for p in new])
        if not new or first:
            return
        if s["calendar"] and s["calendar_via"] != "email":
            self.calendar(new)
        if s["email"]:
            s["outbox"] = list(dict.fromkeys(s["outbox"] + [p["id"] for p in new]))
            self.store.save()
            self.send_mail()

    def reading_time(self):
        slot = self.store.settings["slot"]
        if not slot or not service.slot_papers(self.store):
            return ""
        start = dt.datetime.fromisoformat(slot["start"])
        day = {0: "today", 1: "tomorrow"}.get((start.date() - dt.date.today()).days, nice_date(slot["start"]))
        return f"\nReading time: {day} at {start:%H:%M}, {slot['minutes']} minutes."

    def calendar(self, papers, say=None):
        s = dict(self.store.settings)
        if s["calendar_via"] == "here":
            start = service.set_slot(self.store, papers)
            if say:
                say(f"Reading time set for {start:%H:%M}. You'll get a notification then.")
            return

        def open_file(f):
            return QDesktopServices.openUrl(QUrl.fromLocalFile(str(f)))

        def failed(why):
            self.problem = why
            self.update_status()
            if say:
                say(why)
        Job(lambda _: notify.add_event(s, papers, self.store.dir, open_file),
            lambda _: say and say("Sent to your calendar."), failed)

    def send_mail(self):
        s = self.store.settings
        if not s["email"]:
            s["outbox"] = []
            self.store.save()
            return
        ids = list(s["outbox"])
        self.mail_at = dt.datetime.now() + dt.timedelta(minutes=30)
        unread = self.store.papers("status='unread'", order="score DESC")
        new, older = [p for p in unread if p["id"] in ids], [p for p in unread if p["id"] not in ids]
        if not new:
            s["outbox"] = []
            self.store.save()
            return
        invite = None
        if s["calendar"] and s["calendar_via"] == "email":
            invite = notify.ics(new, *notify.event_time(s), s["smtp_user"], s["email_to"] or s["smtp_user"])
        text, body = notify.digest(new, older[:10])
        subject = notify.headline(new, len(unread))

        def sent(_):
            s["outbox"] = [i for i in s["outbox"] if i not in ids]
            self.store.save()

        def failed(why):
            self.problem = why
            self.update_status()
        Job(lambda _: notify.send_email(dict(s), subject, text, body, invite), sent, failed)

    def toast(self, title, text):
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.showMessage(title, text, self.icon, 15000)
        elif sys.platform.startswith("linux"):
            try:
                subprocess.Popen(["notify-send", "-a", APP_NAME, "--", title, text])
            except OSError:
                pass

    # ------------------------------------------------------------ closing
    def closeEvent(self, e):
        if self.quitting or not self.store.settings["setup_done"]:
            QApplication.quit()
            return
        e.ignore()
        self.hide()
        if not self.store.settings.get("told_tray"):
            self.store.settings["told_tray"] = True
            self.store.save()
            self.toast("Still running", "arXiv to you stays by the clock to remind you. Right-click its icon to quit.")

    def quit(self):
        self.quitting = True
        self.tray.hide()
        QApplication.quit()


def self_test(store):
    """Used by the build: proves the packaged app can rank, draw its pages and use its libraries."""
    import keyring
    print("password store:", type(keyring.get_keyring()).__module__)
    assert sys.platform != "win32" or "Windows" in type(keyring.get_keyring()).__module__
    papers = [{"id": f"2601.0000{i}", "title": t, "abstract": a, "authors": ["A. Person"], "categories": ["hep-ph"],
               "primary": "hep-ph", "published": "2026-01-01T00:00:00"} for i, (t, a) in enumerate((
                   (r"Search for heavy neutral leptons in $\nu_\tau$ beams", "We search for sterile neutrinos."),
                   ("Jets at the LHC", "Quantum chromodynamics.")))]
    preset = sources.preset_for("https://yunyu97.github.io/")
    store.profile.update(name=preset["name"], topics=preset["topics"], categories=preset["categories"], papers=[])
    store.settings["setup_done"], store.settings["last_done"] = True, dt.date.today().isoformat()
    store.settings["autostart"] = False
    store.add(papers)
    service.rescore(store)
    w = Window(store)
    for key in w.pages:
        w.go(key)
        assert not w.grab().isNull()
    unread = store.papers("status='unread'")
    assert [p["id"] for p in unread] == ["2601.00000"], unread
    print("self-test ok")
    return 0


def main():
    args = sys.argv[1:]
    if sys.platform == "win32" and getattr(sys, "frozen", False) and sys.stdout is None:
        sys.stdout = sys.stderr = open(os.devnull, "w")
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    app.setQuitOnLastWindowClosed(False)
    apply_look(app)
    store = Store()
    if "--self-test" in args:
        return self_test(store)
    # one copy at a time: a second start just shows the first one's window
    who = hashlib.sha256(f"{getpass.getuser()}|{store.dir}".encode()).hexdigest()[:16]
    lock = QLockFile(str(store.dir / "app.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(200):
        sock = QLocalSocket()
        sock.connectToServer("arxiv-to-you-" + who)
        sock.waitForConnected(1500)
        return 0
    server = QLocalServer()
    QLocalServer.removeServer("arxiv-to-you-" + who)
    server.listen("arxiv-to-you-" + who)
    win = Window(store)
    server.newConnection.connect(lambda: (server.nextPendingConnection().deleteLater(), win.reveal()))
    if "--background" not in args or not store.settings["setup_done"]:
        win.show()
    return app.exec()

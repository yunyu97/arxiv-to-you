"""Local data: profile and settings (JSON) and papers (SQLite), in the user's app-data folder."""
import copy
import datetime as dt
import json
import os
import sqlite3
import sys
import threading
from pathlib import Path

DEFAULTS = {
    "time": "09:00", "weekends": False, "level": "balanced", "autostart": True, "setup_done": False,
    "desktop": True, "nudge": True, "nudge_time": "16:00",
    "email": False, "email_to": "", "smtp_user": "", "smtp_host": "", "smtp_port": 465, "smtp_security": "ssl",
    "calendar": False, "calendar_via": "app" if sys.platform == "darwin" else "here", "calendar_time": "10:00", "calendar_minutes": 30,
    "last_check": "", "last_done": "", "last_nudge": "", "last_sync": "", "last_new": 0, "outbox": [],
    "slot": {},                    # the reading time this app keeps itself: start, minutes, ids
}


def home():
    if os.environ.get("ARXIV_TO_YOU_HOME"):
        p = Path(os.environ["ARXIV_TO_YOU_HOME"])
    elif sys.platform == "win32":
        p = Path(os.environ.get("APPDATA") or Path.home()) / "arXiv to you"
    elif sys.platform == "darwin":
        p = Path.home() / "Library/Application Support/arXiv to you"
    else:
        p = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "arxiv-to-you"
    p.mkdir(parents=True, exist_ok=True)
    return p


class Store:
    """status: other (below the bar), unread (to read), read, no (not relevant)."""

    def __init__(self, folder=None):
        self.dir = Path(folder) if folder else home()
        self.file = self.dir / "settings.json"
        self.lock = threading.RLock()
        data = {}
        for f in (self.file, self.file.with_suffix(".bak")):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                break
            except (OSError, ValueError):
                continue
        self.settings = {**copy.deepcopy(DEFAULTS), **data.get("settings", {})}
        if sys.platform == "win32" and self.settings["calendar_via"] == "app":
            self.settings["calendar_via"] = "here"     # 1.0.0 opened an .ics file, which on Windows means Outlook
        self.profile = data.get("profile", {})
        self.db = sqlite3.connect(self.dir / "papers.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS papers(
            id TEXT PRIMARY KEY, title TEXT, abstract TEXT, authors TEXT, categories TEXT, main TEXT,
            published TEXT, seen TEXT, score INTEGER DEFAULT 0, reasons TEXT DEFAULT '[]',
            status TEXT DEFAULT 'other', liked INTEGER DEFAULT 0, told INTEGER DEFAULT 0,
            saved INTEGER DEFAULT 0)""")
        if "saved" not in [c[1] for c in self.db.execute("PRAGMA table_info(papers)")]:      # made by 1.0
            self.db.execute("ALTER TABLE papers ADD COLUMN saved INTEGER DEFAULT 0")
        self.db.commit()

    def save(self):
        with self.lock:
            text = json.dumps({"settings": self.settings, "profile": self.profile}, ensure_ascii=False, indent=1)
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            if self.file.exists():
                os.replace(self.file, self.file.with_suffix(".bak"))
            os.replace(tmp, self.file)

    @staticmethod
    def _paper(r):
        p = dict(r)
        p["primary"] = p.pop("main")
        for k in ("authors", "categories", "reasons"):
            p[k] = json.loads(p[k])
        return p

    def add(self, papers, today=None):
        """Insert papers not seen before; returns how many were new."""
        today = today or dt.date.today().isoformat()
        with self.lock, self.db:
            before = self.db.total_changes
            self.db.executemany(
                "INSERT OR IGNORE INTO papers(id,title,abstract,authors,categories,main,published,seen) "
                "VALUES(?,?,?,?,?,?,?,?)",
                [(p["id"], p["title"], p["abstract"], json.dumps(p["authors"]), json.dumps(p["categories"]),
                  p["primary"], p["published"], today) for p in papers])
            return self.db.total_changes - before

    def papers(self, where="1", args=(), order="published DESC", limit=100000):
        with self.lock:
            rows = self.db.execute(f"SELECT * FROM papers WHERE {where} ORDER BY {order} LIMIT ?",
                                   (*args, limit)).fetchall()
        return [self._paper(r) for r in rows]

    def count(self, where, args=()):
        with self.lock:
            return self.db.execute(f"SELECT COUNT(*) FROM papers WHERE {where}", args).fetchone()[0]

    def set(self, pid, **values):
        with self.lock, self.db:
            self.db.execute(f"UPDATE papers SET {','.join(k + '=?' for k in values)} WHERE id=?",
                            (*values.values(), pid))

    def write_scores(self, rows):
        with self.lock, self.db:
            self.db.executemany("UPDATE papers SET score=?, reasons=?, "
                # leave alone anything the person dealt with while the ranking was running
                "status=CASE WHEN status IN ('other','unread') THEN ? ELSE status END WHERE id=?", rows)

    def told(self, ids):
        with self.lock, self.db:
            self.db.executemany("UPDATE papers SET told=1 WHERE id=?", [(i,) for i in ids])

    def tidy(self, days=45):
        """Forget papers that never mattered; keep everything flagged, read, liked or saved."""
        old = (dt.date.today() - dt.timedelta(days=days)).isoformat()
        with self.lock, self.db:
            self.db.execute("DELETE FROM papers WHERE status='other' AND liked=0 AND saved=0 AND seen<?", (old,))

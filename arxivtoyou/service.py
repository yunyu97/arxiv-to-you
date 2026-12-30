"""The daily check: fetch new papers, rank them, decide what deserves a reminder."""
import datetime as dt
import json

from . import arxiv, notify
from .rank import LEVELS, Ranker


def rescore(store, days=21):
    """Rank recent papers again, after new papers, feedback or profile changes."""
    since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    recent = store.papers("seen>=? OR liked=1 OR status='no'", (since,))
    ranker = Ranker(store.profile, recent, [p for p in recent if p["liked"]],
                    [p for p in recent if p["status"] == "no"])
    bar, rows = LEVELS[store.settings["level"]], []
    for p in recent:
        score, why = ranker.score(p)
        status = p["status"]
        if status in ("other", "unread"):
            # something you were already reminded about stays until you deal with it
            status = "unread" if score >= bar or p["told"] else "other"
        rows.append((score, json.dumps(why, ensure_ascii=False), status, p["id"]))
    store.write_scores(rows)


def check(store, progress=lambda s: None):
    """Fetch and rank. Returns the papers to announce now (new, above the bar)."""
    s, now = store.settings, dt.datetime.now(dt.timezone.utc)
    days = 7.0
    if s["last_check"]:
        gap = (now - dt.datetime.fromisoformat(s["last_check"])).total_seconds() / 86400
        days = min(max(gap, 0) + 7, 45)            # overlap: arXiv announces days after submission
    progress("Reading new arXiv titles…")
    found = arxiv.fetch_new(store.profile.get("categories", []), days, now, progress)
    new = store.add(found)
    progress("Picking out the ones for you…")
    rescore(store)
    store.tidy()
    s["last_check"], s["last_new"] = now.isoformat(), new
    store.save()
    return store.papers("status='unread' AND told=0", order="score DESC")


def due(store, now=None):
    """Is today's check still to be done?"""
    s, now = store.settings, now or dt.datetime.now()
    if not s["setup_done"] or s["last_done"] == now.date().isoformat():
        return False
    if now.weekday() >= 5 and not s["weekends"]:
        return False
    return now.strftime("%H:%M") >= s["time"]


def set_slot(store, papers, now=None):
    """Keep a reading time in the app itself. Papers from a slot still ahead are carried over."""
    s = store.settings
    start, _ = notify.event_time(s, now)
    ids = list(dict.fromkeys(s["slot"].get("ids", []) + [p["id"] for p in papers]))
    s["slot"] = {"start": start.isoformat(), "minutes": int(s["calendar_minutes"]), "ids": ids}
    store.save()
    return start


def slot_papers(store):
    ids = store.settings["slot"].get("ids", [])
    return [p for p in store.papers("status='unread'", order="score DESC") if p["id"] in ids] if ids else []


def take_slot(store, now=None):
    """The unread papers of a reading time that has come, once. A slot missed by half a day is dropped."""
    now, slot = now or dt.datetime.now(), store.settings["slot"]
    if not slot or now < dt.datetime.fromisoformat(slot["start"]):
        return []
    late = now - dt.datetime.fromisoformat(slot["start"]) > dt.timedelta(hours=12)
    papers = [] if late else slot_papers(store)
    store.settings["slot"] = {}
    store.save()
    return papers


def nudge_due(store, now=None):
    """Second reminder of the day, only while papers are still waiting."""
    s, now = store.settings, now or dt.datetime.now()
    today = now.date().isoformat()
    return (s["setup_done"] and s["nudge"] and s["desktop"] and s["last_nudge"] != today
            and s["last_done"] == today and now.strftime("%H:%M") >= s["nudge_time"]
            and store.count("status='unread'") > 0)

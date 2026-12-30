"""Offline tests: matching, ranking, importers, storage, schedule and reminders."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from arxivtoyou import arxiv, net, notify, service, sources  # noqa: E402
from arxivtoyou.rank import Phrase, Ranker, same_person  # noqa: E402
from arxivtoyou.store import Store  # noqa: E402
from arxivtoyou.text import acronyms, norm, parse_time, readable  # noqa: E402

PRESET = sources.preset_for("https://yunyu97.github.io/")


def paper(i, title, abstract="", authors=("A. Person",), cats=("hep-ph",)):
    return {"id": f"2601.{i:05d}", "title": title, "abstract": abstract, "authors": list(authors),
            "categories": list(cats), "primary": cats[0], "published": "2026-01-01T00:00:00"}


@pytest.mark.parametrize("tex,want", [
    (r"$\nu_\tau$ flux", "ν_τ flux"), (r"CE$\nu$NS", "CEνNS"), (r"$10^{-3}$ eV$^2$", "10⁻³ eV²"),
    (r"Erd\H{o}s and M\"uller", "Erdős and Müller"), (r"Sgr A$^\star$", "Sgr A⋆"), (r"$^{208}$Pb", "²⁰⁸Pb"),
    (r"\texorpdfstring{$B^+$}{B+} decay", "B+ decay"), ("plain text", "plain text")])
def test_readable(tex, want):
    assert readable(tex) == want


@pytest.mark.parametrize("phrase,text,hit", [
    ("CEvNS", "observation of CEvNS", True), ("CEνNS", r"First CE$\nu$NS data", True),
    ("sterile neutrino", "Light Sterile Neutrinos in JUNO", True), ("paleo detector", "Paleo-detectors", True),
    ("muon collider + neutrino", "Neutrinos at a muon collider", True),
    ("muon collider + neutrino", "Higgs at a muon collider", False), ("HNL", "HNLs at FCC", True),
    ("Sgr A*", r"past flares of Sgr A$^*$", True), ("Sgr A*", "Sgr Astar", False),
    ("neutron decay", "neutrino decay", False), ("paleo*", "paleodetectors", True)])
def test_phrases(phrase, text, hit):
    assert bool(Phrase(phrase).count(norm(text))) == hit


def test_people():
    assert same_person("P. Huber", "Patrick Huber") and same_person("Huber, Patrick", "Patrick Huber")
    assert same_person("Víctor Knapp-Pérez", "Victor Knapp-Perez")
    assert not same_person("Peter Huber", "Patrick Huber") and not same_person("Patrick Huber", "Patrick Hubner")


def test_ranking_and_feedback():
    prof = {"name": "Yulun Li", "topics": PRESET["topics"], "papers": [], "authors": [{"name": "Patrick Huber"}], "muted": ["axion"]}
    r = Ranker(prof)
    assert r.score(paper(1, "Heavy neutral leptons at beam dumps"))[0] >= 70
    assert r.score(paper(2, "Jets at the LHC"))[0] == 0
    assert r.score(paper(3, "Jets", authors=["Patrick Huber"]))[0] == 50
    assert r.score(paper(3, "Jets", authors=["Patrick Huber"] + ["X Y"] * 60))[0] == 0      # collaboration
    assert r.score(paper(4, "Heavy neutral leptons and axions"))[0] < 36
    assert r.score(paper(5, "Heavy neutral leptons", authors=["Yulun Li"]))[1][0]["kind"] == "own"
    assert r.score(paper(6, r"$B\to D\tau\nu_\tau$ angular distribution"))[0] < 52


def test_atom_feeds():
    api = """<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom"><entry>
    <id>http://arxiv.org/abs/2612.41389v1</id><title>A
     title</title><summary>Text</summary><published>2026-12-24T18:32:53Z</published><author><name>A B</name></author>
    <author><name>C D</name></author><category term="hep-th"/><category term="81T"/><arxiv:primary_category term="hep-th"/></entry></feed>"""
    p = arxiv.parse_feed(api)[0]
    assert (p["id"], p["title"], p["authors"], p["categories"]) == ("2612.41389", "A title", ["A B", "C D"], ["hep-th"])
    rss = """<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom" xmlns:dc="http://purl.org/dc/elements/1.1/">
    <entry><id>oai:arXiv.org:2612.00001v1</id><title>N</title><summary>arXiv:2612.00001v1 Announce Type: new
    Abstract: Body</summary><category term="hep-ph"/><arxiv:announce_type>new</arxiv:announce_type><dc:creator>A B, C D</dc:creator></entry>
    <entry><id>oai:arXiv.org:2501.00001v3</id><title>R</title><arxiv:announce_type>replace</arxiv:announce_type></entry></feed>"""
    got = arxiv.parse_feed(rss)
    assert [(g["id"], g["abstract"], g["authors"]) for g in got] == [("2612.00001", "Body", ["A B", "C D"])]
    with pytest.raises(net.NetError):
        arxiv.parse_feed("<feed><entry>")


@pytest.mark.parametrize("text,want", [
    ("https://inspirehep.net/authors/2069319", ("inspire", "2069319")), ("Yulun.Li.1", ("inspire", "Yulun.Li.1")),
    ("https://scholar.google.com/citations?user=d1HLjcQAAAAJ&hl=en", ("scholar", "d1HLjcQAAAAJ")),
    ("https://scholar.google.co.uk/citations?hl=en&user=d1HLjcQAAAAJ", ("scholar", "d1HLjcQAAAAJ")),
    ("0000-0002-1825-0097", ("orcid", "0000-0002-1825-0097")), ("https://orcid.org/0000-0002-1825-0097", ("orcid", "0000-0002-1825-0097")),
    ("https://arxiv.org/a/warner_s_1", ("arxiv", "warner_s_1")), ("https://arxiv.org/a/0000-0002-7970-7855", ("arxiv", "0000-0002-7970-7855")),
    ("https://arxiv.org/abs/2506.04099v2", ("paper", "2506.04099")), ("yunyu97.github.io", ("homepage", "https://yunyu97.github.io"))])
def test_identify(text, want):
    assert sources.identify(text) == want


@pytest.mark.parametrize("bad", ["hello there", "https://inspirehep.net/literature/1", "ftp://x.org", "file:///etc/passwd"])
def test_identify_rejects(bad):
    with pytest.raises(sources.SourceError):
        sources.identify(bad)


def test_scholar_page_and_robot_check():
    page = """<div id="gsc_prf_in">Ada B</div><a class="gsc_prf_inta gs_ibl">dark matter</a><table><tr class="gsc_a_tr"><td>
    <a class="gsc_a_at">Axions &amp; stars</a><div class="gs_gray">A B, C D, ...</div><span class="gsc_a_h gsc_a_hc">2024</span></td></tr></table>"""
    got = sources.parse_scholar(page)
    assert got["papers"][0]["title"] == "Axions & stars" and got["papers"][0]["authors"] == ["A B", "C D"]
    with pytest.raises(sources.SourceError, match="BibTeX"):
        sources.parse_scholar("<html>unusual traffic</html>")


def test_homepage():
    got = sources.parse_homepage("""<h1>Dr. Ada Bell</h1><h2>Research interests</h2><ul><li>Dark matter</li></ul>
    <a href="https://orcid.org/0000-0002-1825-0097">x</a><a href="https://arxiv.org/pdf/2506.04099">p</a><a href="mailto:a@b.edu?subject=x">m</a>""")
    assert got == {"found": {"orcid": "0000-0002-1825-0097"}, "ids": ["2506.04099"], "email": "a@b.edu",
                   "name": "Ada Bell", "interests": ["Dark matter"]}


def test_bibtex_and_topics():
    got = sources.from_bibtex("""@article{a, title = {{Heavy {N}eutral leptons at colliders}}, author={Bell, Ada and Doe, Jo},
     year=2024, eprint={2401.00001}, abstract={We study heavy neutral leptons (HNLs). Heavy neutral leptons decay.}}
    @article{b, title="Dark photon searches", author="Bell, Ada", year="2023"}""")
    assert got["name"] == "Ada Bell" and got["papers"][0]["id"] == "2401.00001"
    topics = sources.suggest_topics(got["papers"])
    hnl = next(t for t in topics if norm(t["name"]) == "heavy neutral lepton")
    assert "HNL" in hnl["phrases"]
    assert acronyms("coherent elastic neutrino-nucleus scattering (CEvNS)") == {"CEvNS": "coherent elastic neutrino-nucleus scattering"}


def test_removed_things_stay_removed():
    got = {"kind": "inspire", "url": "u", "name": "A", "papers": [paper(1, "T")], "categories": ["hep-ph", "hep-ex"],
           "topics": [{"name": "Solar neutrinos", "phrases": ["x"]}], "authors": [{"name": "B C"}]}
    p = sources.apply({}, got)
    p.update(topics=[], authors=[], categories=["hep-ph"], removed=[norm("Solar neutrinos"), norm("B C"), "hep-ex"])
    sources.apply(p, got)
    assert (p["topics"], p["authors"], p["categories"], len(p["papers"]), len(p["sources"])) == ([], [], ["hep-ph"], 1, 1)


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path)
    s.profile.update(topics=PRESET["topics"], categories=["hep-ph"], papers=[])
    s.settings.update(setup_done=True)
    return s


def test_check_reminds_once_and_keeps_waiting(store, monkeypatch):
    batch = [paper(1, "Heavy neutral leptons at DUNE"), paper(2, "Jets at the LHC")]
    monkeypatch.setattr(arxiv, "fetch_new", lambda *a, **k: batch)
    new = service.check(store)
    assert [p["id"] for p in new] == ["2601.00001"]
    store.told([p["id"] for p in new])
    assert service.check(store) == [] and store.count("status='unread'") == 1        # still waiting
    store.settings["level"] = "strict"
    store.profile["topics"] = []
    service.rescore(store)
    assert store.count("status='unread'") == 1                                        # never silently dropped
    store.set("2601.00001", status="read")
    service.rescore(store)
    assert store.count("status='read'") == 1


def test_user_action_during_ranking_wins(store):
    store.add([paper(1, "Heavy neutral leptons")])
    store.set("2601.00001", status="read")
    store.write_scores([(90, "[]", "unread", "2601.00001")])
    assert store.count("status='read'") == 1


def test_lookback_covers_time_away(store, monkeypatch):
    asked = []
    monkeypatch.setattr(arxiv, "fetch_new", lambda c, days, *a, **k: asked.append(days) or [])
    service.check(store)
    store.settings["last_check"] = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=12)).isoformat()
    service.check(store)
    assert asked[0] == 7 and round(asked[1]) == 19


def test_schedule(store):
    mon = dt.datetime(2026, 12, 28, 9, 30)
    assert service.due(store, mon) and not service.due(store, mon.replace(hour=8))
    assert not service.due(store, mon - dt.timedelta(days=1))                         # Sunday
    store.settings["last_done"] = "2026-12-28"
    assert not service.due(store, mon) and service.due(store, mon + dt.timedelta(days=1))
    late = mon.replace(hour=16, minute=5)
    assert not service.nudge_due(store, late)
    store.add([paper(1, "x")])
    store.set("2601.00001", status="unread")
    assert service.nudge_due(store, late)
    store.settings["last_nudge"] = "2026-12-28"
    assert not service.nudge_due(store, late)


def test_settings_survive_a_damaged_file(store):
    store.save()
    store.settings["time"] = "07:15"
    store.save()
    store.file.write_text("{broken", encoding="utf-8")
    assert Store(store.dir).profile["categories"] == ["hep-ph"]


def test_reading_time_kept_by_the_app(store):
    store.add([paper(1, "Solar neutrinos"), paper(2, "Heavy neutral leptons")])
    ids = [p["id"] for p in store.papers()]
    for i in ids:
        store.set(i, status="unread")
    nine = dt.datetime(2026, 1, 5, 9, 0)
    store.settings.update(calendar_time="10:00", calendar_minutes=30)
    assert service.set_slot(store, store.papers()[:1], nine) == dt.datetime(2026, 1, 5, 10, 0)
    service.set_slot(store, store.papers()[1:], nine)                                 # joins the slot still ahead
    assert Store(store.dir).settings["slot"]["ids"] == ids                            # survives a restart
    assert service.take_slot(store, nine) == []
    store.set(ids[0], status="read")
    assert [p["id"] for p in service.take_slot(store, nine.replace(hour=10))] == ids[1:]
    assert service.take_slot(store, nine.replace(hour=11)) == []                      # only once
    service.set_slot(store, store.papers(), nine)
    assert service.take_slot(store, dt.datetime(2026, 1, 6, 9, 0)) == [] and store.settings["slot"] == {}


def test_old_calendar_choice_moves_off_outlook(store, monkeypatch):
    store.settings["calendar_via"] = "app"
    store.save()
    monkeypatch.setattr("sys.platform", "win32")
    assert Store(store.dir).settings["calendar_via"] == "here"
    monkeypatch.setattr("sys.platform", "darwin")
    assert Store(store.dir).settings["calendar_via"] == "app"


def test_saved_papers(tmp_path):
    import sqlite3
    db = sqlite3.connect(tmp_path / "papers.db")                                      # a database made by 1.0
    db.execute("""CREATE TABLE papers(id TEXT PRIMARY KEY, title TEXT, abstract TEXT, authors TEXT, categories TEXT,
        main TEXT, published TEXT, seen TEXT, score INTEGER DEFAULT 0, reasons TEXT DEFAULT '[]',
        status TEXT DEFAULT 'other', liked INTEGER DEFAULT 0, told INTEGER DEFAULT 0)""")
    db.execute("INSERT INTO papers(id,title,abstract,authors,categories,main,published,seen) "
               "VALUES('2501.00009','Old','','[]','[]','hep-ph','2025-01-01','2025-01-01')")
    db.commit()
    db.close()
    s = Store(tmp_path)
    s.add([paper(1, "Kept"), paper(2, "Forgotten")], today="2025-01-01")
    assert s.count("saved=1") == 0 and s.count("1") == 3
    s.set("2501.00009", saved=1)
    s.set("2601.00001", saved=1)
    s.tidy()
    assert {p["id"] for p in Store(tmp_path).papers("saved=1")} == {p["id"] for p in s.papers()} == {"2501.00009", "2601.00001"}


def test_pdf_download(tmp_path, monkeypatch):
    from arxivtoyou import net
    asked = []
    monkeypatch.setattr(net, "get", lambda url, **k: asked.append(url) or b"%PDF-1.5 x")
    f = net.save_pdf("hep-ph/9901001", 'What is: "a/b"? ' + "long " * 60, tmp_path)
    assert f.name.startswith("hep-ph-9901001 What is a b") and len(f.name) < 120 and f.read_bytes()[:4] == b"%PDF"
    assert net.save_pdf("hep-ph/9901001", 'What is: "a/b"? ' + "long " * 60, tmp_path) == f and len(asked) == 1
    monkeypatch.setattr(net, "get", lambda url, **k: b"<html>")
    with pytest.raises(net.NetError):
        net.save_pdf("2601.00001", "T", tmp_path)
    assert [x.name for x in tmp_path.iterdir()] == [f.name]


def test_calendar_event(store):
    s = dict(store.settings, calendar_time="10:00", calendar_minutes=30)
    a, b = notify.event_time(s, dt.datetime(2026, 1, 5, 9, 0))
    assert (a.hour, a.minute, (b - a).seconds) == (10, 0, 1800)
    a, _ = notify.event_time(s, dt.datetime(2026, 1, 5, 18, 2))
    assert a == dt.datetime(2026, 1, 5, 18, 15)                                       # slot already passed
    text = notify.ics([paper(1, "A; long, title " + "ν" * 80)], a, b)
    assert "SUMMARY:Read 1 arXiv paper" in text and "\\;" in text and "VALARM" in text
    assert all(len(x.encode()) <= 75 for x in text.split("\r\n"))


class FakeSMTP:
    sent = []

    def __init__(self, host, port, **k):
        self.log = [(host, port)]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        FakeSMTP.sent.append(self.log)

    def starttls(self, **k):
        self.log.append("tls")

    def login(self, u, p):
        self.log.append((u, p))

    def send_message(self, m):
        self.log.append(m)


def test_email(monkeypatch):
    monkeypatch.setattr(notify.smtplib, "SMTP", FakeSMTP)
    p = dict(paper(1, "<b>Heavy</b> $\\nu$"), reasons=[{"kind": "topic", "text": "HNL"}])
    text, body = notify.digest([p], [])
    assert "https://arxiv.org/abs/2601.00001" in text and "&lt;b&gt;Heavy" in body
    s = {"smtp_user": "a@b.edu", "email_to": "", "smtp_host": "smtp.b.edu", "smtp_port": 587, "smtp_security": "starttls"}
    invite = notify.ics([p], dt.datetime(2026, 1, 5, 9), dt.datetime(2026, 1, 5, 10), "a@b.edu", "a@b.edu")
    notify.send_email(s, "Hi", text, body, invite, password="pw")
    log = FakeSMTP.sent[0]
    assert log[1] == "tls" and log[2] == ("a@b.edu", "pw") and log[3]["To"] == "a@b.edu"
    assert any(x.get_content_type() == "text/calendar" for x in log[3].walk())
    with pytest.raises(notify.NotifyError):
        notify.send_email(dict(s, smtp_user="nobody"), "Hi", text, body, password="pw")


def test_presets_are_valid():
    for f in sources.PRESETS.glob("*.json"):
        p = json.loads(f.read_text(encoding="utf-8"))
        assert all(arxiv.CAT_RE.match(c) for c in p["categories"])
        assert all(Phrase(x).parts for t in p["topics"] for x in t["phrases"])


@pytest.mark.parametrize("text,want", [("9", "09:00"), ("9:30", "09:30"), ("0930", "09:30"), ("4:30 pm", "16:30"),
                                       ("12 am", "00:00"), ("25:00", None), ("9:75", None), ("soon", None), ("", None)])
def test_parse_time(text, want):
    assert parse_time(text) == want

"""arXiv: new listings (search API plus the daily announcement feed) and lookups."""
import datetime as dt
import re
import urllib.parse
import xml.etree.ElementTree as ET

from . import net

API = "https://export.arxiv.org/api/query?"
A = "{http://www.w3.org/2005/Atom}"
X = "{http://arxiv.org/schemas/atom}"
DC = "{http://purl.org/dc/elements/1.1/}"
ID_RE = re.compile(r"(?<![\d.])(\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?(?![\d])")
CAT_RE = re.compile(r"^[a-z\-]+(\.[A-Za-z\-]+)?$")
PAGE = 500


def _clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


def parse_feed(xml):
    """Papers in an arXiv Atom feed (search API, author feed or announcement feed)."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise net.NetError("arXiv sent an incomplete answer.") from e
    papers = []
    for e in root.iter(A + "entry"):
        m = ID_RE.search(e.findtext(A + "id", ""))
        if not m:
            continue
        kind = (e.findtext(X + "announce_type") or "new").strip()
        if kind.startswith("replace"):
            continue
        summary = _clean(e.findtext(A + "summary"))
        if "Announce Type:" in summary:
            summary = summary.split("Abstract:", 1)[-1].strip()
        names = [_clean(n.text) for n in e.iter(A + "name")] or [_clean(n.text) for n in e.iter(DC + "creator")]
        if len(names) == 1 and "," in names[0]:
            names = [n.strip() for n in names[0].split(",") if n.strip()]
        cats = [c.get("term") for c in e.iter(A + "category") if c.get("term")]
        cats = [c for c in dict.fromkeys(cats) if CAT_RE.match(c)]
        prim = e.find(X + "primary_category")
        primary = prim.get("term") if prim is not None else (cats[0] if cats else "")
        papers.append({
            "id": m.group(1), "title": _clean(e.findtext(A + "title")), "abstract": summary,
            "authors": names, "categories": cats, "primary": primary,
            "published": (e.findtext(A + "published") or e.findtext(A + "updated") or "")[:19],
        })
    return papers


def _query(progress=None, **params):
    return parse_feed(net.get(API + urllib.parse.urlencode(params), timeout=90))


def fetch_new(categories, days=7, now=None, progress=None):
    """Every paper submitted to (or cross-listed in) the categories in the last `days` days."""
    categories = [c for c in categories if CAT_RE.match(c)]
    if not categories:
        return []
    now = now or dt.datetime.now(dt.timezone.utc)
    start = now - dt.timedelta(days=days)
    window = f"submittedDate:[{start:%Y%m%d%H%M} TO {now:%Y%m%d%H%M}]"
    found = {}
    for i in range(0, len(categories), 12):
        cats = " OR ".join("cat:" + c for c in categories[i:i + 12])
        for offset in range(0, 10000, PAGE):
            page = _query(search_query=f"({cats}) AND {window}", sortBy="submittedDate",
                          sortOrder="descending", start=offset, max_results=PAGE)
            for p in page:
                found[p["id"]] = p
            if progress:
                progress(f"Read {len(found)} arXiv titles…")
            if len(page) < PAGE:
                break
    # Papers held by moderators are announced long after their submission date, so
    # also read today's announcement list. It is empty at weekends.
    try:
        for p in parse_feed(net.get("https://rss.arxiv.org/atom/" + "+".join(categories), tries=1)):
            found.setdefault(p["id"], p)
    except net.NetError:
        pass
    return list(found.values())


def lookup(ids):
    """Full records for a list of arXiv ids."""
    out, ids = [], list(dict.fromkeys(ids))
    for i in range(0, len(ids), 100):
        out += _query(id_list=",".join(ids[i:i + 100]), max_results=100)
    return out


def find_titles(titles, norm):
    """Match plain titles (from Scholar or ORCID) to arXiv records."""
    wanted, out = {norm(t): t for t in titles}, {}
    todo = list(wanted.items())
    for i in range(0, len(todo), 8):
        terms = ['ti:"' + " ".join(n.split()[:14]) + '"' for n, _ in todo[i:i + 8] if len(n.split()) > 2]
        if not terms:
            continue
        for p in _query(search_query=" OR ".join(terms), max_results=40):
            key = norm(p["title"])
            if key in wanted:
                out[key] = p
    return out

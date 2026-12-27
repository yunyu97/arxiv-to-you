"""Turn a link to somebody's research profile into a reading profile."""
import html
import json
import re
import urllib.parse
from collections import Counter
from pathlib import Path

from . import arxiv, net
from .text import acronyms, is_acronym, keyphrases, norm, readable

PRESETS = Path(__file__).parent / "presets"
KINDS = {"inspire": "INSPIRE", "scholar": "Google Scholar", "orcid": "ORCID", "arxiv": "arXiv author page",
         "paper": "arXiv paper", "homepage": "Website", "bibtex": "BibTeX file"}
HELP = ("Paste a link to your INSPIRE, Google Scholar, ORCID or arXiv author page, your own website, "
        "or just your ORCID iD.")


class SourceError(Exception):
    """A readable problem with a profile link."""


def identify(text):
    """(kind, key) for a pasted link or identifier."""
    t = html.unescape(text.strip().strip("<>\"' "))
    low = t.lower()
    m = re.search(r"inspirehep\.net/(?:api/)?authors/(\d+)", low)
    if m:
        return "inspire", m.group(1)
    if re.fullmatch(r"[A-Z][\w\-]*(?:\.[A-Z][\w\-]*)+\.\d+", t):          # Yulun.Li.1
        return "inspire", t
    m = re.search(r"scholar\.google\.[a-z.]+/citations\?.*?user=([\w\-]+)", t)
    if m:
        return "scholar", m.group(1)
    m = re.search(r"arxiv\.org/a/([a-z0-9_\-]+)", low)
    if m:
        return "arxiv", m.group(1)
    m = re.search(r"(?:orcid\.org/|orcid:\s*|^)(\d{4}-\d{4}-\d{4}-\d{3}[\dXx])\b", t, re.I)
    if m:
        return "orcid", m.group(1).upper()
    m = re.search(r"arxiv\.org/(?:abs|pdf)/(\S+)", low)
    if m and arxiv.ID_RE.search(m.group(1)):
        return "paper", arxiv.ID_RE.search(m.group(1)).group(1)
    if re.fullmatch(r"[a-z][a-z\-]*_[a-z](?:_\d+)?", low):                # li_y_1
        return "arxiv", low
    if "scholar.google." in low or "inspirehep.net" in low or "orcid.org" in low:
        raise SourceError("That link isn't a personal profile page. Open your own profile there and copy its address.")
    if re.match(r"https?://", low) or re.fullmatch(r"[\w\-]+(\.[\w\-]+)+(/\S*)?", low):
        return "homepage", t if low.startswith("http") else "https://" + t
    raise SourceError("I don't recognise that. " + HELP)


def _paper(title, id="", abstract="", authors=(), categories=(), year="", doi=""):
    return {"id": id, "title": re.sub(r"\s+", " ", html.unescape(title)).strip(), "abstract": abstract,
            "authors": list(authors), "categories": list(categories), "year": str(year or ""), "doi": doi}


def _strip_tags(s):
    return html.unescape(re.sub(r"<[^>]+>", " ", s or ""))


# ---------------------------------------------------------------- one function per service
def from_inspire(key):
    if key.isdigit():
        meta = net.get_json(f"https://inspirehep.net/api/authors/{key}")["metadata"]
        name = meta["name"].get("preferred_name") or " ".join(reversed(meta["name"]["value"].split(", ")))
        query = f"authors.record.$ref:{key}"
        cats = meta.get("arxiv_categories") or []
    else:
        name, query, cats = " ".join(key.split(".")[:-1]), f"a {key}", []
    q = urllib.parse.urlencode({"q": query, "size": 200, "sort": "mostrecent", "fields":
                                "titles,abstracts,arxiv_eprints,authors.full_name,dois,earliest_date"})
    papers = []
    for hit in net.get_json("https://inspirehep.net/api/literature?" + q)["hits"]["hits"]:
        m = hit["metadata"]
        ep = (m.get("arxiv_eprints") or [{}])[0]
        abstracts = m.get("abstracts") or [{}]
        best = next((a for a in abstracts if a.get("source") == "arXiv"), abstracts[0])
        people = [" ".join(reversed(a["full_name"].split(", ", 1))) for a in m.get("authors", [])[:60]]
        papers.append(_paper(_strip_tags(m["titles"][0]["title"]), ep.get("value", ""),
                             _strip_tags(best.get("value", "")), people, ep.get("categories", []),
                             m.get("earliest_date", "")[:4], (m.get("dois") or [{}])[0].get("value", "")))
    return {"name": name, "papers": papers, "categories": cats}


def parse_scholar(page):
    name = re.search(r'id="gsc_prf_in"[^>]*>(.*?)</div>', page, re.S)
    if not name:
        raise SourceError("Google Scholar asked for a robot check instead of showing the profile. Try again later, "
                          "or on Scholar select your articles, choose Export > BibTeX, and load that file here.")
    papers = []
    for row in re.findall(r'<tr class="gsc_a_tr".*?</tr>', page, re.S):
        title = re.search(r'class="gsc_a_at"[^>]*>(.*?)</a>', row, re.S)
        people = re.search(r'class="gs_gray"[^>]*>(.*?)</div>', row, re.S)
        year = re.search(r'class="gsc_a_h[^"]*"[^>]*>(\d{4})<', row)
        if title:
            papers.append(_paper(_strip_tags(title.group(1)), year=year.group(1) if year else "",
                                 authors=[a.strip() for a in _strip_tags(people.group(1)).split(",")
                                          if a.strip(" .")] if people else []))
    interests = [_strip_tags(x).strip() for x in re.findall(r'class="gsc_prf_inta[^"]*"[^>]*>(.*?)</a>', page, re.S)]
    return {"name": _strip_tags(name.group(1)).strip(), "papers": papers, "interests": interests}


def from_scholar(key):
    try:
        page = net.get_text(f"https://scholar.google.com/citations?user={urllib.parse.quote(key)}&hl=en", tries=1)
    except net.NetError as e:
        if e.status in (403, 429, 503):
            page = ""
        else:
            raise
    return parse_scholar(page)


def from_orcid(key):
    person = net.get_json(f"https://pub.orcid.org/v3.0/{key}/person")
    works = net.get_json(f"https://pub.orcid.org/v3.0/{key}/works")
    n = person.get("name") or {}
    name = ((n.get("credit-name") or {}).get("value")
            or " ".join(filter(None, [(n.get("given-names") or {}).get("value"),
                                      (n.get("family-name") or {}).get("value")])))
    papers = []
    for g in works.get("group", []):
        w = (g.get("work-summary") or [{}])[0]
        title = ((w.get("title") or {}).get("title") or {}).get("value")
        if not title:
            continue
        ids = {x.get("external-id-type"): x.get("external-id-value") or "" for s in g["work-summary"]
               for x in (s.get("external-ids") or {}).get("external-id", [])}
        doi = ids.get("doi", "")
        m = arxiv.ID_RE.search(ids.get("arxiv", "") or (doi if "arxiv" in doi.lower() else ""))
        year = ((w.get("publication-date") or {}).get("year") or {}).get("value", "")
        papers.append(_paper(_strip_tags(title), m.group(1) if m else "", year=year, doi=doi))
    interests = [k.get("content", "") for k in (person.get("keywords") or {}).get("keyword", [])]
    return {"name": name, "papers": papers, "interests": interests}


def from_arxiv(key):
    xml = net.get(f"https://arxiv.org/a/{key}.atom2")
    title = re.search(rb"<title[^>]*>(.*?)'s articles on arXiv", xml, re.S)
    papers = [_paper(p["title"], p["id"], p["abstract"], p["authors"], p["categories"], p["published"][:4])
              for p in arxiv.parse_feed(xml)]
    return {"name": html.unescape(title.group(1).decode("utf-8", "replace")).strip() if title else "", "papers": papers}


def from_paper(key):
    papers = [_paper(p["title"], p["id"], p["abstract"], p["authors"], p["categories"], p["published"][:4])
              for p in arxiv.lookup([key])]
    if not papers:
        raise SourceError("arXiv has no paper with that number.")
    return {"name": "", "papers": papers}


def from_bibtex(text):
    papers = []
    for entry in re.split(r"(?m)^\s*@", text)[1:]:
        def field(name):
            m = re.search(r"(?is)[,\s]" + name + r"\s*=\s*(\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\}|\"[^\"]*\"|\d+)", entry)
            return re.sub(r"\s+", " ", m.group(1).strip("{}\" ")) if m else ""
        title = field("title")
        if not title:
            continue
        m = arxiv.ID_RE.search(field("eprint") or field("journal"))
        people = [" ".join(reversed(a.split(", ", 1))).strip()
                  for a in re.split(r"\s+and\s+", readable(field("author"))) if a.strip()]
        papers.append(_paper(readable(title), m.group(1) if m else "", readable(field("abstract")), people,
                             year=field("year"), doi=field("doi")))
    if not papers:
        raise SourceError("That file has no BibTeX entries with titles.")
    counts = Counter(a for p in papers for a in p["authors"])
    top = counts.most_common(2)
    lead = top and (len(top) == 1 or top[0][1] > top[1][1])
    return {"name": top[0][0] if lead else "", "papers": papers}


def parse_homepage(page):
    """Profile links, paper ids, name, email and stated interests on a personal website."""
    links = [html.unescape(h) for h in re.findall(r'href\s*=\s*["\']([^"\']+)', page)]
    found = {}
    for link in links:
        if not link.startswith("http"):
            continue
        try:
            kind, key = identify(link)
        except SourceError:
            continue
        if kind in ("inspire", "orcid", "arxiv", "scholar"):
            found.setdefault(kind, key)
    if "orcid" not in found:
        m = re.search(r"\b\d{4}-\d{4}-\d{4}-\d{3}[\dX]\b", page)
        if m:
            found["orcid"] = m.group(0)
    ids = [m.group(1) for h in links if "arxiv.org/" in h.lower() for m in [arxiv.ID_RE.search(h)] if m]
    mail = next((urllib.parse.unquote(h[7:].split("?")[0]) for h in links if h.lower().startswith("mailto:")), "")
    body = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>|<!--.*?-->", " ", page)
    head = re.search(r"(?is)<h1[^>]*>(.*?)</h1>", body) or re.search(r"(?is)<title[^>]*>(.*?)</title>", body)
    name = re.sub(r"^(Dr|Prof|Professor)\.?\s+", "", _strip_tags(head.group(1)).split("·")[0].split("|")[0].strip()) if head else ""
    interests = []
    for sec in re.findall(r"(?is)<h[1-6][^>]*>[^<]*(?:interests?|research)[^<]*</h[1-6]>(.*?)(?=<h[1-6]|$)", body):
        for li in re.findall(r"(?is)<li[^>]*>(.*?)</li>", sec):
            t = re.sub(r"\s+", " ", _strip_tags(li)).strip(" .;")
            if 0 < len(t.split()) <= 7:
                interests.append(t)
    return {"found": found, "ids": list(dict.fromkeys(ids)), "email": mail,
            "name": name if 1 < len(name.split()) <= 5 else "", "interests": interests}


def from_homepage(url, progress=lambda s: None):
    info = parse_homepage(net.get_text(url))
    merged = {"name": info["name"], "papers": [], "interests": info["interests"], "categories": [],
              "email": info["email"], "via": []}
    order = [k for k in ("inspire", "orcid", "arxiv", "scholar") if k in info["found"]]
    for kind in order:
        if kind == "scholar" and merged["papers"]:
            continue                               # the better sources already answered
        progress(f"Found a link to {KINDS[kind]}; reading it…")
        try:
            got = FETCH[kind](info["found"][kind])
        except (net.NetError, SourceError, KeyError):
            continue
        merged["papers"] = merge_papers(merged["papers"], got["papers"])
        merged["name"] = merged["name"] or got["name"]
        merged["interests"] += got.get("interests", [])
        merged["categories"] += got.get("categories", [])
        if got["papers"]:
            merged["via"].append(KINDS[kind])
    have = {p["id"] for p in merged["papers"]}
    extra = [i for i in info["ids"] if i not in have][:60]
    if extra:
        progress("Reading the papers listed on the page…")
        try:
            merged["papers"] = merge_papers(merged["papers"], [
                _paper(p["title"], p["id"], p["abstract"], p["authors"], p["categories"], p["published"][:4])
                for p in arxiv.lookup(extra)])
        except net.NetError:
            pass
    if not merged["papers"] and not merged["interests"] and not preset_for(url):
        raise SourceError("I couldn't find papers, research interests or profile links on that page. "
                          "Try your INSPIRE, Google Scholar, ORCID or arXiv author page instead.")
    return merged


FETCH = {"inspire": from_inspire, "scholar": from_scholar, "orcid": from_orcid, "arxiv": from_arxiv,
         "paper": from_paper}


# ---------------------------------------------------------------- building the profile
def merge_papers(old, new):
    out, index = list(old), {}
    for i, p in enumerate(out):
        for k in filter(None, (p.get("id"), norm(p["title"]))):
            index[k] = i
    for p in new:
        i = index.get(p.get("id")) if p.get("id") else None
        i = index.get(norm(p["title"])) if i is None else i
        if i is None:
            index.update({k: len(out) for k in filter(None, (p.get("id"), norm(p["title"])))})
            out.append(dict(p))
        else:
            for k, v in p.items():
                if v and not out[i].get(k):
                    out[i][k] = v
    return out


def preset_for(url):
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    for f in sorted(PRESETS.glob("*.json")):
        p = json.loads(f.read_text(encoding="utf-8"))
        if p["match"] == host:
            return p
    return None


def _core(papers):
    """Papers that say most about the person: small author lists when there are enough of them."""
    recent = sorted(papers, key=lambda p: p.get("year") or "0", reverse=True)
    small = [p for p in recent if 0 < len(p.get("authors", [])) <= 15]
    return (small if len(small) >= 5 else recent)[:80]


def suggest_topics(papers, interests=(), limit=18):
    """Topics from stated interests, then from phrases that recur or sit in paper titles."""
    topics, seen = [], []

    def add(name, weight, phrases=None):
        key = " ".join(norm(name).split())
        if len(key) < 3 or any(f" {key} " in f" {s} " or f" {s} " in f" {key} " for s in seen):
            return
        seen.append(key)
        topics.append({"name": name[0].upper() + name[1:], "weight": weight, "on": True, "auto": True,
                       "phrases": phrases or [name]})
    for text in interests:
        for part in re.split(r"[,;]", text):
            m = re.match(r"(.+?)\s*\(([^)]+)\)\s*$", part.strip())
            names = [m.group(1), m.group(2)] if m else [part.strip()]
            words = len(names[0].split())
            if names[0] and (words > 1 or is_acronym(names[0])) and words <= 6:
                add(names[0], 2, names)
    score, shown, where = Counter(), {}, {}
    for i, p in enumerate(_core(papers)):
        for text, points in ((p["title"], 3), (p.get("abstract", ""), 1)):
            for ph in set(keyphrases(text)):
                k = norm(ph)
                score[k] += points
                where.setdefault(k, set()).add(i)
                if k not in shown or (ph[:1].islower() and not shown[k][:1].islower()):
                    shown[k] = ph
    few = len(papers) <= 8
    short = {}
    for p in _core(papers):
        for ac, full in acronyms(p.get("abstract", "")).items():
            short.setdefault(norm(full), ac)
    ranked = sorted(score, key=lambda k: (-score[k], -len(k.split()), k))
    for k in ranked[:300]:
        if len(topics) >= limit:
            break
        if score[k] >= 3 if few else (len(where[k]) >= 2 and score[k] >= 4):
            alias = [ac for full, ac in short.items() if k in full or full in k]
            add(shown[k], 2 if few or score[k] >= 6 else 1, [shown[k]] + alias[:1])
    return topics


def suggest_categories(papers, given=()):
    counts = Counter()
    for p in _core(papers):
        for j, c in enumerate(p.get("categories", [])):
            counts[c] += 2 if j == 0 else 1
    top = max(counts.values(), default=0)
    cats = [c for c, n in counts.most_common(8) if n >= max(1, 0.12 * top)]
    return [c for c in dict.fromkeys(list(given) + cats) if arxiv.CAT_RE.match(c)][:8]


def suggest_authors(papers, me):
    from .rank import same_person
    counts = Counter()
    for p in _core(papers):
        if len(p.get("authors", [])) <= 10:
            counts.update(a for a in p["authors"] if not (me and same_person(a, me)))
    chosen = []
    for a, _ in counts.most_common(60):
        if len(a.split()) > 1 and not any(same_person(a, b) for b in chosen):
            chosen.append(a)
    return [{"name": a, "on": True} for a in chosen[:25]]


def fill_in(papers, progress=lambda s: None):
    """Fetch abstracts and categories for papers a service only listed by title or number."""
    need = [p for p in papers if p.get("id") and not p.get("abstract")][:200]
    bare = [p for p in papers if not p.get("id") and not p.get("abstract")][:48]
    if need or bare:
        progress("Looking up your papers on arXiv…")
    found = {}
    try:
        if need:
            found.update({p["id"]: p for p in arxiv.lookup([p["id"] for p in need])})
        if bare:
            found.update(arxiv.find_titles([p["title"] for p in bare], norm))
    except net.NetError:
        pass
    for p in papers:
        full = found.get(p.get("id")) or found.get(norm(p["title"]))
        if full:
            p.update(id=full["id"], abstract=full["abstract"], authors=full["authors"], categories=full["categories"])
    return papers


def load(text, progress=lambda s: None):
    """Read one source. Returns kind, url, name, papers, topics, authors, categories, email."""
    kind, key = identify(text)
    progress(f"Reading {KINDS[kind]}…")
    try:
        got = from_homepage(key, progress) if kind == "homepage" else FETCH[kind](key)
    except net.NetError as e:
        if e.status == 404:
            raise SourceError(f"{KINDS[kind]}: there is no profile at that address.") from e
        raise SourceError(str(e) + ". Check the link and your connection, then try again.") from e
    except (KeyError, IndexError, TypeError) as e:
        raise SourceError(f"{KINDS[kind]} sent something unexpected. Try another profile link.") from e
    return finish(got, kind, text.strip(), preset_for(key) if kind == "homepage" else None, progress)


def load_bibtex(path, progress=lambda s: None):
    raw = Path(path).read_bytes()[:20_000_000].decode("utf-8", "replace")
    return finish(from_bibtex(raw), "bibtex", Path(path).name, None, progress)


def finish(got, kind, where, preset, progress):
    papers = fill_in(got["papers"], progress)
    if not papers and not got.get("interests") and not preset:
        raise SourceError(f"{KINDS[kind]} lists no papers for this person yet.")
    name = got.get("name", "")
    out = {"kind": kind, "url": where, "name": name, "email": got.get("email", ""), "papers": papers,
           "via": got.get("via", []), "authors": suggest_authors(papers, name)}
    if preset:
        out.update(name=preset["name"], categories=preset["categories"],
                   topics=[dict(t, on=True, auto=True) for t in preset["topics"]])
    else:
        out.update(categories=suggest_categories(papers, got.get("categories", [])),
                   topics=suggest_topics(papers, got.get("interests", [])))
    return out


def apply(profile, got):
    """Merge a freshly read source into the profile, keeping everything the person edited."""
    profile["name"] = profile.get("name") or got["name"]
    gone = {norm(t) for t in profile.get("removed_papers", [])}
    fresh = [dict(p, src=got["url"]) for p in got["papers"] if norm(p["title"]) not in gone]
    profile["papers"] = merge_papers(profile.get("papers", []), fresh)
    hidden = set(profile.get("removed", []))
    for key in ("topics", "authors"):
        have = {norm(x["name"]) for x in profile.setdefault(key, [])}
        for x in got[key]:
            n = norm(x["name"])
            if n not in have and n not in hidden:
                profile[key].append(dict(x))
                have.add(n)
    cats = profile.setdefault("categories", [])
    cats += [c for c in got["categories"] if c not in cats and c not in hidden]
    src = [s for s in profile.setdefault("sources", []) if s["url"] != got["url"]]
    profile["sources"] = src + [{"kind": got["kind"], "url": got["url"], "papers": len(got["papers"])}]
    return profile

"""Relevance: your topics, likeness to your own papers, people you follow, and feedback."""
import math
import re
import unicodedata
from collections import Counter
from functools import lru_cache

from .text import GENERIC, STOP, norm, tokens

WEIGHT = {1: 0.34, 2: 0.58, 3: 0.80}           # topic importance: low, normal, high
LEVELS = {"strict": 70, "balanced": 52, "broad": 36}
SIM_MAX = 0.78                                 # most that likeness to one paper can give
AUTHOR = 0.50
BIG = 40                                       # author lists longer than this are collaborations


def _terms(words):
    ws = [w for w in words if w not in STOP]
    uni = [w for w in ws if len(w) > 2 and w not in GENERIC and not w.isdigit()]
    return uni + [a + " " + b for a, b in zip(ws, ws[1:]) if not (a in GENERIC and b in GENERIC)]


_cache = {}


def _prepared(p):
    """(title, abstract, term counts) with the text work done once per paper."""
    key = (p.get("id") or p["title"], len(p.get("abstract") or ""))
    if key not in _cache:
        if len(_cache) > 20000:
            _cache.clear()
        t, a = tokens(p["title"]), tokens(p.get("abstract") or "")
        _cache[key] = (" ".join(t), " ".join(a), Counter(_terms(t) * 2 + _terms(a)))
    return _cache[key]


@lru_cache(maxsize=100_000)
def _name_key(name):
    if "," in name:                              # "Li, Yulun"
        last, first = name.split(",", 1)
        name = first.strip() + " " + last.strip()
    name = unicodedata.normalize("NFKD", name)
    name = "".join(c for c in name if not unicodedata.combining(c)).lower()
    t = re.sub(r"[^\w\s]", " ", name).split()
    return (t[-1], t[0]) if len(t) > 1 else (t[0] if t else "", "")


def same_person(a, b):
    """Same surname and compatible first names ('P. Huber' matches 'Patrick Huber')."""
    (la, fa), (lb, fb) = _name_key(a), _name_key(b)
    if not la or la != lb or not fa or not fb:
        return False
    return fa == fb if len(fa) > 1 and len(fb) > 1 else fa[0] == fb[0]


class Phrase:
    """'tau neutrino + collider' needs both parts; a trailing * matches word endings."""

    def __init__(self, text):
        self.parts = []
        for part in text.split("+"):
            part = part.strip()
            wild = part.endswith("*") and not re.search(r"\b[A-Z]\*$", part)      # but not "Sgr A*"
            n = norm(part)
            if n:
                self.parts.append(" " + n + ("" if wild else " "))

    def count(self, text):
        text = " " + text + " "
        return min((text.count(p) for p in self.parts), default=0)


class Ranker:
    def __init__(self, profile, corpus=(), liked=(), disliked=()):
        self.topics = [(t["name"], WEIGHT.get(t.get("weight", 2), 0.58),
                        [Phrase(p) for p in t.get("phrases") or [t["name"]]])
                       for t in profile.get("topics", []) if t.get("on", True)]
        self.muted = [(m, Phrase(m)) for m in profile.get("muted", [])]
        self.authors = [a["name"] for a in profile.get("authors", []) if a.get("on", True)]
        self.me = profile.get("name", "")
        self.own_ids = {p["id"] for p in profile.get("papers", []) if p.get("id")}
        docs = [_prepared(p)[2] for p in corpus]
        self.df = Counter(t for d in docs for t in d)
        self.n = max(len(docs), 1)
        self.own = [(p, self._vec(p)) for p in profile.get("papers", [])]
        self.liked = [(p, self._vec(p)) for p in liked]
        self.disliked = [(p, self._vec(p)) for p in disliked]
        # "Alike" is judged against the ordinary paper of the day, so it works in any field.
        step = max(1, len(corpus) // 400)
        usual = sorted(self._best(self._vec(p), self.own + self.liked)[0] for p in list(corpus)[::step])
        self.sim_low = max(usual[int(0.93 * len(usual))] if usual else 0.0, 0.05)

    def _vec(self, p):
        # words nobody else uses say nothing about likeness, and would swamp the rest
        few = 2 if self.n > 100 else 0
        v = {t: (1 + math.log(k)) * math.log((self.n + 1) / (self.df.get(t, 0) + 0.5))
             for t, k in _prepared(p)[2].items() if self.df.get(t, 0) >= few}
        size = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / size for t, x in v.items()}

    @staticmethod
    def _best(vec, group):
        best, which = 0.0, None
        for p, w in group:
            a, b = (vec, w) if len(vec) < len(w) else (w, vec)
            s = sum(x * b.get(t, 0.0) for t, x in a.items()) * (1.0 if p.get("abstract") else 0.6)
            if s > best:
                best, which = s, p
        return best, which

    def score(self, paper):
        """(score 0-100, reasons). Reasons are dicts: kind, text."""
        title, abstract = _prepared(paper)[:2]
        reasons, miss, hits = [], 1.0, []
        for name, weight, phrases in self.topics:
            in_title = any(p.count(title) for p in phrases)
            n_abs = sum(p.count(abstract) for p in phrases)
            both = title + " " + abstract
            strength = (1.0 if in_title else 0.80 if n_abs >= 2 else 0.60 if n_abs
                        else 0.60 if any(p.count(both) for p in phrases) else 0.0)
            if strength:
                miss *= 1 - weight * strength
                hits.append((weight * strength, name))
        for _, name in sorted(hits, key=lambda h: -h[0])[:3]:
            reasons.append({"kind": "topic", "text": name})

        vec = self._vec(paper)
        sim, near = self._best(vec, self.own)
        like, near_like = self._best(vec, self.liked)
        if 0.9 * like > sim:
            sim, near = 0.9 * like, near_like
        close = SIM_MAX * min(max((sim / self.sim_low - 1) / 1.8, 0.0), 1.0)
        miss *= 1 - close
        if close > 0.2 and near:
            reasons.append({"kind": "similar", "text": near["title"], "id": near.get("id", "")})

        people = paper.get("authors", [])
        follow = [] if len(people) > BIG else [
            a for a in self.authors if any(same_person(a, b) for b in people)]
        if follow:
            miss *= 1 - AUTHOR
            reasons.append({"kind": "author", "text": follow[0]})

        value = 1 - miss
        bad, _ = self._best(vec, self.disliked)
        if bad > max(sim, 1.3 * self.sim_low):
            value *= 0.55
        muted = [m for m, p in self.muted if p.count(title + " " + abstract)]
        if muted:
            value *= 0.25
            reasons.append({"kind": "muted", "text": muted[0]})
        mine = paper.get("id") in self.own_ids or (
            self.me and len(people) <= BIG and any(_name_key(self.me) == _name_key(a) for a in people))
        if mine:                                   # you don't need a reminder about your own paper
            return 0, [{"kind": "own", "text": "Your own paper"}]
        return round(100 * value), reasons

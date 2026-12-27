"""Text helpers: LaTeX to readable Unicode, and normalisation for matching."""
import re
import unicodedata

GREEK = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε",
    "zeta": "ζ", "eta": "η", "theta": "θ", "vartheta": "θ", "iota": "ι", "kappa": "κ",
    "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ", "pi": "π", "rho": "ρ", "sigma": "σ",
    "tau": "τ", "upsilon": "υ", "phi": "φ", "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ", "Pi": "Π",
    "Sigma": "Σ", "Upsilon": "Υ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
}
SYMBOLS = {
    "to": "→", "rightarrow": "→", "leftarrow": "←", "leftrightarrow": "↔", "times": "×",
    "pm": "±", "mp": "∓", "sim": "∼", "simeq": "≃", "approx": "≈", "leq": "≤", "le": "≤",
    "geq": "≥", "ge": "≥", "ll": "≪", "gg": "≫", "lesssim": "≲", "gtrsim": "≳", "cdot": "·",
    "infty": "∞", "ell": "ℓ", "odot": "⊙", "star": "⋆", "ast": "*", "partial": "∂", "nabla": "∇",
    "hbar": "ħ", "sqrt": "√", "propto": "∝", "neq": "≠", "equiv": "≡", "in": "∈", "otimes": "⊗",
    "oplus": "⊕", "dagger": "†", "prime": "′", "circ": "°", "degree": "°", "langle": "⟨",
    "rangle": "⟩", "ldots": "…", "dots": "…", "cdots": "…", "quad": " ", "qquad": " ",
}
SUP = dict(zip("0123456789+-=()ni", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ"))
SUB = dict(zip("0123456789+-=()aeoxijrv", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₒₓᵢⱼᵣᵥ"))
ACCENTS = {"'": "\u0301", "`": "\u0300", "^": "\u0302", '"': "\u0308", "~": "\u0303",
           "=": "\u0304", ".": "\u0307", "c": "\u0327", "v": "\u030c", "u": "\u0306", "H": "\u030b"}
GREEK_NAMES = {}
for _name, _ch in GREEK.items():
    if not _name.startswith("var"):
        GREEK_NAMES[_ch] = _name.lower()


def _script(table, mark):
    def sub(m):
        body = m.group(1) if m.group(1) is not None else m.group(2)
        if body and all(c in table for c in body):
            return "".join(table[c] for c in body)
        return body if mark == "^" and body in ("*", "⋆", "°", "†", "′") else mark + body
    return sub


def readable(s):
    """Turn arXiv LaTeX into plain Unicode text, for display."""
    if not s:
        return ""
    s = re.sub(r"\s+", " ", s).strip()
    if not re.search(r"[\\${}^_~]|--", s):
        return s
    s = re.sub(r"\\texorpdfstring\s*\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\}\s*", "", s)
    s = re.sub(r"\\[()\[\]]|\\pmb\b", "", s)
    s = re.sub(r"\\([`'^\"~=.])\s*\{?\\?([A-Za-z])\}?",
               lambda m: unicodedata.normalize("NFC", m.group(2) + ACCENTS[m.group(1)]), s)
    s = re.sub(r"\\([cvuH])\{([A-Za-z])\}",
               lambda m: unicodedata.normalize("NFC", m.group(2) + ACCENTS[m.group(1)]), s)
    s = re.sub(r"\\(?:text|textrm|textit|textbf|textsc|texttt|emph|mathrm|mathbf|mathcal|mathbb|"
               r"mathsf|mathit|rm|it|bf|operatorname|boldsymbol|bm|mbox|hbox)\b\s*", "", s)
    s = re.sub(r"\\(?:bar|overline)\s*\{?\s*\\nu\b", "ν̄{", s) if "\\nu" in s else s
    s = re.sub(r"\\d?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}", r"\1/\2", s)
    s = re.sub(r"\\(?:bar|overline|hat|tilde|vec|dot|left|right|big|Big|limits|,|;|:|!)(?![A-Za-z])", "", s)

    def command(m):
        name = m.group(1)
        return GREEK.get(name) or SYMBOLS.get(name) or name
    s = re.sub(r"\\([A-Za-z]+)\s*", command, s)
    s = re.sub(r"\\([%&_#$ ])", r"\1", s)
    s = re.sub(r"\^(?:\{([^{}]*)\}|(\S))", _script(SUP, "^"), s)
    s = re.sub(r"(?<=[\w̄\)\}\]])_(?:\{([^{}]*)\}|(\w))", _script(SUB, "_"), s)
    s = re.sub(r"[{}$]", "", s).replace("~", " ").replace("---", "—").replace("--", "–")
    return re.sub(r"\s+", " ", s).strip()


def _singular(w):
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 5 and w.endswith(("ches", "shes", "sses", "xes")):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


def tokens(s):
    """Lower-case word list: Greek spelt out, accents and plurals removed."""
    s = readable(s)
    if not s.isascii():
        s = "".join(GREEK_NAMES.get(c, c) for c in s)
        s = unicodedata.normalize("NFKD", s)
        s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.lower()
    s = re.sub(r"['’]s\b", "", s)
    return [_singular(w) for w in re.findall(r"[a-z0-9]+", s)]


def norm(s):
    return " ".join(tokens(s))


STOP = set("""a an and are as at be been being both but by can could do does for from had has have how i if in
into is it its may might more most much near no nor not of off on or our out over per s should such so some than
that the their them then there these they this those through thus to under until up upon us use used using very
via was we were what when where whether which while who why will with within without would also here however
between among across toward towards about after before during each other another any all one two three four five
first second new only same few many several etc eg ie et al vs versus against based due given""".split())

GENERIC = set("""paper study result work analysis approach method model theory data effect case present show shown
find found propose proposed novel recent current future possible potential important significant large small high
low strong weak good different various certain general generic specific particular total full complete simple
standard framework discuss discussed consider considered provide provided obtain obtained demonstrate explore
explored investigate investigated origin review introduction overview white snowmass proceeding contribution
measurement measure search constraint limit bound sensitivity prediction calculation estimate evidence implication
application aspect problem question issue challenge opportunity feature property parameter value range level order
number set type class example scenario experiment experimental theoretical phenomenological numerical analytic
physics physical system process mechanism interaction production signal event sample tool technique technology
performance development design improved improving leading including include factor role impact light presence
well known existing previous respectively key main building interdisciplinary perspective status update toward
world time year region space part way open basic field group research project university""".split())


# filler on its own, but meaningful as the last word of a phrase ("quenching factor")
TAIL_OK = set("""factor interaction production mechanism light scale signal matter process model equation network
algorithm learning cooling mixing clustering lensing scattering coupling breaking processing""".split())


def keyphrases(text):
    """Candidate topic phrases (2-4 words, no filler at the ends) from a piece of text, as written."""
    text = re.sub(r"\([^()]{1,12}\)", " ", readable(text))
    out = []
    for chunk in re.split(r"[.,;:!?()\[\]\"“”/–—]|\s-\s", text):
        run = []
        for w in chunk.split() + [""]:
            bare = w.strip("'’*")
            if bare and bare.lower() not in STOP and not re.fullmatch(r"[\d.%+\-±×]+", bare):
                run.append(bare)
                continue
            for i in range(len(run)):
                for j in range(i + 2, min(i + 4, len(run)) + 1):
                    first, last = run[i], run[j - 1]
                    if not _filler(first) and (norm(last) in TAIL_OK or not _filler(last)):
                        out.append(" ".join(run[i:j]))
            run = []
    return out


def acronyms(text):
    """{'HNL': 'heavy neutral lepton'} for terms a text spells out as 'heavy neutral leptons (HNLs)'."""
    out, text = {}, readable(text)
    for m in re.finditer(r"\(([A-Za-zν][A-Za-zν0-9\-]{1,9})\)", text):
        short = re.sub(r"s$", "", m.group(1))
        if not is_acronym(short):
            continue
        before = re.findall(r"[\w\-]+", text[max(0, m.start() - 90):m.start()])
        letters = [c.lower() for c in short if c.isalpha()]
        for n in range(2, 7):
            words = before[-n:]
            parts = [x for w in words for x in w.split("-") if x]
            if len(words) == n and parts[0][0].lower() == letters[0] and \
                    sum(1 for x in parts if x[0].lower() in letters) >= max(2, len(letters) - 1):
                out[short] = " ".join(words)
                break
    return out


def _filler(word):
    t = tokens(word)
    return not t or all(x in GENERIC or x in STOP or len(x) < 2 for x in t) or (
        "-" not in word and bool(re.search(r"(ly|ing|ed)$", word.lower())))


def is_acronym(word):
    return bool(re.fullmatch(r"[A-Zν][A-Za-zν0-9\-]{1,9}", word)) and sum(c.isupper() for c in word) >= 2


def parse_time(text):
    """'9', '9:30', '0930' or '9:30 pm' as 'HH:MM'; None if it isn't a time."""
    m = re.fullmatch(r"\s*(\d{1,2})(?:[:.h]?(\d{2}))?\s*([ap])?\.?m?\.?\s*", text.lower())
    if not m:
        return None
    h, mins = int(m.group(1)), int(m.group(2) or 0)
    if m.group(3):
        if not 1 <= h <= 12:
            return None
        h = h % 12 + (12 if m.group(3) == "p" else 0)
    return f"{h:02d}:{mins:02d}" if h < 24 and mins < 60 else None

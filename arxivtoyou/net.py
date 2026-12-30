"""Small HTTP client: retries, a size cap, and arXiv's one-request-per-3-seconds rule."""
import json
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import __version__

try:
    import certifi
    _CTX = ssl.create_default_context(cafile=certifi.where())
    try:
        _CTX.load_default_certs()          # also trust university/company certificates
    except Exception:
        pass
except ImportError:
    _CTX = ssl.create_default_context()

MAX_BYTES = 40_000_000
_arxiv_lock = threading.Lock()
_arxiv_last = 0.0


class NetError(Exception):
    """A readable network problem."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def get(url, accept="*/*", timeout=45, tries=3):
    global _arxiv_last
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise NetError("Only http and https links can be opened.")
    host = parts.hostname or ""
    req = urllib.request.Request(url, headers={
        "User-Agent": f"Mozilla/5.0 (compatible; arXivToYou/{__version__})", "Accept": accept})
    is_arxiv = host == "arxiv.org" or host.endswith(".arxiv.org")
    problem, status = "", None
    for attempt in range(tries):
        if attempt:
            time.sleep(4 * attempt)
        if is_arxiv:
            _arxiv_lock.acquire()
            time.sleep(max(0.0, 3.1 - (time.monotonic() - _arxiv_last)))
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
                body = r.read(MAX_BYTES + 1)
                if len(body) > MAX_BYTES:
                    raise NetError(f"The page at {host} is too large.")
                return body
        except urllib.error.HTTPError as e:
            status = e.code
            problem = f"{host} answered with error {e.code}"
            if e.code not in (408, 425, 429, 500, 502, 503, 504):
                break
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            problem = f"Couldn't reach {host} ({getattr(e, 'reason', e)})"
        finally:
            if is_arxiv:
                _arxiv_last = time.monotonic()
                _arxiv_lock.release()
    raise NetError(problem, status)


def save_pdf(paper_id, title, folder):
    """Download a paper's PDF as "2601.01234 Title.pdf"; an earlier download is kept. Returns the file."""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", title)
    name = " ".join(name.split())[:90].rstrip(" .")
    f = Path(folder) / f"{paper_id.replace('/', '-')} {name}.pdf"
    if not f.exists():
        body = get(f"https://arxiv.org/pdf/{paper_id}", accept="application/pdf", timeout=90)
        if not body.startswith(b"%PDF"):
            raise NetError("arXiv has no PDF ready for this paper. Try again later, or open its arXiv page.")
        part = f.with_suffix(".part")
        try:
            part.write_bytes(body)
            os.replace(part, f)
        except OSError as e:
            raise NetError(f"Couldn't write to {folder}.") from e
    return f


def get_text(url, **kw):
    return get(url, **kw).decode("utf-8", "replace")


def get_json(url, **kw):
    try:
        return json.loads(get(url, accept="application/json", **kw))
    except ValueError as e:
        raise NetError("The site sent an answer that isn't valid data.") from e

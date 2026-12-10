"""
A small keyword-search knowledge base.

Markdown and text files in `knowledge_base/` describe the clinic (services,
prices, FAQ, contact details). The agent calls `search_knowledge_base` before
answering general questions, so answers come from these documents instead of
the model's imagination.

Private client profiles live in `knowledge_base/profiles/` and are never part
of the general search. They are read one at a time, only for the logged-in
client.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from pathlib import Path

from booking_assistant import config

log = logging.getLogger(__name__)

KB_DIR: Path = config.KNOWLEDGE_BASE_DIR
PROFILES_DIR: Path = config.PROFILES_DIR
EXTENSIONS = {".md", ".txt"}
MAX_RESULTS = 3
SNIPPET_LENGTH = 400

STOP_WORDS = {
    "the",
    "and",
    "for",
    "are",
    "you",
    "your",
    "can",
    "what",
    "how",
    "does",
    "with",
    "have",
    "has",
    "this",
    "that",
    "from",
    "about",
    "there",
    "any",
    "much",
    "many",
    "do",
    "is",
    "it",
    "of",
    "to",
    "in",
    "on",
    "or",
    "an",
    "a",
    "i",
    "me",
    "my",
}


def _normalize(text: str) -> str:
    """Lowercase and strip accents so 'Café' matches 'cafe'."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", _normalize(text))
    return [w for w in words if len(w) > 2 and w not in STOP_WORDS]


def load_documents() -> list[dict]:
    """Read every public document (subfolders such as `profiles/` are skipped)."""
    if not KB_DIR.exists():
        return []
    documents = []
    for path in sorted(KB_DIR.iterdir()):
        if path.is_file() and path.suffix.lower() in EXTENSIONS:
            try:
                documents.append({"name": path.name, "content": path.read_text(encoding="utf-8")})
            except OSError:
                log.warning("Could not read %s", path)
    return documents


def search(query: str, max_results: int = MAX_RESULTS) -> list[dict]:
    """Rank documents and return a snippet around the first hit.

    Documents that match more *different* query words rank first; the total
    number of hits breaks ties. Each result has `document`, `score` and `snippet`.
    """
    terms = set(_tokens(query))
    if not terms:
        return []

    results = []
    for doc in load_documents():
        # Accent folding keeps the text the same length for plain ASCII documents;
        # for others the snippet position may shift slightly, which is fine.
        content = _normalize(doc["content"])
        matched, hit_count, first = 0, 0, -1
        for term in terms:
            hits = [m.start() for m in re.finditer(rf"\b{re.escape(term)}", content)]
            if hits:
                matched += 1
                hit_count += len(hits)
                first = hits[0] if first == -1 else min(first, hits[0])
        if not matched:
            continue

        start = max(0, first - SNIPPET_LENGTH // 2)
        end = min(len(doc["content"]), start + SNIPPET_LENGTH)
        snippet = doc["content"][start:end].strip()
        snippet = ("..." if start > 0 else "") + snippet + ("..." if end < len(doc["content"]) else "")
        results.append({"document": doc["name"], "score": (matched, hit_count), "snippet": snippet})

    results.sort(key=lambda r: r["score"], reverse=True)
    return results[:max_results]


def search_knowledge_base(query: str) -> str:
    """Search the clinic's knowledge base: services, prices, opening hours,
    location, policies, FAQ and general hearing-care information.

    Use it for any general question that is not about calendar availability or
    a specific booking. `query` can be a short phrase or a few keywords.
    """
    results = search(query)
    if not results:
        return "No relevant information found in the knowledge base."
    return "\n\n---\n\n".join(f"[Source: {r['document']}]\n{r['snippet']}" for r in results)


# --- Private client profiles -------------------------------------------------------


def find_profile_file(user_number: str | None) -> str | None:
    """Return the profile file name for a user number (e.g. 'U000001.md'), if it exists."""
    if not user_number or not PROFILES_DIR.exists():
        return None
    number = user_number.strip().upper()
    existing = {p.name.lower(): p.name for p in PROFILES_DIR.iterdir() if p.is_file()}
    for candidate in (f"{number}.md", f"{number}.txt"):
        if candidate.lower() in existing:
            return existing[candidate.lower()]
    return None


def read_profile(file_name: str) -> str | None:
    """Read a profile from `profiles/`. Paths that try to leave the folder are refused."""
    if not file_name:
        return None
    path = (PROFILES_DIR / file_name).resolve()
    if not path.is_relative_to(PROFILES_DIR.resolve()):
        return None
    if not path.is_file() or path.suffix.lower() not in EXTENSIONS:
        return None
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        log.warning("Could not read profile %s", file_name)
        return None

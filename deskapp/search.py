"""Pure search/ranking. No filesystem reads or command execution."""
from __future__ import annotations

import re
from dataclasses import dataclass

SCOPES = {
    "app": "app", "apps": "app", "прог": "app", "программа": "app",
    "file": "file", "files": "file", "файл": "file", "файлы": "file",
    "cmd": "cmd", "ком": "cmd", "команда": "cmd",
    "web": "web", "сайт": "web", "ссылка": "web",
    "sys": "sys", "сист": "sys", "система": "sys",
    "win": "win", "window": "win", "windows": "win", "окно": "win", "окна": "win",
    "run": "run", "scene": "run", "сцен": "run", "сценарий": "run", "режим": "run",
}
SCOPE_LABELS = {"app": "Программы", "file": "Файлы и папки", "cmd": "Команды", "web": "Сайты", "sys": "Система", "run": "Сценарии", "win": "Открытые окна"}
EN = "qwertyuiop[]asdfghjkl;'zxcvbnm,.`"
RU = "йцукенгшщзхъфывапролджэячсмитьбюё"
EN_TO_RU = str.maketrans(EN, RU)
RU_TO_EN = str.maketrans(RU, EN)
WORD = re.compile(r"[^\W_]+", re.UNICODE)
APP_SUFFIXES = (".exe", ".lnk", ".msi", ".appref-ms")


def norm(value):
    return value.casefold().replace("ё", "е").strip()


def parse_query(query):
    """Only known prefixes are filters; colons in normal paths/URLs remain literal."""
    head, sep, tail = query.strip().partition(":")
    scope = SCOPES.get(norm(head)) if sep else None
    return scope, tail.strip() if scope else query.strip()


def scoped_catalog(configured, apps, files, scope=None, windows=()):
    if scope == "win":
        return list(windows)
    if scope == "app":
        return [i for i in configured if i.kind == "auto" or
                (i.kind == "open" and i.target.casefold().endswith(APP_SUFFIXES))] + [
                    i for i in apps if not i.target.casefold().endswith(".url")]
    if scope == "file":
        return [i for i in configured if i.kind == "open" and not
                i.target.casefold().endswith(APP_SUFFIXES + (".url",))] + list(files)
    if scope == "cmd":
        return [i for i in configured if i.kind in ("command", "task", "system")]
    if scope == "run":
        return [i for i in configured if i.kind == "scene"]
    if scope == "sys":
        return [i for i in configured if i.kind == "system"]
    if scope == "web":
        return [i for i in configured if i.kind == "url" or
                (i.kind == "open" and i.target.casefold().endswith(".url"))] + [
                    i for i in apps if i.target.casefold().endswith(".url")]
    return list(configured) + list(apps) + list(files)


def rank(item, q, recent=()):
    q = norm(q)
    name = norm(item.name)
    aliases = norm(item.aliases)
    detail = norm(item.detail + " " + item.target)
    if not q:
        return (0 if item.id in recent else 1, recent.index(item.id) if item.id in recent else 0,
                0 if item.pinned else 1, name)
    terms = q.split()
    if name == q:
        score = 0
    elif name.startswith(q):
        score = 1
    elif all(t in name for t in terms):
        score = 2
    elif all(t in name + " " + aliases for t in terms):
        score = 3
    elif all(t in name + " " + aliases + " " + detail for t in terms):
        score = 5
    else:
        return None
    return (score, 0 if item.pinned else 1, len(name), name)


def layout_variants(query):
    """Try the opposite Russian/English keyboard layout, but not mixed-layout strings."""
    q = query.casefold().strip()
    latin = bool(re.search(r"[a-z]", q))
    cyr = bool(re.search(r"[а-яё]", q))
    if latin == cyr:
        return ()
    translated = q.translate(EN_TO_RU if latin else RU_TO_EN)
    return (translated,) if translated != q else ()


def edit_distance(a, b, limit):
    """Bounded optimal-string-alignment distance, including adjacent transposition."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    if a == b:
        return 0
    previous = list(range(len(b) + 1))
    older = None
    for i, ca in enumerate(a, 1):
        row = [i] + [limit + 1] * len(b)
        for j in range(max(1, i - limit), min(len(b), i + limit) + 1):
            row[j] = min(row[j-1] + 1, previous[j] + 1, previous[j-1] + (ca != b[j-1]))
            if older is not None and j > 1 and ca == b[j-2] and a[i-2] == b[j-1]:
                row[j] = min(row[j], older[j-2] + 1)
        older, previous = previous, row
    return min(previous[-1], limit + 1)


def fuzzy_rank(item, query):
    terms = WORD.findall(norm(query))
    if not terms or not any(len(t) >= 4 for t in terms):
        return None
    words = WORD.findall(norm(item.name + " " + item.aliases))
    total = 0
    for term in terms:
        limit = 0 if len(term) < 4 else (1 if len(term) < 7 else 2)
        best = limit + 1
        for word in words:
            if term in word:
                best = 0
                break
            if limit and abs(len(term)-len(word)) <= limit:
                best = min(best, edit_distance(term, word, limit))
        if best > limit:
            return None
        total += best
    name = norm(item.name)
    return (total, 0 if item.pinned else 1, len(name), name)


@dataclass(frozen=True)
class SearchResult:
    items: list
    mode: str = "literal"
    corrected: str = ""


def search_with_info(items, query, recent=(), limit=40):
    # De-duplicate before scoring so each item can appear only once.
    unique = []
    seen = set()
    for item in items:
        if item.id not in seen:
            unique.append(item)
            seen.add(item.id)

    def collect(scorer, q):
        ranked = [(key, item) for item in unique if (key := scorer(item, q)) is not None]
        ranked.sort(key=lambda pair: pair[0])
        return [item for _, item in ranked[:limit]]

    exact = collect(lambda i, q: rank(i, q, recent), query)
    if exact or not query.strip():
        return SearchResult(exact)
    variants = layout_variants(query)
    for variant in variants:
        matched = collect(lambda i, q: rank(i, q, recent), variant)
        if matched:
            return SearchResult(matched, "layout", variant)
    for candidate in (query, *variants):
        matched = collect(fuzzy_rank, candidate)
        if matched:
            return SearchResult(matched, "fuzzy", candidate)
    return SearchResult([])


def search(items, query, recent=(), limit=40):
    """Compatibility wrapper used by callers that need only the result list."""
    return search_with_info(items, query, recent, limit).items

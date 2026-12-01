#!/usr/bin/env python3
"""
Live GraphQL operation registry for x.com — the query-id scraper.

Why this file exists as its own module: it must run under BOTH interpreters
(`.venv` for the twikit read path, `.venv-write` for twifork writes), so it
imports nothing but httpx and the stdlib.

The old scraper read `https://abs.twimg.com/responsive-web/client-web/*.js` and
matched `queryId:"...",operationName:"..."`. X retired that client: the shell
now points at `x-web/x-web/entry-client-<hash>.js`, the app is code-split into
~1200 content-hashed Vite chunks, and every GraphQL operation is a Relay
artifact that looks like

    params:{id:`Vs4wvILQLHuuofaxvQV6cA`,metadata:{},name:`UserByScreenName`,
            operationKind:`query`,text:null,providedVariables:{...}}

so the pair lives inside `params`, with backtick strings and `metadata:{}`
between the id and the name. Nothing in the bundle says `queryId` any more, and
nothing in the entry chunk names an operation — the artifacts are only in the
lazily imported chunks, which is why a scan of the entry's own asset list finds
zero. The crawl follows both reference styles Vite emits
(`"assets/X.js"` from the entry's chunk map, `"./X.js"` between chunks).

Two hard-won facts about what the ids MEAN, both measured (see
references/x-web-query-ids.md):

* The operation name in the URL is part of the key. A live id under a stale name
  answers 404, so a registry entry is (name, id), never an id alone.
* Newer artifacts do not accept twikit's snake_case variables: `UserByScreenName`
  now demands `screenName`, and Relay-internal booleans such as
  `__relay_internal__pv__…` must be present or the request 422s. So a refreshed
  id is NOT a drop-in replacement for a working one — hence `refresh()` only
  collects, and x_compat retries a 404 with a live id instead of rewriting
  twikit's constants up front.

Cache: `.endpoint_ids.json` at the skill root, shared by both interpreters,
written atomically. A crawl is skipped when the entry bundle is unchanged, so
the cost is one ~11s crawl per X deploy, not per command.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent
REGISTRY_PATH = SKILL_DIR / ".endpoint_ids.json"

HOME_URL = "https://x.com/home"
X_WEB_ROOT = "https://abs.twimg.com/x-web/x-web/"
LEGACY_ROOT = "https://abs.twimg.com/responsive-web/client-web/"

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
HEADERS = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}

CACHE_TTL = 24 * 60 * 60          # re-check the build daily
CACHE_MAX_AGE = 7 * 24 * 60 * 60  # re-crawl even if the build looks unchanged
MAX_FILES = 1200                  # chunks scanned per crawl (measured: ~913)
MAX_WORKERS = 8

ENTRY_RE = re.compile(r"abs\.twimg\.com/x-web/x-web/(entry-client-[\w-]+\.js)")
LEGACY_SCRIPT_RE = re.compile(
    r'src="(https://abs\.twimg\.com/responsive-web/client-web/[^"]+\.js)"')
ASSET_RE = re.compile(r"""["']assets/([\w-]+\.js)["']""")
REL_RE = re.compile(r"""["']\.\.?/([\w-]+\.js)["']""")

# Relay artifact. The name sits within ~240 chars of the id; `metadata:{}` in
# between is why this cannot be a single anchored regex.
ARTIFACT_RE = re.compile(r"params:\{id:`([\w-]{8,40})`")
NAME_RE = re.compile(r"name:`([^`]+)`")

# The retired client-web format, kept as a fallback: if X ever serves the old
# shell again the crawl still works. Pattern order matters — see extract().
LEGACY_PAIRS = (
    re.compile(r'queryId:"([\w-]+)",operationName:"([\w-]+)"'),
    re.compile(r'operationName:"([\w-]+)",queryId:"([\w-]+)"'),
)

# Variables the viewerQuery operation insists on; both are Relay-internal
# feature switches. Measured: absent -> 422 "must be defined", present -> 200.
VIEWER_RELAYS = {
    "__relay_internal__pv__groktabeducationenabledrelayprovider": True,
    "__relay_internal__pv__xclientsfeaturesappviewerisloggedinrelayprovider": True,
}


class RegistryError(RuntimeError):
    pass


def extract(text: str, into: dict) -> dict:
    """Pull every (operationName -> queryId) pair out of one bundle."""
    for match in ARTIFACT_RE.finditer(text):
        name = NAME_RE.search(text[match.end():match.end() + 240])
        if name:
            into.setdefault(name.group(1), match.group(1))
    for index, pattern in enumerate(LEGACY_PAIRS):
        for first, second in pattern.findall(text):
            # pattern 0: (queryId, operationName); pattern 1: the reverse
            operation, query_id = (second, first) if index == 0 else (first, second)
            into.setdefault(operation, query_id)
    return into


def _fetch(client, url: str) -> str | None:
    try:
        response = client.get(url)
        return response.text if response.status_code == 200 else None
    except Exception:
        return None


def scrape(cookies: dict | None = None, max_files: int = MAX_FILES) -> dict:
    """Crawl the live x-web build. Returns {'build', 'pairs', 'scanned', 'mb'}."""
    import httpx

    pairs: dict[str, str] = {}
    scanned = 0
    total_bytes = 0
    started = time.time()

    with httpx.Client(cookies=cookies or {}, headers=HEADERS, timeout=25,
                      follow_redirects=True) as client:
        html = client.get(HOME_URL).text
        entry_match = ENTRY_RE.search(html)
        if not entry_match:
            raise RegistryError("no x-web entry bundle on /home "
                                "(logged out? X serves a stub without cookies)")
        build = entry_match.group(1)

        seen = {build}
        frontier = [(X_WEB_ROOT + build, build)]
        for url in LEGACY_SCRIPT_RE.findall(html):
            if any(key in url for key in ("main.", "vendor.", "ondemand.")):
                name = url.rsplit("/", 1)[-1]
                if name not in seen:
                    seen.add(name)
                    frontier.append((url, name))

        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            while frontier and scanned < max_files:
                batch, frontier = frontier[:MAX_WORKERS * 3], frontier[MAX_WORKERS * 3:]
                futures = {pool.submit(_fetch, client, url): (url, name)
                           for url, name in batch}
                for future in as_completed(futures):
                    url, name = futures[future]
                    text = future.result()
                    scanned += 1
                    if not text:
                        continue
                    total_bytes += len(text)
                    extract(text, pairs)
                    refs = set(ASSET_RE.findall(text)) | set(REL_RE.findall(text))
                    for ref in refs:
                        if ref in seen or scanned + len(frontier) >= max_files * 2:
                            continue
                        seen.add(ref)
                        base = LEGACY_ROOT if "client-web" in url else X_WEB_ROOT
                        frontier.append((base + "assets/" + ref, ref))

    return {"build": build, "pairs": pairs, "scanned": scanned,
            "mb": round(total_bytes / 1e6, 1),
            "ms": int((time.time() - started) * 1000)}


def _read_cache() -> dict:
    try:
        cached = json.loads(REGISTRY_PATH.read_text())
    except (ValueError, OSError):
        return {}
    return cached if isinstance(cached, dict) else {}


def _write_cache(payload: dict) -> None:
    tmp = REGISTRY_PATH.with_suffix(".json.tmp")
    try:
        tmp.write_text(json.dumps(payload))
        os.replace(tmp, REGISTRY_PATH)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass


def _current_build(cookies: dict | None = None) -> str | None:
    """Cheap: one /home request, no crawl. None when the page has no entry."""
    import httpx

    try:
        with httpx.Client(cookies=cookies or {}, headers=HEADERS, timeout=25,
                          follow_redirects=True) as client:
            html = client.get(HOME_URL).text
    except Exception:
        return None
    match = ENTRY_RE.search(html)
    return match.group(1) if match else None


def _pairs_from(cached: dict) -> dict:
    """Fresh table, with ids carried over from earlier builds underneath.

    X renames operations rather than deleting them (`Viewer` -> `viewerQuery`,
    `ExploreSidebar` -> `exploreSidebarQuery`), so a crawl of the current build
    silently loses names that twikit still asks for while their old ids are
    still served. The carried table keeps those, and the fresh build always
    wins on a name collision.

    One live example: `x_extra.py trends` needs `ExploreSidebar`, which no
    current build mentions, and works fine on the id carried from November.
    """
    pairs = dict(cached.get("carried") or {})
    pairs.update(cached.get("pairs") or {})
    return pairs


def load(cookies: dict | None = None, force: bool = False) -> tuple[dict, str]:
    """Return (pairs, status).

    status: 'cached' | 'rebuild' | 'fetched' | 'stale' | 'empty' | 'failed(...)'.
    The build check costs one HTML request; the crawl runs only when the entry
    bundle changed or the cache is a week old.
    """
    cached = _read_cache()
    pairs = _pairs_from(cached)
    age = time.time() - float(cached.get("fetched_at") or 0)
    if not force and pairs and age < CACHE_TTL:
        return pairs, "cached"

    if not force and pairs and age < CACHE_MAX_AGE:
        build = _current_build(cookies)
        if build and build == cached.get("build"):
            cached["fetched_at"] = time.time()
            _write_cache(cached)
            return pairs, "cached"

    try:
        fresh = scrape(cookies)
    except Exception as exc:
        if pairs:
            return pairs, f"stale ({exc})"
        return {}, f"failed ({exc})"
    if not fresh["pairs"]:
        return (pairs, "stale") if pairs else ({}, "empty")

    carried = {name: query_id for name, query_id in pairs.items()
               if name not in fresh["pairs"]}
    _write_cache({
        "fetched_at": time.time(),
        "build": fresh["build"],
        "source": "x-web",
        "scanned": fresh["scanned"],
        "pairs": fresh["pairs"],
        "carried": carried,
    })
    merged = dict(carried)
    merged.update(fresh["pairs"])
    return merged, "rebuild" if pairs else "fetched"


def live_id(operation: str, pairs: dict | None = None, cookies: dict | None = None) -> str | None:
    """Live query id for one operation name, or None."""
    if pairs is None:
        pairs, _ = load(cookies)
    return pairs.get(operation)


def viewer_id(pairs: dict | None = None, cookies: dict | None = None) -> tuple[str, str] | None:
    """(operation name, query id) for the logged-in viewer, or None.

    The operation was renamed Viewer -> viewerQuery when X moved to the
    Relay-artifact client; the legacy name is kept as a fallback.
    """
    if pairs is None:
        pairs, _ = load(cookies)
    for operation in ("viewerQuery", "Viewer"):
        if pairs.get(operation):
            return operation, pairs[operation]
    return None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="x.com GraphQL query-id registry")
    parser.add_argument("--refresh", action="store_true", help="force a full crawl")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--operation", help="print only this operation's id")
    parser.add_argument("--cookies", default=str(SKILL_DIR / "cookies.json"))
    args = parser.parse_args(argv)

    cookies = {}
    path = Path(args.cookies)
    if path.exists():
        try:
            loaded = json.loads(path.read_text())
            cookies = loaded.get("cookies") if isinstance(loaded.get("cookies"), list) else loaded
            if isinstance(cookies, list):
                cookies = {c["name"]: c["value"] for c in cookies}
        except (ValueError, OSError):
            cookies = {}

    pairs, status = load(cookies=cookies or None, force=args.refresh)
    cached = _read_cache()

    if args.operation:
        found = pairs.get(args.operation)
        print(found if found else f"{status}: {args.operation} not in registry",
              file=sys.stdout if found else sys.stderr)
        return 0 if found else 1

    if args.json:
        print(json.dumps({"status": status, "build": cached.get("build"),
                          "pairs": len(pairs), "scanned": cached.get("scanned"),
                          "age_h": round((time.time() - float(cached.get("fetched_at") or 0)) / 3600, 1),
                          "viewer": viewer_id(pairs)}))
        return 0 if pairs else 1

    age_h = (time.time() - float(cached.get("fetched_at") or 0)) / 3600
    carried = len(cached.get("carried") or {})
    print(f"registry: {len(pairs)} operations ({carried} carried from earlier builds), "
          f"status={status}, build={cached.get('build')}, "
          f"age={age_h:.1f}h, scanned={cached.get('scanned')} chunks")
    view = viewer_id(pairs)
    print(f"viewer: {view[0]} {view[1]}" if view else "viewer: MISSING")
    return 0 if pairs else 1


if __name__ == "__main__":
    raise SystemExit(main())

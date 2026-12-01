#!/usr/bin/env python3
"""Probe whether the installed package can build an X-Client-Transaction-Id.

This is the write health check: reads tolerate a placeholder id, writes do not,
so "reads work" proves nothing about the write path.

The id is no longer derived in-process. X moved the web client from
responsive-web/client-web (webpack, chunk map inline in the HTML) to
x-web/x-web (Vite, lazily imported chunks), which removed the ondemand.s entry
twikit's parser reads. Signing is now delegated to X's own generator module,
executed under Node (scripts/txid/txid_sign.js), so the signal is whether that
signer can still find the module in the live bundle.

Usage:
    python scripts/probe_txid_handshake.py [cookies.json]

cookies.json is a flat map: {"auth_token": "...", "ct0": "..."}

Exit codes:
    0  signer healthy (writes are possible)
    1  signer code is stale  -> writes cannot work until txid_sign.js is updated
    2  signer fine, session cookies missing/stale -> refresh cookies and rerun
    3  anything else (inspect by hand)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIGNER = HERE / "txid" / "txid_sign.js"


def _node_ready() -> str | None:
    try:
        out = subprocess.run(["node", "-v"], capture_output=True, text=True, timeout=20)
    except FileNotFoundError:
        return "node is not installed"
    if out.returncode != 0:
        return f"node -v failed: {(out.stderr or '').strip()[:200]}"
    return None


def main() -> int:
    if not SIGNER.exists():
        print(f"signer missing at {SIGNER}")
        return 1
    if not (SIGNER.parent / "node_modules" / "jsdom").exists():
        print(f"jsdom missing under {SIGNER.parent}/node_modules - run: npm i jsdom")
        return 1

    problem = _node_ready()
    if problem:
        print(f"node unavailable: {problem}")
        return 1

    if len(sys.argv) > 1:
        # Hand the signer the exact cookies under test rather than the default.
        os.environ["X_COOKIES"] = str(Path(sys.argv[1]).resolve())

    proc = subprocess.run(
        ["node", str(SIGNER), "POST", "/i/api/graphql/x/CreateTweet"],
        capture_output=True, text=True, timeout=180,
    )
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip().startswith("{")]
    payload = json.loads(lines[-1]) if lines else {}
    stderr = (proc.stderr or "").strip()

    if "txid" in payload:
        tid = payload["txid"]
        # The web client's own fallback on failure is btoa("e:"+error), a short
        # string; a real id is ~94 printable base64 chars.
        if len(tid) >= 60 and not tid.startswith("ZT"):  # btoa("e:") == "ZTo="
            print("signer OK")
            print(f"transaction id: {tid[:40]}... ({len(tid)} chars)")
            return 0
        print(f"signer returned a stub id ({len(tid)} chars): {tid!r}")
        return 1

    print(f"signer FAIL: {payload.get('error') or stderr[:300]}")
    low = (stderr + " " + str(payload.get("error", ""))).lower()
    if "logged" in low or "twitter-site-verification" in low or "us unusable" in low:
        print("=> signing needs a logged-in page: refresh cookies and rerun")
        return 2
    print("=> bundle layout changed: update scripts/txid/txid_sign.js")
    return 1


if __name__ == "__main__":
    sys.exit(main())

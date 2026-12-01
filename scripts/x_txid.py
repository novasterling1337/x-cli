#!/usr/bin/env python3
"""Replace twikit's X-Client-Transaction-Id handshake with X's own signer.

X moved the web client from responsive-web/client-web (webpack, chunk map
inline in the HTML) to x-web/x-web (Vite, lazily imported chunks), which broke
the ondemand.s + KEY_BYTE-index derivation in twikit/twifork: the page no
longer contains the chunk map at all. The generator itself is still served, so
this runs that module under Node instead of reimplementing the algorithm.
"""
import json
import os
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIGNER = HERE / "txid" / "txid_sign.js"
NODE = os.environ.get("X_TXID_NODE", "node")
TIMEOUT = int(os.environ.get("X_TXID_TIMEOUT", "90"))


class TxidError(RuntimeError):
    pass


def sign(pairs, refresh: bool = False) -> list[dict]:
    """Sign a list of (method, path) pairs in one Node call."""
    if not pairs:
        return []
    args = [NODE, str(SIGNER)]
    if refresh:
        args.append("--refresh")
    for method, path in pairs:
        args.extend([method, path])
    proc = subprocess.run(args, capture_output=True, text=True, timeout=TIMEOUT)
    out = [ln for ln in proc.stdout.splitlines() if ln.strip().startswith("{")]
    if not out:
        raise TxidError(
            f"signer produced no output (rc={proc.returncode}): "
            f"{(proc.stderr or '').strip()[:400]}"
        )
    results = []
    for line in out:
        try:
            results.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    if proc.returncode != 0 and not any("txid" in r for r in results):
        raise TxidError((proc.stderr or "").strip()[:400] or f"signer rc={proc.returncode}")
    return results


def transaction_id(method: str, path: str) -> str:
    """Sign one method+path, e.g. ('POST', '/i/api/graphql/<id>/CreateTweet')."""
    result = sign([(method, path)])[0]
    if "txid" not in result:
        raise TxidError(result.get("error") or "no txid in signer output")
    return result["txid"]


def set_user_agent(ua: str | None) -> None:
    """Sign with the same client string the request itself will use.

    The signing keys are scraped from a page fetch, and X ties the resulting id
    to the session and client that fetched it. A mismatch is what the write gate
    reads as automation, so this is not cosmetic.
    """
    if ua:
        os.environ["X_TXID_UA"] = ua


def prime_page(html: str) -> Path:
    """Hand the signer a page fetched through the caller's own transport.

    Better than letting the signer fetch it: same TLS fingerprint, same proxy,
    same cookies as the write that follows.
    """
    path = Path(os.environ.get("X_TXID_HTML", str(HERE / "txid" / "page.home.html")))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
    os.environ["X_TXID_HTML"] = str(path)
    return path


async def prime_from_client(client, url: str = "https://x.com/home") -> Path:
    """Fetch the signing page with the client's own http session."""
    headers = {"user-agent": getattr(client, "_user_agent", "") or os.environ.get("X_TXID_UA", "")}
    response = await client.http.get(url, headers=headers)
    html = response.text
    if len(html) < 50000 or "twitter-site-verification" not in html:
        raise TxidError(f"signing page looks logged out ({len(html)} bytes)")
    return prime_page(html)


def patch_twikit(client=None) -> bool:
    """Point twikit's ClientTransaction at the Node signer.

    Pass the client to inherit its User-Agent. Returns False when twikit is not
    importable, so callers on a read-only venv can skip it instead of failing.
    """
    try:
        from twikit.x_client_transaction.transaction import ClientTransaction
    except Exception:                                   # noqa: BLE001 - optional dep
        return False

    if client is not None:
        set_user_agent(getattr(client, "_user_agent", None))

    async def no_handshake(self, session=None, headers=None):   # noqa: ANN001
        # Nothing to fetch: signing is delegated to the browser bundle, which
        # reads the page it needs itself. Publishing it as inited keeps
        # twikit's own guard from re-running this on every request.
        self._inited = True

    def generate(self, method=None, path=None, response=None, key=None,      # noqa: ANN001
                 animation_key=None, time_now=None):
        return transaction_id(method or "GET", re.sub(r"\?.*$", "", path or "/"))

    ClientTransaction.init = no_handshake
    ClientTransaction.generate_transaction_id = generate
    ClientTransaction.reset = lambda self: None
    return True


if __name__ == "__main__":
    import sys
    sys.exit(0 if transaction_id(*sys.argv[1:3]) else 1)

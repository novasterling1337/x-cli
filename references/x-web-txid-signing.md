# Signing `X-Client-Transaction-Id` on the x-web bundle

X refuses mutating requests that do not carry a valid `X-Client-Transaction-Id`. Reads do
not require one. Every "the session is fine but posting is refused" bug on this skill
traces back to that asymmetry.

## What X serves now

The web client moved from `abs.twimg.com/responsive-web/client-web/*` (webpack, chunk map
inlined in the HTML as `,<id>:"ondemand.s"`) to `abs.twimg.com/x-web/x-web/*` (Vite, ES
modules). Consequences, all measured on a logged-in `/home`:

- The page carries **no chunk map**: `ondemand` and `webpack` appear **0 times** in ~150KB.
- It embeds one external script: `entry-client-<hash>.js` (a `<script>` inline bootstrap).
- The txid generator is a **lazily imported** chunk, pulled in by an interceptor in an app
  chunk: `oc(){return dc??=M(()=>import('./<GEN>.js').then(e=>e.default()),__vite__mapDeps([0]))}`.
  At the time of writing `<GEN>` was `CBWjEv2k.js` (~31KB, obfuscator.io).
- The generator's default export is a **factory**: `await m.default()` returns the signer,
  which is then called as `signer(pathWithoutQuery, method)` and returns ~94 base64 chars.
- The page still carries what the algorithm needs: `<meta name="twitter-site-verification">`
  (the key) and the `loading-x-anim` SVGs (the animation frames). Only the byte indices
  moved into the JS, which is why reimplementing beat re-parsing.

So twikit's `get_indices()` raises `InvalidSession` ("logged-out page shell", "no webpack
manifest") on a perfectly valid session. twifork 2.4.0 has the same code and the same
failure.

## How this skill signs

`scripts/txid/txid_sign.js` (Node + jsdom) runs X's own generator instead of
reimplementing the algorithm — the algorithm survives every rotation, the obfuscated
constants do not have to be reverse-engineered.

1. Fetch `/home` (cookies from `cookies.json`, UA from `X_TXID_UA`), cached 15 min at
   `scripts/txid/page.home.html` and keyed by UA.
2. Download `entry-client-*.js` (cached in `scripts/txid/entry/`), take the asset names it
   references, and scan them in batches for the chunk containing
   `x-client-transaction-id`; read the generator name out of the lazy import next to it.
   The result is cached in `entry/resolved.json` keyed by entry filename, so a deploy that
   keeps the same entry costs nothing and a new entry re-resolves automatically.
3. Load the page into jsdom, hand the module Node's `crypto` (jsdom's `Crypto` has no
   `subtle`, and the bundle needs `crypto.subtle.digest`), import the generator, call the
   factory, sign each `(method, path)` pair.
4. Print one JSON line per pair: `{"method","path","txid"}` or `{"...","error"}`.

`scripts/x_txid.py` is the Python side: `sign()`, `transaction_id()`, `prime_page()`,
`prime_from_client()`, `patch_twikit(client)`. It replaces `ClientTransaction.init` with a
no-op and `generate_transaction_id` with a call to the Node signer, so twikit keeps
building the request while X signs it.

## Two things the signature alone does not fix

Measured on one account, one afternoon, same cookies, `CreateTweet` with an impossible
`reply_to` so nothing can publish:

| Configuration | Code | What it actually was |
|---|---|---|
| placeholder txid, plain `get_client()` | `344` | no signature. Reads as "daily send limit"; it is not. |
| Node-signed, plain httpx, signer's UA ≠ request UA | `226` | signature present, transport/UA inconsistent |
| Node-signed, `impersonate="chrome124"`, page fetched **through that client** | `385` | gate open, only the bogus reply refused |

Two rules follow:

- **Sign and post from the same client.** `build_client()` primes the page via
  `x_txid.prime_from_client(client)` so the keys come from the same TLS fingerprint, proxy
  and cookies as the write. A page fetched by a different transport is not interchangeable.
- **Keep the UA honest.** `patch_twikit(client)` copies `client._user_agent` into the
  signer. `Client()` defaults to a Safari 17.5 string; `build_client()` uses
  `impersonate="chrome124"`, so the signer must not fetch as Chrome 124 while the request
  says Safari.

Whether `226` was cleared by impersonation, by same-transport priming, or by the UA match
was not isolated: all three changed between the `226` and the `385`. Do not quote one of
them as the cause without re-testing.

## Verification ladder

```bash
.venv-write/bin/python scripts/probe_txid_handshake.py   # 0 = signer can sign, no write
.venv-write/bin/python scripts/x_write_probe.py          # 0 = 385, gate open (ONE attempt)
.venv-write/bin/python scripts/x_post.py --dry-run ...   # 0 = right backend chosen
.venv-write/bin/python scripts/x_write_twifork.py whoami # reads through the write client
```

`probe_txid_handshake.py` exit codes: `0` healthy, `1` bundle layout changed (update
`txid_sign.js`), `2` needs a logged-in page (refresh cookies), `3` inspect by hand.

## When it breaks

| Symptom | Cause | Fix |
|---|---|---|
| `could not locate the generator chunk through the entry asset list` | the entry no longer lists app chunks, or the lazy-import shape changed | open `scripts/txid/entry/resolved.json`, find the chunk containing `x-client-transaction-id` by hand, update the two regexes in `loadBundle()` |
| `signer produced no output (rc=1) Cannot find module 'jsdom'` | dependencies missing after a re-clone | `cd scripts/txid && npm i jsdom` |
| `TypeError: Cannot read properties of undefined (reading 'digest')` | jsdom's `crypto` was used instead of Node's | the harness must `Object.defineProperty(window,'crypto',{value:globalThis.crypto})` |
| id is 2-4 chars, or starts with `ZT` | that is `btoa("e:"+error)`, X's own fallback | read the error, do not send the id |
| `226` persists with a fresh signature | transport, UA or proxy differ from the page fetch | prime through the same client, align `X_TXID_UA` |
| `344` with a fresh signature | an actual send cap, or a limiter tripped by repeated probes | stop; do not retry, each attempt feeds the same gate |

Signing keys are per session and per UA. After swapping cookies, the TTL cache can keep
serving keys from the previous session — pass `--refresh` (or run
`x_txid.sign(..., refresh=True)`) when the id starts being refused after a cookie change.

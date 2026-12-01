---
name: x-cli
description: Full-featured X/Twitter toolkit — read, search, post, interact, DMs, lists, polls, trends. Cookie auth, proxy support, no API keys needed.
homepage: https://github.com/ignsoftwarellc/x-cli
metadata: {"clawdbot":{"emoji":"𝕏","requires":{"python":">=3.10","pip":["twikit"]}}}
---

# x-cli

Full-featured X/Twitter toolkit for OpenClaw agents. Powered by [twikit](https://github.com/d60/twikit) — no API keys required, cookie-based auth.

## When to Use

Use for anything that touches X/Twitter on behalf of this user's account: reading a specific tweet or thread, a user's latest tweets, home or For You timeline, mentions, replies, bookmarks, notifications, trends, followers, user search, keyword or operator search, plus the write side (post, reply, quote, like, retweet, bookmark, follow, DM). Also use it when a request names an `@handle` and wants its recent posting activity.

Not for authenticated X access you do not have: if `cookies.json` is missing, say so and ask the user (see Auth) instead of substituting a web search or a scrape.

## Setup

Get the skill onto the machine one of two ways:

- **From the repo (preferred: complete, and updatable with `git pull`):**
  ```bash
  git clone https://github.com/novasterling1337/x-cli ~/.hermes/profiles/miles/skills/x-cli
  ```
- **Through the Hermes hub** (installs into `<HERMES_HOME>/skills/x-cli`) — pin a commit SHA, not `main`:
  ```bash
  hermes skills install https://raw.githubusercontent.com/novasterling1337/x-cli/<sha>/SKILL.md
  ```
  Two traps, both seen on a real install: only files under `references/ templates/ scripts/ assets/ examples/` that this SKILL.md names EXPLICITLY are copied, so `scripts/x_utils.py` arrives only because Setup names it and `config.example.json` / `README.md` / `LICENSE` never do; and a branch-tip URL (`/main/SKILL.md`) can serve a STALE cached SKILL.md for minutes after a push — the fetch gets `x-cache: HIT` while `curl` on the same URL gets the new bytes, which is how a 13-file install with no `x_utils.py` happens. Pin the SHA, then `ls scripts/x_utils.py` to confirm.

Then, from the skill directory:

```bash
cd ~/.hermes/profiles/miles/skills/x-cli
python3 -m venv .venv && .venv/bin/pip install -r scripts/requirements.txt
.venv/bin/python scripts/x_auth.py check
```

### The write backend (second interpreter, REQUIRED for posting)

twikit 2.3.3 **cannot post at all** — it cannot build an `X-Client-Transaction-Id`
(`Couldn't get KEY_BYTE indices`) and X refuses unsigned mutations, which is why reads
work perfectly while every write is refused. twifork 2.4.0 has the same dead derivation
(X moved the web client to `x-web` and stopped shipping the webpack chunk map it parses),
so the id is now produced by running X's own signer module under Node: `scripts/x_txid.py`
plus `scripts/txid/`. twifork still owns the write requests themselves, and it installs a
module ALSO named `twikit`, so it cannot live in `.venv` without clobbering the pinned
2.3.3 the read path and `x_compat.py` depend on. Use a second interpreter:

```bash
cd ~/.hermes/profiles/miles/skills/x-cli
.venv/bin/python -m venv .venv-write
.venv-write/bin/pip install "twifork[impersonate]==2.4.1"   # 2.4.1: x-web signer + page-header fix
cd scripts/txid && npm i jsdom && cd ../..
.venv-write/bin/python scripts/probe_txid_handshake.py    # -> signer OK
.venv-write/bin/python scripts/x_write_twifork.py whoami   # -> {"screen_name": ...}
```

`scripts/x_post.py` detects `.venv-write` and delegates every write to
`scripts/x_write_twifork.py`; with no `.venv-write` present it falls back to the old
twikit path, so a host that skips this step behaves exactly as before. `--dry-run` shows
which backend would send. `.venv-write/` and `scripts/txid/node_modules/` are gitignored.

Signing needs Node >= 18 and jsdom (installed above). Without them every write fails
before it is sent, with the reason in `x_txid.TxidError`; reads are unaffected. Details,
the failure modes and the verification ladder: `references/x-web-txid-signing.md`.

`python3` must be >= 3.10 (twikit's floor; some macOS systems are older). The pinned
twikit 2.3.3 installs and runs on CPython 3.11 through 3.14 — verified on 3.11.15 and
3.14.4.

`config.json` is OPTIONAL — only a proxy or credential login needs it; `cookies.json`
alone is a complete install (a missing config.json used to abort every command, which
made the hub install path unusable). `config.example.json` in the repo is the template
when you do want one; it is NOT needed to run anything.

Install into the skill's own venv so the host interpreter stays untouched, then run EVERY script with that venv's python. A bare `python scripts/...` picks up the host `python3`, and every script imports twikit through `x_utils`, so it dies with `ModuleNotFoundError: No module named 'twikit'` before doing anything.

Every script needs its siblings on the import path, and CPython only adds the *script's*
own directory — so invoke them as `scripts/<name>.py` from the skill root (or any cwd),
never by copying a single script somewhere else.

Substitute `.venv/bin/python` for `python` in every command below (or `source .venv/bin/activate` once per shell).

### Auth

Credentials live in `cookies.json` beside SKILL.md (path configurable via `cookies_file`). Format is a flat name/value map, nothing else:

```json
{"auth_token": "...", "ct0": "..."}
```

twikit 2.x `set_cookies` passes the parsed JSON straight to `httpx.Cookies.update`, so the Cookie-Editor export shape (an array of `{name, value, domain, ...}` objects) is NOT accepted. `auth_token` and `ct0` are the two that matter.

- Prefer cookies over username/password: `config.json` stores a password in plaintext, and twikit's login flow trips X CAPTCHAs.
- Never hunt the user's local browser cookie stores on your own. Chrome/Arc cookies are Keychain-encrypted on macOS and reading them needs an interactive unlock. Ask the user to paste the two values. Extraction steps per browser are in `references/auth-setup.md`.
- `x_auth.py check` only reports whether `config.json` and the cookie file EXIST; its "check" is not a liveness probe. For liveness run `.venv/bin/python scripts/x_extra.py user-info <known-handle>`: real profile data back means the cookies are alive. `whoami` reads the user id through the GraphQL `viewerQuery` operation, which rotates independently of the session, so a `404 {"errors":[{"code":34}]}` there is a retired operation to refresh and never evidence that the cookies died.
- Cookies are a live account session, so treat them as expiring: when a read fails, re-run that GraphQL probe before concluding anything about the script or the target account.

Full auth recipe, including what to do when a task arrives before any of this exists: `references/auth-setup.md`.

## Commands

### Read (`x_read.py`)
```bash
python scripts/x_read.py tweet <url-or-id>              # Read a tweet
python scripts/x_read.py user <username> --count 5       # User's tweets
python scripts/x_read.py timeline --count 20             # Home timeline (Following)
python scripts/x_read.py foryou --count 20               # For You timeline
python scripts/x_read.py thread <url-or-id>              # Read thread
python scripts/x_read.py replies <url-or-id> --count 20  # Replies to a tweet
python scripts/x_read.py mentions --count 10             # Your mentions
python scripts/x_read.py highlights <username>           # User's highlights
python scripts/x_read.py search-user "query" --count 10  # Search users
```

**`--count` is a page shave, not pagination.** Every read command slices ONE page
(`tweets[:count]`), so `--count 60` still returns ~20 rows on a real account. To build a
larger corpus, drain the `Result`: `res = await client.search_tweet(...)` then loop
`res = await res.next()`, de-duplicating by `id`. For a user's own last N posts
INCLUDING replies, use `x_search.py "from:<handle>"` (search returns replies, `user`
does not) with that loop. A helper script must live in `scripts/` because `x_utils` is
imported from the script's own directory, not the cwd.

**`mentions` is scoped to the account whose cookies are loaded.** It searches
`@me -from:me`, so a tag of any OTHER handle is invisible from this session no matter
what query you pass. Detecting mentions of a second account needs that account's own
`cookies.json`, and it is the only reliable trigger for a reply bot on a separate handle.

### Articles (`x_article.py`)
```bash
python scripts/x_article.py <tweet-url-or-id>             # title + full body
python scripts/x_article.py <tweet-url-or-id> --json      # id,title,preview,length,text
```
An X Article is a long-form post behind `/i/article/<id>`. The tweet itself carries
only a t.co link to it, and `x_read.py tweet` returns the one-line teaser. The body
comes back on `TweetDetail` ONLY when the request sends the article field toggles
(`withArticleRichContentState`, `withArticlePlainText`) alongside their feature flags,
so a reader that skips them sees an article-less tweet and reports an empty post.
Two traps: the `/i/article/<id>` page is a JS shell that redirects to login (no HTML
or reader-service path works), and the article id is a DIFFERENT number from the tweet
id, so feed the script the status URL and let it use the tweet id. `base.get` on that
GraphQL URL answers a bare 403 with an empty body — go through `gql_get`.

### Search (`x_search.py`)
```bash
python scripts/x_search.py "query" --count 10
python scripts/x_search.py "from:zerohedge gold" --count 5
python scripts/x_search.py "hermes agent" --product Top   # what traveled, not just what's new
```
`--product` is `Latest` (default) or `Top`. This matters: `Top` returns the high-engagement
tweets in a niche, `Latest` returns whatever was just posted, most of it with zero likes.

### Post (`x_post.py`) — confirm with user first! Never post, reply, DM, or delete on your own initiative, and never infer consent from a read request.

Writes are sent by `scripts/x_write_twifork.py` under `.venv-write` (twifork 2.4.0 +
`impersonate="chrome124"`); see Setup. Same commands, same flags:

**Quote the text in SINGLE quotes in a shell.** `--dry-run` prints the exact string that
would be sent — check it. A double-quoted `"...under $10..."` reaches X as `under 0`,
because the shell expands `$1` and silently eats the digit. That is a publish-time bug with
no error attached to it. A draft carrying its own apostrophe (`didn't`) cannot be
single-quoted either, and escaping quoted copy by hand is how a character goes missing: when
the text contains apostrophes, quote marks, `$` or backticks, skip the shell and call the
script from `execute_code` with an argv list, so the bytes arrive untouched —
`subprocess.run(["<skill>/.venv/bin/python", "scripts/x_post.py", "reply", ID, text],
capture_output=True, text=True)`. The same call makes the `--dry-run` pass and `len(text)`
one line each.
```bash
python scripts/x_post.py tweet "text"                    # Post tweet
python scripts/x_post.py tweet "text" --media ID1 ID2    # With media
python scripts/x_post.py tweet "text" --dry-run           # Preview only
python scripts/x_post.py reply <id> "text"                # Reply
python scripts/x_post.py quote <id> "text"                # Quote tweet
```

A write is only done when the SERVER agrees. After any mutation (post, reply,
quote, like, retweet, bookmark, follow, DM), read the target back
(`x_read.py tweet <id> --json`, or the parsed tweet's `favorited` / `retweeted` /
`favorite_count`) and check the value changed. A mutation printing
`✅ Liked tweet ...` only proves the request left the client.

**Before proposing the official paid API as the fix for a refused write**, read
`references/x-api-official-posting.md`. It is per-request priced ($0.015 a post, $0.200
if the text contains a URL anywhere), quote posts are Enterprise-only on self-serve,
replies are only permitted when the account was summoned, and API posts carry your
app's source label. Standalone posts and comments are the containers it can actually
take over; quotes are not.

### Drafting post copy (quotes, replies, originals)

When asked for variations of a post, the deliverable is drafts the user can pick, not prose:

- **Read the target post first** (`x_read.py tweet`, falling back to `thread`), and draft
  against its actual text. Drafting from the URL's presumed vibe produces copy that
  argues with a post nobody wrote.
- **A reply target is half the context — walk the chain.** Take the target's `reply_to`
  parent, `x_read.py replies <parent> --json` for what the counterparty already asked,
  and your own earlier turns. A thread where you already answered the first question and
  they came back asking for something concrete (a written note, a number, a list) is a
  different deliverable than another opinion paragraph; drafting against only the last
  tweet restates what you already said.
- **When a draft claims recent work, rebuild the facts from primary records, not memory.**
  `scripts/recent_work_log.sh 14` dumps the user's own requests from the Hermes state DB,
  `gh search prs --author <handle> --created ">=<date>"` covers shipped PRs from any cwd
  (`gh pr list` needs a git repo, and `repository` is not a valid `--json` field — use
  `url`), `hermes cron list` shows the standing jobs, and a repo's `git log --since`
  shows commits. Then GENERALIZE: a category plus its rough shape is usable copy; a
  hostname, client name, CVE id, IP, or internal path is the user's to disclose, not the
  draft's. "Patching remote boxes over ssh" lands; "patched nuc13 to 8.4.11" does not.
- **Say when the ask is unpaid content work.** A vendor, agency, or tooling account
  requesting a "field note", "workload breakdown", or case study is sourcing marketing
  copy. Present the drafts, then flag it in one line and recommend agreeing to a note
  rather than an attributed case study unless the user wants the reach. The honest-limits
  list (what you still would not hand the model) is what makes such a note credible —
  it is the part a vendor's own post cannot contain, so offer it as the strongest angle.
- **One angle per variation, and name the angle** in the reply (verify-the-claim,
  contrarian, personal, implication, one-liner). Two drafts making the same point is one
  draft with extra steps.
- **Count characters with a tool and print the count beside each draft.** 280 is a HARD
  cap on this write path, posts and replies alike, and a Premium subscription does not
  lift it: the `CreateTweet` mutation refused a 386-char reply from a Premium account
  with `186` ("needs to be a bit shorter"). Draft to 280 even when the user says the
  limit does not apply to them, and when they ask for a longer body, say once that the
  long-form version has to go up in the X UI rather than through this backend. A quoted
  post's text does not consume the 280, so quote-tweet copy can use all of it. **A URL
  counts as 23 characters no matter how long it is**, so a link post that measures 260
  raw is about 160 by X's count. Measure both, print the weighted one first, and never
  cut a fact out of a link post because the raw length or a plain character checker says
  it is over: `len(re.sub(r"https?://\S+", "x"*23, text))`. The compose box agrees with
  the weighted number, so a link post that reads "285 chars" in a raw count still fits.
- **Adopt the user's framing and their exact terms.** If they describe their setup as one
  system, do not split it into "two instances" or any other structure they did not name,
  even where the underlying facts support it — a reframe reads as a correction of their
  own account of their work. Same for vocabulary: when they swap a term ("credential
  exposure audit" for "credential hygiene"), that phrase goes into the next draft and
  every later variant verbatim. When they hand you a table or list of their own work,
  treat its rows as the content: keep their counts, and pick the row with the most
  judgment in it as the hook instead of inventing categories.
- **Never invent facts, numbers, quotes, or personal history** to make a draft land.
  First-person claims the user did not supply are things they must own — flag which
  drafts assert something about them so they can cut or edit it.
- **Voice:** direct, specific, sharp; no hashtags, no emoji spam, no corporate or
  thought-leadership register. A draft with no real position is not worth offering.
  For anything written as this account the canonical rules are already on disk and win
  over this bullet: `~/.hermes/profiles/miles/skills/social-media/x-skills/references/`
  holds `voice-rules.md` (house style, hard NOs, length, anti-patterns) and
  `voice-profile.md` (the @mariodian fingerprint, what is mechanical vs judgment). Read
  them instead of re-deriving the voice from scratch, then gate every draft with the
  executable checker the promoter pipeline uses:
  ```python
  import sys; sys.path.insert(0, "/Users/nova/.hermes/profiles/miles/scripts")
  from xkit.voice import check_option
  check_option(text)   # [] when clean, else labels: chars over 280, em dash, semicolon, hashtag, AI tells
  ```
  It reports and never rewrites, so fix the text yourself until the count and the flags
  move. House style is zero em dashes, zero en dashes, zero semicolons, zero hashtags
  (stricter than the bundle's generic one-per-tweet allowance), lowercase brand names,
  capital `I` in anything substantive, and a median length near 120 chars.
- **Plain beats lyrical.** Short declarative sentences, concrete specifics, ordinary
  words. No metaphor, no simile, no rhetorical flourish, no em-dash cadences. When this
  user says "less prosaic", the fix is cutting the imagery — not the length, not the
  opinion. A flat statement or a one-line joke beats a clever construction, and a
  metaphor in a tweet reads as effort where the user wanted a reaction.
- **When the user supplies a format, produce variations IN that format.** A paste like
  `Me: "..."` / `<name>: "..."` is the requested shape of the deliverable, not a theme
  to write prose about: keep speaker labels, quote marks and line order identical across
  every variation, and vary the punchline only.
- **Say which variation is structurally strongest, and why, in one line each.** The pick
  is part of the deliverable; five equal drafts with no judgment pushes the choice back
  onto the user.
- **Drafting is free; publishing never is.** Present the drafts and stop. Posting,
  quoting, replying or DMing one requires the user naming the draft.
- **Scheduling an approved draft** for a posting window instead of publishing inline:
  `references/miles-board-scheduling.md` — the board's task-note contract, the
  slot table, and the arming gate that silently swallows the post when it is off.
  A note filed for a later window is a PUBLISH path, not a draft: when the user asks
  for options without naming one, file it in the Backlog column with `Option` unset
  and only set `todo` after they name a letter.
- **Read the target tweet before drafting against it** (`x_read.py tweet <url-or-id>
  --json`) — a quote draft is written from the source's actual text, and the source's
  claim is not yours to amplify unchecked. When the user's own wording overstates what
  the source supports, offer the narrower version as one of the options and say which
  drafts inherit the overreach, instead of silently rewriting their voice.
- **Release announcements** for the user's own product (a version bump read from GitHub
  releases) have their own recipe, and it is read BEFORE drafting rather than after:
  `references/release-announcements.md` covers verifying
  the technical claim against the tag diff, checking the store listing version before
  claiming availability, folding several versions under the latest tag, and the shapes to
  offer. Two rules carry over into every other draft: a post whose text contains a URL is
  billed at the URL tier, so name paths without a domain unless the link is the point, and
  one option in the set should cost the user something.

### Interact (`x_interact.py`)
```bash
python scripts/x_interact.py like <tweet>        # Like
python scripts/x_interact.py unlike <tweet>      # Unlike
python scripts/x_interact.py retweet <tweet>     # Retweet
python scripts/x_interact.py unretweet <tweet>   # Undo retweet
python scripts/x_interact.py bookmark <tweet>    # Bookmark
python scripts/x_interact.py unbookmark <tweet>  # Remove bookmark
python scripts/x_interact.py follow <username>   # Follow
python scripts/x_interact.py unfollow <username> # Unfollow
python scripts/x_interact.py delete <tweet>      # Delete tweet
python scripts/x_interact.py mute <username>     # Mute
python scripts/x_interact.py unmute <username>   # Unmute
python scripts/x_interact.py block <username>    # Block
python scripts/x_interact.py unblock <username>  # Unblock
```

### DMs (`x_dm.py`)
```bash
python scripts/x_dm.py send <username> "message"  # Send DM
python scripts/x_dm.py inbox --count 10            # Read inbox
```

### Extra (`x_extra.py`)
```bash
python scripts/x_extra.py trends                              # Trending
python scripts/x_extra.py trends --category news               # Category trends
python scripts/x_extra.py bookmarks --count 10                 # List bookmarks
python scripts/x_extra.py notifications --count 10             # Notifications
python scripts/x_extra.py user-info <username>                 # User profile
python scripts/x_extra.py followers <username> --count 20      # Followers
python scripts/x_extra.py following <username> --count 20      # Following
python scripts/x_extra.py upload <filepath>                    # Upload media
python scripts/x_extra.py schedule <timestamp> "text"          # Schedule tweet
python scripts/x_extra.py poll "A" "B" "C" --duration 1440    # Create poll
python scripts/x_extra.py list-create "name" --private         # Create list
python scripts/x_extra.py list-add <list-id> <username>        # Add to list
python scripts/x_extra.py list-remove <list-id> <username>     # Remove from list
python scripts/x_extra.py list-tweets <list-id> --count 20     # List tweets
```

### Auth (`x_auth.py`)
```bash
python scripts/x_auth.py check    # Check auth status
python scripts/x_auth.py whoami   # Current user
python scripts/x_auth.py login    # Login (uses config.json)
```

## Output
All commands: plain text by default, `--json` for structured JSON. Global flags
work before OR after the subcommand (`x_read.py user mariodian --json` and
`x_post.py tweet "hi" --dry-run` both parse), so quote the documented forms as-is.

### JSON fields (`--json`)
One object per line, from `format_tweet` in `scripts/x_utils.py`:
`id, user, name, text, created_at, url, retweet_count, favorite_count,
reply_count, quote_count, bookmark_count, view_count, media, reply_to`.

Engagement counts come from the twikit Tweet object. twikit hands `view_count` back
as a numeric STRING; `tweet_to_data` coerces it to int, so `--json` emits one type on
both the twikit and the raw-payload path. It is absent for some older tweets — treat a
missing value as unknown, not zero. **If a consumer reports one of these fields as
unavailable, read `format_tweet` before believing it:** the counts live on the
object and this mapping is the only thing exposing them, so an omission here looks
exactly like a platform limitation to everything downstream.

**`--json` framing is not uniform — parse defensively.** `x_read.py` and
`x_search.py` emit one object per line (streamable); `x_extra.py user-info` prints
a single pretty-printed object across many lines. A line-scanning parser gets the
first and silently returns nothing for the second, so try `json.loads` on the whole
stdout first and fall back to per-line. Reads also print human notices (`No replies
found.`) on the same stream — skip any line that is not a JSON object.

**`pinned_tweet_ids` is a STUB, not data.** `x_compat.py`'s `_USER_LEGACY_DEFAULTS`
hardcodes `'pinned_tweet_ids_str': []`, so every user object reports zero pins whether
or not the account has one, and `UserTweets` pin entries are dropped by the parser.
NEVER infer "this account has no pinned tweet" from an empty `pinned_tweet_ids` — that
claim is always false-able. Either ask the account owner, or read the profile in a
logged-in browser. Verified failure: a profile audit reported "no pin" for an account
that had one pinned, and the wrong verdict drove the top recommendation.
Photo/avatar and banner ARE real: `profile_image_url` and `profile_banner_url` come
through intact, and the banner URL's path segment is the upload timestamp
(`/profile_banners/<user_id>/<unix_ts>`), which is the only way to date a stale header.

Treat these key names as a contract: bundles and wrappers consume them, and a
renamed or dropped key breaks them with no error at all.

### Media & Reply Context
- Tweets with images/videos include media URLs in output (`🖼️` / `🎥`)
- Replies include `↩️ Reply to:` link to the original tweet
- Agent can fetch media URLs with `web_fetch` and analyze with vision

## twikit compatibility shim

`scripts/x_compat.py` monkeypatches twikit at import time and is imported by
`x_utils.py` before any `Client` is constructed. It is REQUIRED on the current
x.com frontend: without it every command dies with
`Exception: Couldn't get KEY_BYTE indices`. Five things:

1. `X-Client-Transaction-Id` derivation. twikit looks for an `ondemand.s` webpack
   mapping in the x.com HTML; X no longer ships one. Reads accept a placeholder id,
   so the derivation is skipped on the read path. Writes do NOT accept it, and they
   must not go through this shim: `x_write_twifork.build_client()` replaces
   `ClientTransaction` with a real signer (`scripts/x_txid.py`,
   `references/x-web-txid-signing.md`).
2. Live GraphQL query ids. twikit's hardcoded `queryId`s eventually 404
   (`code: 34`). `scripts/x_qids.py` crawls X's current client build and caches
   `{operationName: queryId}` in `.endpoint_ids.json` (keyed by entry bundle,
   shared by both interpreters). It REPLACES the scraper that read
   `responsive-web/client-web/*.js`: that client is gone, and the pairs now live
   inside Relay artifacts in ~1200 content-hashed chunks
   (`references/x-web-query-ids.md`). Cache by NAME, not just by id: the file is
   read by commands outside the shim (trends needs `ExploreSidebar`, `x_article`
   needs `TweetDetail`), and a fresh crawl of the current build no longer mentions
   some of those names. So it holds two tables — `pairs` from the live build,
   `carried` for names the build dropped but X still serves. Overwriting `carried`
   breaks `trends` with no error anywhere near the change.
3. Live ids are applied per call, not up front. `refresh_query_ids()` only warms
   the registry; it no longer rewrites `Endpoint` constants, because the registry's
   ids belong to a newer client generation that renamed operations (`Viewer` ->
   `viewerQuery`) and changed variables (`screen_name` -> `screenName`, plus
   required `__relay_internal__pv__…` switches). Overwriting a working id buys a
   `422`. Instead `_patch_gql_live_id_retry` swaps in the registry id only after X
   answers `404`, and lets a following `422` surface as the real drift it is.
4. Payload normalizers. Refreshed ids return the newer model (`core`/`avatar`, no
   `legacy`), which `User.__init__`/`Tweet.__init__` reject. The shim synthesizes
   the legacy object and pads every indexed key, so old and new shapes both parse.
5. GET-to-POST fallback. `SearchTimeline` answers 404 to GET and 200 to POST; a
   `NotFound` on a GraphQL GET is retried as POST.
6. `Client.user_id` via the graph viewer operation instead of the retired v1.1
   `account/settings.json` (this is what un-broke `whoami` and `mentions`). The
   operation is `viewerQuery` now, and it needs two Relay switches echoed back.

## Command status (verified against the live account)

| Command | State |
| --- | --- |
| `x_auth.py check`, `whoami` | `check` only reports file presence. `whoami` rides the `viewerQuery` operation, renamed from `Viewer`; if it 404s again, `python scripts/x_qids.py --operation viewerQuery` says whether the registry still knows it |
| `x_read.py tweet/user/timeline/foryou/thread/replies/mentions/highlights/search-user` | works |
| `x_search.py` | works (via the POST fallback) |
| `x_extra.py user-info/followers/following/trends/bookmarks/notifications` | works |
| `x_dm.py inbox` | works (via v1.1 `dm/inbox_initial_state.json`) |
| `x_interact.py like` and other writes | `like` verified end to end: `favorite_count` 0 -> 1 and `favorited: true` on re-read. Other writes follow the same GraphQL mutation path but are unexercised, and posting/DMing/deleting still needs explicit user consent |

Three commands are implemented differently from what their names imply, because
twikit had no working path:

- `tweet`/`thread`/`replies` fetch through `scripts/x_tweet_fetch.py`, not
  `client.get_tweet_by_id` directly. twikit's `tweet_from_data` indexes
  `core.user_results` unconditionally, and X varies that shape between identical
  requests (author block withheld / nested visibility wrapper), so a bare call
  raises `KeyError: 'user_results'` on some reads of a tweet that read fine a
  minute earlier. `fetch_tweet_data()` retries, then parses the raw
  `TweetDetail` payload into the same dict schema (`x_utils.tweet_to_data`), so
  output and `--json` keys are identical on both paths.
- `replies`/`thread` drain the `Result` attached to the tweet (`tweet.replies`
  + `Result.next()`); twikit 2.3.3 has no `client.get_tweet_replies`.
- `mentions` searches `@me -from:me` instead of `get_notifications("Mentions")`,
  which X answers empty while mentions clearly exist.
- `trends` uses GraphQL `ExplorePage` (falling back to `ExploreSidebar`) instead
  of the retired v1.1 `guide.json`, whose 404 made twikit retry itself into a
  `RecursionError`. X no longer sends per-trend tweet counts, so trends show the
  name plus domain context (e.g. `Pentagon [Politics · Trending]`).

## Installing on another machine

The repo is the source of truth, so install from it instead of copying files around:

```bash
git clone https://github.com/novasterling1337/x-cli ~/.hermes/profiles/miles/skills/x-cli
cd ~/.hermes/profiles/miles/skills/x-cli
python3 -m venv .venv && .venv/bin/pip install -r scripts/requirements.txt
cp <your-cookies.json> .                          # auth_token + ct0, see Auth
.venv/bin/python scripts/x_auth.py whoami
.venv/bin/python scripts/smoke_test.py            # 17 read-only checks
```

Updating that host: `git -C ~/.hermes/profiles/miles/skills/x-cli pull`. `cookies.json`, `config.json`,
`.venv/` and `.endpoint_ids.json` are all gitignored, so a pull never touches the session
or the local environment. `cookies.json` is a live account session, not a config file:
wherever it lands, treat it as a credential.

Pin twikit: the shim in `x_compat.py` targets 2.3.3's parsers, and
`scripts/requirements.txt` enforces it. Without Homebrew/pyenv, a uv-managed interpreter
works: on macOS that is usually
`~/.local/share/uv/python/cpython-3.1x-macos-aarch64-none/bin/python3.1x` (whatever the
system `python3` is, it must be >= 3.10).

Installed hosts: this Mac, and `nova@macmini` (uv CPython 3.11.15).

### Sharing one install across Hermes profiles

A named agent profile gets X access by symlinking, never copying:

```bash
ln -s ~/.hermes/profiles/miles/skills/x-cli ~/.hermes/profiles/<slug>/skills/x-cli
```

One venv, one `cookies.json`, one rotation point. A copy forks the live session
credential and the two then drift. Both resolvers used by consuming bundles
(`<HERMES_HOME>/skills/x-cli`, then `~/.hermes/profiles/miles/skills/x-cli`) hit the same
directory through the link, so a profile's reads and writes are the SAME account
as the main one — say that out loud when wiring it, and keep the per-post
approval gate intact.

Verify THROUGH that profile's home, because the point is its resolution order,
not yours:

```bash
cd ~/.hermes/profiles/<slug>/skills/x-cli && .venv/bin/python scripts/x_auth.py whoami
# write path, no side effect: the bundle's own poster must answer mode=xcli
cd <bundle> && echo '{"kind":"post","draft_text":"routing check","dry_run":true}' \
  | env HERMES_HOME=~/.hermes/profiles/<slug> ./.venv/bin/python scripts/x_cli_poster.py post
```

Availability is not enough on its own: a profile can ship a second X skill (an
API-key CLI, a scraper) whose friendly description wins the routing while its own
credentials are unset, so the call dead-ends and reads as "X is broken". Prove
which backend answered (`read_client()` type, `active_backend()`) and give that
profile a standing rule naming x-cli — full procedure: the `hermes-agent` skill's
`installing-skill-bundles` reference, Step 7.

**The link direction is the ownership record.** Whoever holds the real directory owns
edits; every other profile is a consumer. Decide it from evidence, not from where the
clone happens to sit: list the profiles' cron jobs and see which lane actually posts. A
skill whose every caller and every scheduled job lives in one profile belongs to that
profile.

**This directory cannot be relocated with `mv`.** It carries two interpreters
(`.venv`, `.venv-write`) and `scripts/txid/node_modules`, and all three bake absolute
paths in. Moving it means recreating them at the destination
(`python3 -m venv .venv && .venv/bin/pip install -r scripts/requirements.txt`, then the
`.venv-write` recipe above, then `npm i jsdom`), so treat a move as an outage window for
posting, not a file operation.

**The second resolver dies in a move.** Consuming bundles look at
`<HERMES_HOME>/skills/x-cli` and then at a hardcoded `~/.hermes/profiles/miles/skills/x-cli`. After a
relocation the fallback is gone, so callers that run outside a profile-aware cron (a bare
`python3` from a scripts dir, where `HERMES_HOME` is unset) must be given
`X_CLI_SKILL_DIR` pointing at the new location. `xcli_client.find_x_cli()` reads that
variable first.

**Audit for duplicates before handing it over.** `diff -rq` a profile's copy against the
canonical one: byte-identical means delete the copy, since two copies of one cookie jar
is two answers to "whose session expired". A second, differently-shaped X skill in the
same profile (an `xurl` CLI, a scraper) is not a duplicate to delete but IS a routing
competitor, and its description will win a model's pick — name x-cli explicitly there.

**Commit and push before the ownership flips.** Curators write into this tree
concurrently and it can be dirty without you touching it; `git status --porcelain` first,
and commit their edits under their own message so the new owner starts from a clean,
pushed tip.

## When a command fails anyway

Everything above works today, so a failure now means one of these, in order:

1. Expired session. Cookies are a live login; a 401/403 on a command that used to
   work means re-auth, not a bug. Confirm with `x_extra.py user-info <handle>`.
2. A rotated operation. If a GraphQL call returns `404 {"errors":[{"code":34}]}` even
   after the retry patched a registry id in, X does not serve that operation under
   that name any more. Ask the registry what it has:
   `python scripts/x_qids.py --operation <Operation>` (`--refresh` to re-crawl). The
   source is the Relay-artifact table inside the `x-web/x-web` chunks — there are no
   `/i/api/graphql/<id>/<Operation>` pairs in any `main.*.js` any more. A retry that
   answers `422 GRAPHQL_VALIDATION_FAILED` means the operation was renamed and its
   variables changed; a query id cannot fix that, the call itself has to move.
3. v1.1 endpoints that X still serves can be user-agent sensitive: `dm/inbox_
   initial_state.json` answers 404 to twikit's user agent and 200 to a browser
   one, with identical cookies.

Do NOT reach for a real `X-Client-Transaction-Id` as a first move when only reads fail:
reads accept the placeholder indefinitely. It is the FIRST thing to check when a WRITE is
refused while reads work — unsigned writes come back as `344` or `226`, which reads like a
quota or an automation flag and is neither. Run `scripts/probe_txid_handshake.py` (signer
health, no write) and then `scripts/x_write_probe.py` (one write attempt, `385` = open).

4. `KeyError: 'user_results'` from twikit's `tweet_from_data`. X varies the payload
   shape between identical requests (author block withheld, visibility wrapper), so
   `get_tweet_by_id` succeeds on one call and dies on the next for the SAME tweet.
   Always read through `scripts/x_tweet_fetch.py` (`fetch_tweet_data`,
   `get_tweet_resilient`), which retries and then parses the raw `TweetDetail`
   payload. Do not patch twikit inside `.venv` — the next `pip install -r
   requirements.txt` wipes it — and do not add a new bare `client.get_tweet_by_id`
   call to a command.

5. A WRITE is refused while every read works. First confirm the backend: `.venv-write/bin/python
scripts/x_write_twifork.py whoami` must answer, and `x_post.py --dry-run` must say "via
twifork" — on twikit 2.3.3 alone, writes cannot work and never will. X answers the mutation with HTTP 200 and
a numeric `errors[0].code`; the code is the classifier, the message prose is not.
`385` means the gate accepted the write and only the target was bad; `226` means the
anti-automation gate is armed on that write path (measured: quotes refused while a
plain write still reached 385); `344` means a write quota is gone, including a rolling
limiter tripped by several attempts in a few minutes. Diagnose by copying the
`CreateTweet` variables with an impossible `reply_to` so nothing can publish — run
`scripts/x_write_probe.py` (once, never in a loop, since each probe feeds the same
gate). Before changing the schedule to fix a `226` (random jitter, "posts at the same
minute daily"), read the recorded publish timestamps — a first-attempt refusal in a
fresh window cannot be caused by second-scale regularity, and the cheap-cadence
reasoning is in the reference's "Before blaming the schedule". Full code table, ordering,
and the scheduler rules that follow from it (park on
226/344/429/32, one attempt a day on a code with no policy, never spend a per-task
retry budget on a session gate, retry a silent drop only across ticks):
`references/x-write-refusals.md`.

6. A WRITE is refused and nothing was sent. The `InvalidSession: x.com returned the
   logged-out page shell ... no webpack manifest` message is gone from this skill, because
   nothing here runs twikit's handshake any more. If another tool shows it, it is blaming
   the cookies for a page that never had a webpack chunk map: fetch `https://x.com/home`
   with the same cookies and a browser UA and read the title. `Home / X` with no login form
   means the session is alive and the derivation is the broken half; a login form means the
   cookies really are dead.
   Measured order of the three refusal codes on this write path, same account, same
   afternoon: **no signature → `344`**, **signed but plain-httpx transport under a
   mismatched UA → `226`**, **signed, `impersonate="chrome124"`, page fetched through that
   same client → `385`** (open). So `344` is not a daily cap and `226` is not an account
   flag until the signature and the transport have been ruled out — check
   `scripts/probe_txid_handshake.py` first, then `scripts/x_write_probe.py` once.

## Mention-triggered reply bots

When the ask is "detect that my account tagged a bot account, and reply under that
comment", the detection question and the reply question have different answers.

- **Detection, free path: poll `mentions`.** It is a working poll primitive, and the only
  cost of over-polling is X's browser-session limits, not API credits. Measured on a live
  account: five back-to-back `x_read.py mentions` calls at ~6s spacing returned in 1-2s
  each with no 429, so a 5-minute cadence (~15 requests per 15 minutes) sits comfortably
  under the search ceiling. A 1-minute cadence does not.
- **Keep a watermark, not a seen-set.** Store the highest handled tweet id in a state
  file and reply keyed to that tweet's id, so the answer lands under the comment rather
  than as a stray post. Re-read the target after the write — a reply that printed a
  success line has not been verified.
- **The account is the fragile part, not the rate limit.** A fresh handle whose entire
  activity is polling plus replies to one person is exactly what X's automation
  heuristics are built to find, and a suspension is not something a slower poll fixes.
  Age the account, give it a profile and independent activity, and keep the reply scope
  narrow before pointing automation at it. Say this when proposing the design, because
  the cost comparison makes it look free.
- **Detection, paid path:** `/2/users/{id}/mentions` is an Owned Read at $0.001 per
  resource and being tagged by the author is the documented summon, so the reply is the
  $0.010 tier. Costs and the push alternative: `references/x-api-official-posting.md`.
- Do not propose scraping a web search for the handle as a third option — search results
  lag, miss replies, and return the mention without the tweet id the reply needs.

## Keeping it working

- `scripts/smoke_test.py` — runs the whole command surface and prints PASS/FAIL
  per command (`.venv/bin/python scripts/smoke_test.py --tweet <id>`, plus
  `--like <id>` to exercise and verify the write path). Run it after ANY change to
  `x_compat.py`, `x_utils.py`, or a script's argument handling: shared changes
  regress unrelated commands, so a fix is not done until the whole list is green.
  The read battery is not sufficient on its own — also run `trends`, `whoami` and
  `x_article <known-id>` by hand, because those three consume the shared
  `.endpoint_ids.json` table by name and the smoke list has not always covered them.
  A BARE run is read-only (17 checks; the post check is `--dry-run`), so run it
  without asking for approval. Only `--like <id>` mutates the account — leave that
  one out unless the user has approved liking a specific tweet.
- `references/x-web-query-ids.md` + `scripts/x_qids.py` — where X's GraphQL query
  ids actually live now (Relay artifacts in ~1200 `x-web/x-web` chunks), why a live
  id is not a drop-in for twikit's, and which failures an id can and cannot fix.
- `references/twikit-drift-repair.md` — how to find the operation that replaced a
  retired one, probe it raw, locate a moved payload field, and decide between
  normalizing and reimplementing.
- `references/x-write-refusals.md` + `scripts/x_write_probe.py` — classify a refused
  post by X's numeric code, and probe the write gate without any chance of publishing.
- `references/x-api-official-posting.md` — what the official paid API costs per post,
  its self-serve restrictions (quote is Enterprise-only, replies need a summon), and
  why no batched thread write exists in either the API or the GraphQL surface.
- `references/twikit-fork-landscape.md` + `scripts/probe_txid_handshake.py` — whether the
  installed twikit build can WRITE at all (probe it, never infer from reads working),
  which maintained forks exist and which to skip, and when swapping the base library
  beats maintaining the shim. Read this before telling the user a library is abandoned
  or recommending a fork: verify from the GitHub/PyPI APIs, and trust the PyPI
  `upload_time` over the tag date.

## Proxy (optional)
Set `"proxy": "http://user:pass@host:port"` in config.json.

## This install is a git working copy

`~/.hermes/profiles/miles/skills/x-cli` is a clone of `novasterling1337/x-cli` — a maintained fork of
`ignsoftwarellc/x-cli` (kept as the `upstream` remote). It is the canonical source: edit
here, verify with `scripts/smoke_test.py`, then commit and push. `README.md` documents the
fork's changes relative to upstream, and the repo is public so any other Hermes host can
clone it.

Nothing in Hermes rewrites THIS copy: the skill is not in `.bundled_manifest` (so
`hermes update` never re-seeds it) and it is not in the hub's `lock.json`, with
`hermes skills list --source hub` not listing it either (18 hub-installed skills, none of
them x-cli), so `hermes skills check` / `update` ignore it. Where it IS hub-installed (a
fresh `hermes skills install` on another host writes a lock entry with a `content_hash`),
`hermes skills update` skips skills whose local content no longer matches that hash —
which a `cookies.json` or `.venv/` in the directory immediately makes true — and the only
way past it is `--force`, which rmtree-replaces the directory and would take `.git` with
it. So on every host: `git pull`, or reinstall from a new pinned SHA.

`cookies.json` is a live X session and is gitignored, along with `config.json` and the
per-host `.endpoint_ids.json`. Never `git add -f` them, and never let a cookie value reach
a commit, an issue, or a chat reply.


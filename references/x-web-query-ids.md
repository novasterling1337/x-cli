# Where GraphQL query ids live now (x-web Relay artifacts)

`scripts/x_qids.py` is the scraper. This file is the anatomy: what X ships, how
to find the registry, and which failures are ids and which are not. Everything
here was measured against the live site on 2026-12-01.

## The old target is gone, and so is its shape

The retired client was `responsive-web/client-web`, webpack, with
`queryId:"…",operationName:"…"` literals in `main.*.js` and `vendor.*.js`. X now
serves `x-web/x-web`, a Vite build:

```
https://x.com/home
  └─ <script type="module" src="…/x-web/x-web/entry-client-CE1_pBqY.js">
       └─ 107 chunk refs as "assets/<hash>.js"
            └─ each chunk imports siblings as "./<hash>.js"
```

Measured on that build: `entry-client` is 300 KB, has **zero** occurrences of
`ondemand`, `webpack`, `x-client-transaction-id` or `queryId`, and names no
GraphQL operation at all. Walking the whole graph (1,201 chunks, 48 MB) yields
**~780 operations**; the entry alone yields none. A crawl that only reads the
entry's asset list is therefore useless, and so is any regex looking for
`queryId`.

Same root cause, same day, as the transaction-id work in
`x-web-txid-signing.md`: one migration broke both handshakes.

## The registry is Relay artifacts

Each operation is a compiled Relay artifact, minified but structurally plain:

```js
params:{id:`Vs4wvILQLHuuofaxvQV6cA`,metadata:{},name:`UserByScreenName`,
        operationKind:`query`,text:null,providedVariables:{…}}
```

Two details that cost time:

- The strings are **backticks**, so any `"Operation"` search misses them.
- `metadata:{}` sits between the id and the name, so a regex that forbids `}`
  between them matches nothing. Match `params:\{id:` and then look ~240 chars
  ahead for `name:`.

Names come in two generations in the same table:

| Kind | Example | Note |
| --- | --- | --- |
| Legacy names, new ids | `CreateTweet`, `HomeTimeline`, `UserByScreenName`, `TweetDetail` | same name twikit uses |
| Renamed to camelCase | `viewerQuery` (was `Viewer`), `exploreSidebarQuery` (was `ExploreSidebar`), `userFollowersQuery` (was `Followers`) | 59 of twikit's 68 endpoints |

## The name in the URL is part of the key

```
GET /i/api/graphql/J_M1adx1YTk1iyQ36BXBNQ/HomeTimeline     -> 422 GRAPHQL_VALIDATION_FAILED
GET /i/api/graphql/J_M1adx1YTk1iyQ36BXBNQ/SearchTimeline   -> 404 [] (empty body)
```

A live id under a stale name is a 404, indistinguishable from a dead id. So the
registry stores `(name, id)` pairs and the retry swaps both halves together.

## A live id is not a drop-in replacement

This is the trap. The new generation of operations takes **camelCase variables
and Relay's own switches**:

```
GET …/Vs4wvILQLHuuofaxvQV6cA/UserByScreenName  variables={"screen_name":"mariodian"}
  -> 422 {"message":"must be defined","path":["variable","screenName"]}
GET …/kMyzOUfNQjxHwJvcoQbLxg/viewerQuery       variables={"withCommunitiesMemberships":false}
  -> 422 {"message":"must be defined","path":["variable","__relay_internal__pv__groktabeducationenabledrelayprovider"]}
  then the same, naming …viewerisloggedinrelayprovider
GET …/kMyzOUfNQjxHwJvcoQbLxg/viewerQuery       variables={…"+ both switches as true}
  -> 200  data.viewer.user_results.result.rest_id
```

Because of that, overwriting twikit's baked ids is a regression, not a repair:
its baked ids are still served for the calls it makes, with its snake_case
variables. `refresh_query_ids()` therefore only warms the cache, and
`_patch_gql_live_id_retry` substitutes an id **only after a 404**.

Same-day evidence, from `scripts/` with `Endpoint.USER_BY_SCREEN_NAME` pointed at
a bogus id:

```
note: UserByScreenName 404ed on its baked query id; retrying with the registry id
RESULT: raised TwitterException status: 422 … "path":["variable","screenName"]
```

The retry fired and the operation refused the old variables — which is the whole
argument for not rewriting constants up front.

## Carried ids

X renames operations rather than deleting them, and the ids of renamed ones keep
working. So the cache keeps two tables:

- `pairs` — what the current build's artifacts say (always wins)
- `carried` — names the build no longer mentions, kept from earlier crawls

Concrete case: `ExploreSidebar` is gone from the build, but its November id still
answers, and `x_extra.py trends` / `Client.get_trends` depend on it. A crawl that
dropped carried names silently broke trends; this is why the table exists.

## Cost

Full crawl: 1,201 chunks, 48 MB, ~15 s at 8 threads. Cached read: 34 ms. The
cache is keyed by the entry bundle name, so the crawl happens once per X deploy
— a daily build check is a single `/home` request, and a re-crawl is forced only
if the entry name changed or the cache is a week old.

## What the registry cannot do

- Rename an operation back. If the 422 insists on a variable twikit does not
  send, the call site has to change; no id helps.
- Bring back a retired operation. `SearchTimeline` has no artifact in the build,
  so if its baked id ever dies there is nothing to swap in — the search call
  itself would have to move to whatever the current client uses
  (`SearchByRawQuery` is the likely successor; unverified).
- Say whether an id died. Only a request does that. That is why repair is a
  retry and not a startup rewrite.

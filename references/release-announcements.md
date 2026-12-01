# Release announcements for the user's own products

Trigger: "write a release text for X about <product> <version>", "announce the new
version", or any ask that turns release notes into a post. The product is the user's,
so the copy ships on their account and every technical claim in it is theirs.

## Sources of truth, in this order

1. `gh api repos/<owner>/<repo>/releases --jq '.[] | {tag_name, published_at, body}'` —
   what the release already says went out, and the version history to anchor on.
2. `gh api repos/<owner>/<repo>/compare/<older>...<newer> --jq '.commits[] | .commit.message'`
   and `... --jq '.files[] | .filename'` — what actually changed. The release body is a
   summary written after the fact: it paraphrases, and it hides the detail that makes a
   post sound like a person.
3. The changed module at the tag, because that is where the concrete detail lives:
   ```bash
   gh repo clone <owner>/<repo> /tmp/<name> -- --depth 1 --branch <tag>
   ```
   Cheap, and it turns "the provider was fixed" into "the client was pointed at
   `/zen/go/v1` and sent no session header", which is a line only this product could have.

A technical sentence in the post must be checkable in the diff or the tag source. When
it is not, cut the sentence rather than softening it. Verifying also protects against the
release body being wrong, which happens when the note was generated from commit subjects.

## Distribution before availability

A tag is not a rollout. Check the actual channel before writing anything a reader could
act on: `web_extract` the store/marketplace listing and read its Version and Updated
fields. Store review lags the tag by hours to days, so "out now", "in the store" or
"update today" is a false claim until the listing shows that version.

Two honest ways out: say nothing about availability (safe, and usually best), or state
that the store still serves the previous version. The second costs the user something,
which is what makes a release post read as written by a person.

**Check every channel, not the primary one.** A product shipping to two stores has two
independent review queues, and they diverge: one serves the new tag while the other still
serves the previous one. Read each listing's Version field before writing a line that
names a version, then either avoid naming one or state the split. The split is good copy
— "firefox already has it, chrome web store is still on <older> until review clears" is a
fact only the author can write, and it is the honest form of "out now".

## Merging several versions under the latest

When the ask is to merge, the post belongs to the newest tag only:

- Fold the older releases' user-visible fixes into the same list of facts.
- Never print the older version number. It only tells readers they missed something.
- Order the facts by user impact, not by version or by diff order.
- Leave out what the diff is mostly made of: refactors, new tests, release tooling,
  skill files, dependency bumps. They are the bulk of the changeset and none of the post.

The old version's fixes still count as content. Dropping them because their tag is not
the headline one loses half the release.

## Shapes to offer

Offer two to four, in different shapes rather than four variations of one:

- **One post with everything**, at or under 280. The default when the ask is "a release
  text": it is what a person pastes.
- **A one-paragraph tighter version**, for the case where the long one buries the best fact.
- **One that costs the user something** — a self-deprecating description of the bug
  ("was pointed at the wrong base url"), "nothing new to click", a count of fixes. Every
  option set carries one, because a set where none of them would make the author pause is
  filler.
- **A thread** only when exact endpoints, paths or numbers have to be named, one fact per
  post, each able to stand alone.

Report the character count beside each option and say which one is strongest and why in
one line. The pick is part of the deliverable.

## Cost while drafting

A post whose text contains a URL is billed at the URL tier, roughly an order of
magnitude more than a plain post. X linkifies anything that parses as a domain. Write
endpoint and repo paths without a scheme or host (`/inference/go/openai/v1`, not
`example.ai/inference/openai/v1`) unless the link is the point of the post, and say so
when handing over drafts that could be edited either way.

When the links ARE the point ("a post with links to both stores"), the URL tier is simply
the cost of that post, so do not fight it. Do count by X's rule: every URL is 23
characters however long it is, so a draft carrying two store links reads 250+ raw and
about 160 by X's count. Report both numbers and do not trim a feature to satisfy a raw
count.

## Trimming without dropping a feature

An over-cap draft loses words, not facts. Compress clauses before cutting features:
"so every call failed", "instead of a skip count", "the answer came back and". Keep the
version, the path, the noun. A 330-char draft reached 273 entirely by clause compression,
with all four fixes intact.

Every option is run through the voice checker before it is shown; a draft that is over
280 or carries an em dash never reaches the user. For a link post the checker's length
flag is a raw count, so judge the weighted count instead.

## When the gate is closed

The account's daily send cap can be used up at the moment the approved post is ready. Try
the publish, and if X answers `344`, say plainly that the post is unsettled and hand the
exact approved text back paste-ready in the same reply, next to any other drafts the task
owns. A blocked publish is not licence to reword the draft the author picked, and not a
reason to keep retrying through the same gate.

#!/usr/bin/env python3
"""x-cli article — read an X Article (the /i/article/<id> long-form post).

Usage:
  python x_article.py <tweet-url-or-id | article-url-or-id>
  python x_article.py <target> --json
  python x_article.py <target> --markdown      write full body to stdout as markdown

Why this is a separate command: an Article is NOT part of TweetDetail's default
payload. The tweet only carries a t.co link to /i/article/<id>, and the body is
returned only when the request sends the article field toggles
(`withArticleRichContentState`, `withArticlePlainText`) plus their feature flags.
Without them the response is a normal, article-less tweet and every downstream
reader reports an empty post. The /i/article/<id> page itself is a JS shell that
redirects to login, so there is no HTML path to scrape.
"""

import argparse
import asyncio
import json
import re
import sys

from x_utils import get_client, run, normalize_argv

# Field toggles that actually make X return the article body on TweetDetail.
FIELDS = {"withArticlePlainText": True, "withArticleRichContentState": True}
FEATURES = {
    "withArticleRichContentState": True,
    "withArticlePlainText": True,
    "withArticleSummaryText": True,
    "withArticleVoiceOver": True,
    "articles_preview_enabled": True,
    "responsive_web_twitter_article_tweet_consumption_enabled": True,
    "responsive_web_twitter_article_seed_tweet_detail_enabled": True,
    "longform_notetweets_consumption_enabled": True,
    "withPayments": True,
    "withAuxiliaryUserLabels": True,
    "withCommunity": True,
    "withVoice": True,
}
VARIABLES = {
    "referrer": "tweet",
    "with_rux_injections": False,
    "rankingMode": "Relevance",
    "includePromotedContent": False,
    "withCommunity": True,
    "withQuickPromoteEligibilityTweetFields": True,
    "withBirdwatchNotes": True,
    "withVoice": True,
}


def extract_id(target: str) -> str:
    for pattern in (r"/status/(\d+)", r"/article/(\d+)"):
        m = re.search(pattern, target)
        if m:
            return m.group(1)
    return target


def _find_article(obj):
    if isinstance(obj, dict):
        article = obj.get("article")
        if isinstance(article, dict) and "article_results" in article:
            return article["article_results"]["result"]
        for value in obj.values():
            found = _find_article(value)
            if found:
                return found
    elif isinstance(obj, list):
        for value in obj:
            found = _find_article(value)
            if found:
                return found
    return None


def _blocks_to_markdown(state):
    out = []
    for block in (state or {}).get("blocks", []):
        text = block.get("text", "")
        kind = block.get("type", "unstyled")
        if kind == "header-one":
            text = f"# {text}"
        elif kind == "header-two":
            text = f"## {text}"
        elif kind == "header-three":
            text = f"### {text}"
        elif kind == "unordered-list-item":
            text = f"- {text}"
        elif kind == "ordered-list-item":
            text = f"1. {text}"
        elif kind == "blockquote":
            text = f"> {text}"
        if text.strip():
            out.append(text)
    return "\n\n".join(out)


async def fetch_article(client, tweet_id):
    # twikit's baked TweetDetail id, not .endpoint_ids.json: the registry now
    # carries the *new-generation* id, which expects camelCase variables, while
    # this call sends twikit's legacy ones. The baked id is still live, and if it
    # ever 404s the GQL retry patch swaps in the registry id per call.
    from twikit.client.gql import Endpoint

    url = Endpoint.TWEET_DETAIL
    variables = dict(VARIABLES, focalTweetId=str(tweet_id), tweetId=str(tweet_id))
    # gql_get, not base.get: it sends the X-Client-Transaction-Id placeholder
    # that this endpoint requires. A raw base.get answers 403 with an empty
    # body even with perfectly valid cookies.
    response = await client.gql.gql_get(
        url, variables, FEATURES, extra_params={"fieldToggles": FIELDS}
    )
    payload = response[0] if isinstance(response, tuple) else response
    if not isinstance(payload, dict):
        payload = payload.json()
    article = _find_article(payload)
    # The URL may point at /i/article/<id> instead of a status; the tweet id and
    # the article id are different numbers, so retry is the caller's job.
    return article


async def main(args):
    client = await get_client()
    article = await fetch_article(client, extract_id(args.target))
    if not article:
        print(
            "❌ no article in payload (not an Article tweet, or the tweet was "
            "deleted)",
            file=sys.stderr,
        )
        raise SystemExit(2)

    body = article.get("plain_text") or _blocks_to_markdown(article.get("content_state"))
    data = {
        "id": article.get("rest_id"),
        "title": article.get("title"),
        "preview": article.get("preview_text"),
        "length": len(body),
        "text": body,
    }
    if args.json:
        print(json.dumps(data, ensure_ascii=False))
    elif args.markdown:
        print(f"# {data['title']}\n\n{body}")
    else:
        print(f"# {data['title']}\n({data['length']} chars)\n\n{body}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Read an X Article")
    parser.add_argument("target", help="tweet URL/id or /i/article/<id> URL")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    parser.add_argument("--markdown", action="store_true", help="Markdown body only")
    run(main(parser.parse_args(normalize_argv(sys.argv[1:]))))

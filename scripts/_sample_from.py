#!/usr/bin/env python3
"""Sample a user's tweets+replies with pagination; emit JSONL.

Usage: python scripts/_sample_from.py <handle> <pages>
"""
import asyncio
import json
import sys

import x_utils


async def main():
    handle = sys.argv[1].lstrip("@")
    pages = int(sys.argv[2]) if len(sys.argv) > 2 else 6
    client = await x_utils.get_client()
    res = await client.search_tweet(f"from:{handle}", "Latest")
    seen = set()
    out = []
    for p in range(pages):
        for t in res:
            tid = getattr(t, "id", None)
            if not tid or tid in seen:
                continue
            seen.add(tid)
            out.append(t)
        try:
            res = await res.next()
        except Exception:
            break
        if not res:
            break
        await asyncio.sleep(1.5)

    for t in out:
        d = {
            "id": t.id,
            "created_at": str(getattr(t, "created_at", "")),
            "text": t.text,
            "likes": t.favorite_count,
            "replies": t.reply_count,
            "reposts": t.retweet_count,
            "quotes": getattr(t, "quote_count", None),
            "views": t.view_count,
            "reply_to": getattr(t, "reply_to", None),
            "is_quote": bool(getattr(t, "quoted_tweet", None)),
            "media": bool(getattr(t, "media", None)),
            "url": f"https://x.com/{handle}/status/{t.id}",
        }
        print(json.dumps(d, ensure_ascii=False))


asyncio.run(main())

#!/usr/bin/env python3
"""Set explicit Travis approval on selected posts in a week draft file.

Run only after Travis has explicitly approved those specific posts.
This script does not schedule, publish, or call the Postiz API.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path


def atomic_write_json(path: Path, value: object) -> None:
    path = Path(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="." + path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(value, out, indent=2, ensure_ascii=False)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass


def approve_posts(draft: dict, post_ids: set[str], approved_at: str) -> list[str]:
    posts = draft.get("posts")
    if not isinstance(posts, list):
        raise ValueError("Draft is missing a posts array")
    found: set[str] = set()
    approved_ids: list[str] = []
    for post in posts:
        if not isinstance(post, dict):
            continue
        pid = post.get("id")
        if pid in post_ids:
            found.add(pid)
            post["approved"] = True
            post["approved_by"] = "travis"
            post["approved_at"] = approved_at
            approved_ids.append(pid)
    missing = sorted(str(x) for x in (post_ids - found))
    if missing:
        raise ValueError("Post ids not found in draft: " + ", ".join(missing))
    return approved_ids


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("week_file", type=Path, help="Path to a *_week.json draft")
    ap.add_argument("post_ids", nargs="*", help="Post ids to approve")
    ap.add_argument("--all", action="store_true", help="Approve every post in the file")
    args = ap.parse_args()

    if args.all == bool(args.post_ids):
        ap.error("Give post ids, or --all, but not both")

    if not args.week_file.is_file():
        ap.error(f"File not found: {args.week_file}")

    draft = json.loads(args.week_file.read_text(encoding="utf-8"))
    posts = draft.get("posts")
    if not isinstance(posts, list):
        ap.error("Draft is missing a posts array")

    if args.all:
        post_ids = {p.get("id") for p in posts if isinstance(p, dict) and p.get("id")}
        if not post_ids:
            ap.error("No post ids found in draft")
    else:
        post_ids = set(args.post_ids)

    approved_at = datetime.now(timezone.utc).isoformat()
    try:
        approved_ids = approve_posts(draft, post_ids, approved_at)
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1

    quality_not_passed = [
        p.get("id")
        for p in posts
        if isinstance(p, dict) and p.get("id") in post_ids and p.get("quality_passed") is not True
    ]

    atomic_write_json(args.week_file, draft)
    summary = {
        "ok": True,
        "week_file": str(args.week_file),
        "approved_count": len(approved_ids),
        "approved_ids": approved_ids,
        "approved_by": "travis",
        "approved_at": approved_at,
        "quality_passed_not_true": quality_not_passed,
        "scheduled": False,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if quality_not_passed:
        print(
            "Note: approved posts with quality_passed not True will still not be scheduled.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

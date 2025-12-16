#!/usr/bin/env python3
"""Migration script: move existing top-level reply messages into parent message's
`replies` array.

Usage:
  cd backend
  ./myenv/bin/python scripts/migrate_replies.py --dry-run
  ./myenv/bin/python scripts/migrate_replies.py        # to perform changes

Behavior:
- Finds documents in the messages collection where `reply_to` is not null.
- For each such document (candidate reply):
  - Attempts to resolve its `reply_to` value to a parent message:
    * If `reply_to` parses as an ObjectId, use that as parent _id.
    * Else, fallback to find parent by `conversation_id` + `content` == reply_to.
  - If parent found and the reply is not already nested under parent, push a
    reply object into parent's `replies` array and delete the top-level reply
    document.

This script is destructive when run without --dry-run: it will delete the
original top-level reply documents after moving them inside the parent.
Make a DB backup before running in production.
"""

import argparse
import os
import sys
from bson import ObjectId

# Ensure the repository root (backend/) is on sys.path so `import app.*` works
# when this script is executed directly (e.g. `python scripts/migrate_replies.py`).
THIS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(THIS_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from app.db import get_db
from app.config import MESSAGES_COLLECTION
from pprint import pprint


def migrate(dry_run: bool = True):
    db = get_db()
    col = db[MESSAGES_COLLECTION]

    # Find candidate reply documents that are top-level
    cursor = col.find({"reply_to": {"$ne": None}})
    moved = 0
    skipped = 0
    for doc in cursor:
        doc_id = doc.get("_id")
        conv = doc.get("conversation_id")
        reply_to = doc.get("reply_to")

        # Build the reply object to push into parent
        reply_obj = {
            "_id": doc_id if isinstance(doc_id, ObjectId) else ObjectId(),
            "sender_id": doc.get("sender_id"),
            "user": doc.get("user"),
            "content": doc.get("content"),
            "timestamp": doc.get("timestamp"),
        }

        # Resolve parent
        parent_obj = None
        # try ObjectId first
        try:
            parent_oid = ObjectId(reply_to)
            parent_obj = col.find_one({"_id": parent_oid})
        except Exception:
            # fallback: find by conversation_id and content == reply_to
            parent_obj = col.find_one({"conversation_id": conv, "content": reply_to})

        if not parent_obj:
            print(f"[MIGRATE] parent not found for reply {doc_id} reply_to={reply_to}")
            skipped += 1
            continue

        parent_id = parent_obj["_id"]

        # Check if reply already nested (by content & sender & timestamp)
        already_nested = False
        for r in parent_obj.get("replies", []):
            if r.get("content") == reply_obj["content"] and r.get("timestamp") == reply_obj["timestamp"] and r.get("sender_id") == reply_obj["sender_id"]:
                already_nested = True
                break

        if already_nested:
            print(f"[MIGRATE] reply {doc_id} already nested under parent {parent_id}; deleting top-level copy")
            if not dry_run:
                col.delete_one({"_id": doc_id})
            moved += 1
            continue

        print(f"[MIGRATE] moving reply {doc_id} into parent {parent_id}")
        if not dry_run:
            res = col.update_one({"_id": parent_id}, {"$push": {"replies": reply_obj}})
            if getattr(res, "matched_count", 0) == 0:
                print(f"[MIGRATE] WARNING: failed to push reply into parent {parent_id}")
                skipped += 1
                continue
            # delete the original top-level reply
            col.delete_one({"_id": doc_id})
        moved += 1

    print(f"Done. moved={moved}, skipped={skipped}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Migrate top-level replies into parent message replies array")
    parser.add_argument("--dry-run", action="store_true", help="Don't perform writes; only show what would change")
    args = parser.parse_args()
    print("Running migration (dry_run=%s)" % args.dry_run)
    migrate(dry_run=args.dry_run)

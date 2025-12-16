import asyncio
from typing import List
from bson import ObjectId
from app.db import db
from app.config import MESSAGES_COLLECTION


class MessageRepository:
    def __init__(self):
        self.col = db[MESSAGES_COLLECTION]

    async def create(self, data: dict) -> str:
        """Save message to MongoDB.

        If `data` contains `reply_to` we attempt to push the reply into the
        parent message's `replies` array. `reply_to` may be either a parent
        ObjectId string (preferred) or legacy content text; we attempt to
        resolve it to a parent ObjectId.

        Returns the inserted id (string) for top-level messages or reply ids.
        """
        # Reply case: push nested reply into parent
        if data.get("reply_to"):
            parent_id = data["reply_to"]
            reply_id = ObjectId()
            reply_doc = {
                "_id": reply_id,
                "sender_id": data.get("sender_id"),
                "user": data.get("user"),
                "content": data.get("content"),
                "timestamp": data.get("timestamp"),
                "replies": [],
            }

            # Debugging helper: attempt to resolve parent and push reply
            def _resolve_and_push(pid, rdoc, conv_id):
                print(f"[REPO] attempt resolve reply_to={pid} in conv={conv_id}")
                # Try interpret pid as ObjectId
                try:
                    parent_objid = ObjectId(pid)
                except Exception:
                    # Fallback: find parent by conversation_id + content == pid
                    parent = self.col.find_one({"conversation_id": conv_id, "content": pid})
                    if not parent:
                        print(f"[REPO] no parent found by content for pid={pid}")
                        return None
                    parent_objid = parent["_id"]
                print(f"[REPO] resolved parent_objid={parent_objid}")

                # Try to push into top-level message first
                res = self.col.update_one({"_id": parent_objid}, {"$push": {"replies": rdoc}})
                if getattr(res, 'matched_count', 0) > 0:
                    print(f"[REPO] update_one result: matched={getattr(res, 'matched_count', None)}, modified={getattr(res, 'modified_count', None)}")
                    # Fetch parent to show current replies count for debugging
                    parent_after = self.col.find_one({"_id": parent_objid})
                    if parent_after is not None:
                        replies_count = len(parent_after.get("replies", []))
                        print(f"[REPO] parent replies count after push: {replies_count}")
                    return res

                # Parent_objid was not a top-level message id. Attempt to locate
                # the nested reply inside any message in the conversation and
                # append into that nested node's `replies` array.
                print(f"[REPO] parent_objid not top-level, searching nested replies in conversation {conv_id}")

                def _find_and_append(node, target_objid, rdoc):
                    # node is a dict representing a message or reply
                    if node.get("_id") == target_objid:
                        node.setdefault("replies", []).append(rdoc)
                        return True
                    for child in node.get("replies", []) or []:
                        if _find_and_append(child, target_objid, rdoc):
                            return True
                    return False

                # Scan all messages in the conversation to find the nested parent
                cursor = self.col.find({"conversation_id": conv_id})
                for doc in cursor:
                    if _find_and_append(doc, parent_objid, rdoc):
                        # write back the modified parent document
                        res2 = self.col.replace_one({"_id": doc["_id"]}, doc)
                        print(f"[REPO] replaced parent doc {doc['_id']}, matched={getattr(res2,'matched_count',None)}, modified={getattr(res2,'modified_count',None)}")
                        # For debugging, show the new replies count at node
                        # (we need to locate node again to count)
                        parent_after = self.col.find_one({"_id": doc["_id"]})
                        # attempt to find the nested node in parent_after
                        def _count_replies(node, target_objid):
                            if node.get("_id") == target_objid:
                                return len(node.get("replies", []))
                            for child in node.get("replies", []) or []:
                                c = _count_replies(child, target_objid)
                                if c is not None:
                                    return c
                            return None
                        replies_count = _count_replies(parent_after, parent_objid)
                        print(f"[REPO] nested parent replies count after push: {replies_count}")
                        return res2

                # If we get here we didn't find any nested parent
                print(f"[REPO] nested parent with id {parent_objid} not found in conversation {conv_id}")
                return None

            result = await asyncio.to_thread(_resolve_and_push, parent_id, reply_doc, data.get("conversation_id"))

            if result is None or getattr(result, "matched_count", 0) == 0:
                print(f"[REPO] failed to push reply for parent={parent_id}")
                raise LookupError(f"Parent message not found (by id or content): {parent_id}")

            return str(reply_id)

        # Top-level message insert: ensure a `replies` array exists for consistency
        data.setdefault("replies", [])

        def _insert(d: dict):
            return self.col.insert_one(d)

        result = await asyncio.to_thread(_insert, data)
        return str(result.inserted_id)

    async def get_messages(self, conversation_id: str) -> List[dict]:
        """Retrieve all messages for a room, sorted by timestamp.

        Runs the blocking DB call in a thread and converts `_id` to str, and
        also normalizes nested replies `_id`s to strings.
        """
        def _fetch(cid: str):
            cursor = self.col.find({"conversation_id": cid}).sort("timestamp", 1)
            return list(cursor)

        messages = await asyncio.to_thread(_fetch, conversation_id)
        def _normalize_node(node: dict):
            if not isinstance(node, dict):
                return node
            if "_id" in node:
                node["_id"] = str(node["_id"])
            node.setdefault("replies", [])
            # normalize all nested replies recursively
            if isinstance(node["replies"], list):
                for child in node["replies"]:
                    _normalize_node(child)

        for m in messages:
            _normalize_node(m)
        return messages

    async def get_message_by_id(self, identifier: str, conversation_id: str = None) -> dict:
        """Fetch a single message by `_id` (or fallback by conversation_id+content).

        `identifier` may be an ObjectId hex string or (legacy) the content text.
        If `conversation_id` is provided it will be used for the content fallback.
        """
        def _fetch(ident, conv_id):
            # try ObjectId lookup on top-level _id
            objid = None
            try:
                objid = ObjectId(ident)
                doc = self.col.find_one({"_id": objid})
                if doc:
                    return doc
            except Exception:
                # not an ObjectId string, continue to fallback search
                doc = None

            # If not found as a top-level message, and a conversation id is
            # provided, scan all documents in the conversation for a nested
            # reply whose `_id` matches the requested identifier.
            if conv_id is not None:
                cursor = self.col.find({"conversation_id": conv_id})

                def _find_node(node, target_objid):
                    # node is a dict (possibly from Mongo) where nested replies
                    # have ObjectId `_id` values
                    if not isinstance(node, dict):
                        return None
                    nid = node.get("_id")
                    if nid is not None and target_objid is not None and nid == target_objid:
                        return node
                    for child in node.get("replies", []) or []:
                        found = _find_node(child, target_objid)
                        if found:
                            return found
                    return None

                # If we have an ObjectId value, search for that exact id in
                # nested reply nodes.
                if objid is not None:
                    for d in cursor:
                        found = _find_node(d, objid)
                        if found:
                            # return the full top-level document containing
                            # the nested node so callers (websocket/client)
                            # can render/update the entire message tree
                            return d

                # As a last resort, allow legacy lookup by content text
                return self.col.find_one({"conversation_id": conv_id, "content": ident})

            return None

        doc = await asyncio.to_thread(_fetch, identifier, conversation_id)
        if not doc:
            return None

        # Recursively normalize `_id` fields and ensure `replies` lists exist
        def _normalize_node(node: dict):
            if not isinstance(node, dict):
                return node
            if "_id" in node:
                try:
                    node["_id"] = str(node["_id"])
                except Exception:
                    node["_id"] = node["_id"]
            node.setdefault("replies", [])
            if isinstance(node["replies"], list):
                for child in node["replies"]:
                    _normalize_node(child)

        _normalize_node(doc)
        return doc

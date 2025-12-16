from fastapi import WebSocket, APIRouter, WebSocketDisconnect
from typing import Dict, List, Any
import json
from bson import ObjectId
from app.repos.message_repo import MessageRepository
from datetime import datetime
import asyncio

websocket_router = APIRouter()
ROOMS: Dict[str, List[WebSocket]] = {}
repo = MessageRepository()

@websocket_router.websocket("/ws/{room_id}/{user_id}")
async def websocket_endpoint(websocket: WebSocket, room_id: str, user_id: str):
    await websocket.accept()

    if room_id not in ROOMS:
        ROOMS[room_id] = []
    ROOMS[room_id].append(websocket)

    # Send previous messages to this client
    try:
        previous_messages = await repo.get_messages(room_id)
        # small serializer to convert ObjectId recursively to strings
        def _serialize(obj: Any):
            if isinstance(obj, ObjectId):
                return str(obj)
            if isinstance(obj, dict):
                return {k: _serialize(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [_serialize(v) for v in obj]
            return obj

        for m in previous_messages:
            payload = {
                "_id": m.get("_id"),
                "user": m.get("user") or m.get("sender_id"),
                "sender_id": m.get("sender_id"),
                "content": m.get("content"),
                "reply_to": m.get("reply_to"),
                "timestamp": m.get("timestamp"),
                "replies": m.get("replies"),
            }
            safe = _serialize(payload)
            await websocket.send_text(json.dumps(safe))
    except Exception as e:
        print(f"Error fetching previous messages: {e}")

    try:
        while True:
            data = await websocket.receive_text()
            print(f"[WS] received raw payload from user={user_id} room={room_id}: {data}")
            try:
                msg_data = json.loads(data)
                content = msg_data.get("content")
                reply_to = msg_data.get("reply_to")
            except:
                content = data
                reply_to = None

            message_obj = {
                "conversation_id": room_id,
                "sender_id": user_id,
                "user": user_id,
                "content": content,
                "reply_to": reply_to,
                "timestamp": datetime.utcnow().isoformat()
            }

            # Save message
            try:
                inserted_id = await repo.create(message_obj)
                # attach the id returned by the repo so clients can reference it
                message_obj["_id"] = inserted_id
                print(f"[WS] saved message id={inserted_id} (reply_to={reply_to})")
            except Exception as e:
                # inform the client and log the failure, then skip broadcasting
                try:
                    await websocket.send_text(json.dumps({"error": "save_failed", "detail": str(e)}))
                except Exception:
                    print(f"[WS] Error sending failure notice to client: {e}")
                print(f"[WS] save failed for payload: {message_obj} error: {e}")
                continue

            # If this was a reply, fetch the updated parent message and broadcast
            # the parent document (so clients can render nested replies).
            if reply_to:
                try:
                    parent_doc = await repo.get_message_by_id(reply_to, room_id)
                    if parent_doc is None:
                        # fallback: broadcast the reply as before
                        parent_doc = message_obj
                    to_broadcast = parent_doc
                except Exception as e:
                    print(f"[WS] failed to fetch parent after reply: {e}")
                    to_broadcast = message_obj
            else:
                to_broadcast = message_obj

            # Broadcast — ensure all ObjectId values are converted to strings so
            # json.dumps() doesn't raise TypeError.
            def _serialize(obj: Any):
                if isinstance(obj, ObjectId):
                    return str(obj)
                if isinstance(obj, dict):
                    return {k: _serialize(v) for k, v in obj.items()}
                if isinstance(obj, list):
                    return [_serialize(v) for v in obj]
                return obj

            safe_obj = _serialize(to_broadcast)
            broadcast = json.dumps(safe_obj)
            # Send to all connections in the room. Don't let one failing
            # send stop broadcasting to the others — catch all exceptions and
            # remove dead connections.
            remove_connections = []
            for conn in list(ROOMS.get(room_id, [])):
                try:
                    await conn.send_text(broadcast)
                except WebSocketDisconnect:
                    remove_connections.append(conn)
                except Exception as e:
                    # Log and mark the connection for removal. Some network
                    # errors manifest as other exceptions (BrokenPipe, OSError,
                    # etc.) — handle them here so all clients still receive the
                    # broadcast.
                    print(f"[WS] error sending to connection: {e}")
                    remove_connections.append(conn)
            for r in remove_connections:
                try:
                    ROOMS[room_id].remove(r)
                except ValueError:
                    pass

    except WebSocketDisconnect:
        ROOMS[room_id].remove(websocket)

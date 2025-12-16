import asyncio
from app.repos.message_repo import MessageRepository
from outbox.worker import push_to_outbox
from app.utils import now
from typing import List

repo = MessageRepository()


class MessageService:
    @staticmethod
    async def create_message(payload) -> str:
        """Create a message and push an outbox event.

        The repo operations are async (they run blocking pymongo calls in a
        thread). The outbox push is blocking as well, so run it in a thread to
        avoid blocking the event loop.
        """
        data = {
            "conversation_id": payload.conversation_id,
            "sender_id": payload.sender_id,
            "content": payload.content,
            "reply_to": payload.reply_to,
            "timestamp": now(),
        }

        msg_id = await repo.create(data)

        # push into outbox (blocking) in a thread
        await asyncio.to_thread(push_to_outbox, "MESSAGE_CREATED", data)

        return msg_id

    @staticmethod
    async def get_messages(conversation_id: str) -> List[dict]:
        return await repo.get_messages(conversation_id)

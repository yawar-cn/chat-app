from fastapi import APIRouter
from app.schemas import MessageCreate
from app.services.message_service import MessageService

router = APIRouter()

@router.post("/")
async def create_message(payload: MessageCreate):
    msg_id = await MessageService.create_message(payload)
    return {"message_id": msg_id}

@router.get("/{conversation_id}")
async def list_messages(conversation_id: str):
    msgs = await MessageService.get_messages(conversation_id)
    # messages coming from the service have `_id` already converted to str by
    # the repository, but ensure compatibility here as well.
    for m in msgs:
        if "_id" in m:
            m["_id"] = str(m["_id"])
    return msgs

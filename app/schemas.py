from pydantic import BaseModel
from typing import Optional

class MessageCreate(BaseModel):
    conversation_id: str
    sender_id: str
    content: str
    reply_to: Optional[str] = None

class MessageResponse(BaseModel):
    id: str
    conversation_id: str
    sender_id: str
    content: str
    reply_to: Optional[str] = None

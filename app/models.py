from datetime import datetime

def message_model():
    return {
        "conversation_id": str,
        "sender_id": str,
        "content": str,
        "reply_to": str,
        "timestamp": datetime
    }

def outbox_model():
    return {
        "event_type": str,
        "payload": dict,
        "timestamp": datetime
    }

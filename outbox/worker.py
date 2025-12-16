from app.db import db
from app.config import OUTBOX_COLLECTION
from app.utils import now
from kafka.mock_producer import send_to_kafka

col = db[OUTBOX_COLLECTION]

def push_to_outbox(event_type, payload):
    col.insert_one({
        "event_type": event_type,
        "payload": payload,
        "timestamp": now()
    })

def process_outbox():
    events = list(col.find({}))
    for e in events:
        send_to_kafka(e["event_type"], e["payload"])
        col.delete_one({"_id": e["_id"]})

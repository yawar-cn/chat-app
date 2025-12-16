import os
from dotenv import load_dotenv

load_dotenv()  # load from .env

MONGO_URL = os.getenv("MONGO_URL")
DATABASE_NAME = os.getenv("DATABASE_NAME", "chat_app")
MESSAGES_COLLECTION = "messages"
OUTBOX_COLLECTION = "outbox"

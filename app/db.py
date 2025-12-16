import certifi
from pymongo import MongoClient
from app.config import MONGO_URL, DATABASE_NAME

# Create a MongoClient but avoid performing any network operations at import time.
# Calling methods like `list_collection_names()` triggers network I/O and will
# raise if the database is unreachable (this caused uvicorn to crash during
# import in the user's environment). Keep the client lazy and provide helpers
# to access and check the connection explicitly.
client = MongoClient(
	MONGO_URL,
	tls=True,
	tlsCAFile=certifi.where(),
	serverSelectionTimeoutMS=5000,  # short timeout for explicit checks
)


def get_db():
	"""Return the configured database object. Does not perform network I/O by itself.

	Usage:
	  from app.db import get_db
	  db = get_db()
"""
	return client.get_database(DATABASE_NAME)


def check_connection(timeout_ms: int = 5000) -> bool:
	"""Try a lightweight ping to the server and return True if reachable.

	This is safe to call from startup code (for example inside FastAPI's
	startup event) but is NOT run at import time to avoid import-time failures.
	"""
	try:
		# ping will raise if the server is unreachable or TLS handshake fails
		client.admin.command("ping")
		return True
	except Exception:
		return False


# Backwards-compatibility: some modules import `db` directly. Expose a `db`
# variable which is just a Database object (this does not perform network I/O by
# itself). Use `check_connection()` before doing heavy operations if needed.
db = client.get_database(DATABASE_NAME)


# Backwards-compatible module-level export.
# `client.get_database()` does not perform network I/O by itself, so exposing
# `db` here is safe and preserves older imports like `from app.db import db`.
# db = get_db()


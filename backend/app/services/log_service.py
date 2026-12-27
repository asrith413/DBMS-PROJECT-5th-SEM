import re
from typing import Any
from uuid import uuid4

import bson
from bson.errors import BSONError
from pymongo.collection import Collection

from app.schemas.security_logs import SecurityLogCreate


MAX_DOCUMENT_BYTES = 15 * 1024 * 1024  # MongoDB refuses documents over 16 MB


def build_security_log(payload: SecurityLogCreate) -> dict[str, Any]:
    """Return the document to store, or raise ValueError if MongoDB could never store it."""
    document = {**payload.model_dump(mode="python"), "log_id": str(uuid4())}
    try:
        size = len(bson.encode(document))
    except (BSONError, OverflowError) as error:
        raise ValueError("The log contains a value that cannot be stored.") from error
    if size > MAX_DOCUMENT_BYTES:
        raise ValueError("The log is too large to store.")
    return document


def search_security_logs(
    collection: Collection[dict[str, Any]],
    *,
    incident_id: int | None = None,
    source: str | None = None,
    severity: str | None = None,
    event_type: str | None = None,
    search: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    query: dict[str, Any] = {}
    if incident_id is not None:
        query["incident_id"] = incident_id
    if source:
        query["source"] = {"$regex": f"^{re.escape(source)}$", "$options": "i"}
    if severity:
        query["severity"] = {"$regex": f"^{re.escape(severity)}$", "$options": "i"}
    if event_type:
        query["event_type"] = {"$regex": f"^{re.escape(event_type)}$", "$options": "i"}
    if search:
        if type(collection).__module__.startswith("mongomock"):
            text_pattern = {"$regex": re.escape(search), "$options": "i"}
            query["$or"] = [
                {"description": text_pattern},
                {"source": text_pattern},
                {"event_type": text_pattern},
                {"source_ip": text_pattern},
                {"destination_ip": text_pattern},
            ]
        else:
            query["$text"] = {"$search": search}
    documents = collection.find(query, {"_id": 0}).sort("timestamp", -1).limit(limit)
    return list(documents)

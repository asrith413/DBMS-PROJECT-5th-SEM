from functools import lru_cache
from typing import Any

from pymongo import ASCENDING, MongoClient, TEXT
from pymongo.collection import Collection

from app.config import settings


@lru_cache
def get_mongo_client() -> MongoClient[dict[str, Any]]:
    return MongoClient(
        settings.mongodb_uri,
        serverSelectionTimeoutMS=2000,
        connectTimeoutMS=2000,
        socketTimeoutMS=10000,
    )


def get_security_logs_collection() -> Collection[dict[str, Any]]:
    return get_mongo_client()[settings.mongodb_database]["security_logs"]


def initialize_mongodb() -> None:
    db = get_mongo_client()[settings.mongodb_database]
    if "security_logs" not in db.list_collection_names():
        db.create_collection("security_logs")
    db.command(
        "collMod",
        "security_logs",
        validator={
            "$jsonSchema": {
                "bsonType": "object",
                "required": [
                    "log_id",
                    "incident_id",
                    "source",
                    "event_type",
                    "severity",
                    "description",
                    "timestamp",
                ],
                "properties": {
                    "log_id": {"bsonType": "string"},
                    "incident_id": {"bsonType": ["int", "long"]},
                    "source": {"bsonType": "string"},
                    "event_type": {"bsonType": "string"},
                    "severity": {"enum": ["Low", "Medium", "High", "Critical"]},
                    "description": {"bsonType": "string"},
                    "timestamp": {"bsonType": "date"},
                    "metadata": {"bsonType": "object"},
                },
            }
        },
        validationLevel="moderate",
    )
    collection = get_security_logs_collection()
    collection.create_index([("log_id", ASCENDING)], unique=True)
    collection.create_index([("incident_id", ASCENDING), ("timestamp", ASCENDING)])
    collection.create_index([("source", ASCENDING)])
    collection.create_index([("severity", ASCENDING)])
    collection.create_index([("event_type", ASCENDING)])
    collection.create_index(
        [
            ("description", TEXT),
            ("source", TEXT),
            ("event_type", TEXT),
            ("source_ip", TEXT),
            ("destination_ip", TEXT),
        ],
        name="ix_security_logs_text",
    )


def check_mongodb_connection() -> bool:
    get_mongo_client().admin.command("ping")
    return True

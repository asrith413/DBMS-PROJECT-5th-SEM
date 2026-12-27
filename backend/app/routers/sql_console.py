from datetime import date, datetime
from decimal import Decimal
from enum import Enum
import re
import time
from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.dependencies import AdminUser, ReadOnlyDatabaseSession
from app.schemas.common import RequestModel


router = APIRouter(prefix="/sql-console", tags=["SQL Console"])

_FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b("
    r"INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|REPLACE|"
    r"GRANT|REVOKE|COPY|CALL|DO|EXECUTE|MERGE|VACUUM|ANALYZE|"
    r"LOCK|SET|RESET|BEGIN|COMMIT|ROLLBACK|SAVEPOINT|INTO"
    r")\b|\bFOR\s+(?:UPDATE|SHARE|NO\s+KEY\s+UPDATE|KEY\s+SHARE)\b",
    re.IGNORECASE,
)
_PASSWORD_HASH_PATTERN = re.compile(r"\bpassword_hash\b", re.IGNORECASE)
_STRING_LITERAL_PATTERN = re.compile(r"'(?:''|[^'])*'")


class SqlQueryRequest(RequestModel):
    query: str = Field(min_length=6, max_length=4000)
    max_rows: int = Field(default=100, ge=1, le=200)


class SqlQueryResponse(BaseModel):
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    truncated: bool
    execution_ms: float


def _strip_sql_comments(sql: str) -> str:
    if "/*" in sql and "*/" not in sql:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unclosed SQL block comment is not allowed.",
        )
    without_block = re.sub(r"/\*[\s\S]*?\*/", " ", sql)
    without_line = re.sub(r"--[^\r\n]*", " ", without_block)
    return without_line.strip()


def validate_readonly_sql(raw_sql: str) -> str:
    cleaned = _strip_sql_comments(raw_sql)
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Enter a SELECT query to execute.",
        )
    # Strip string literals before checking for semicolons or DDL/DML keywords.
    without_strings = _STRING_LITERAL_PATTERN.sub("''", cleaned)
    if ";" in without_strings:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only a single read-only SQL statement is permitted.",
        )
    if not re.match(r"^(?:SELECT|WITH)\b", without_strings, re.IGNORECASE):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only SELECT (or WITH ... SELECT) queries are permitted in the SQL Console.",
        )
    if _FORBIDDEN_SQL_PATTERN.search(without_strings):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Write, DDL, locking, or transaction-control SQL keywords are blocked.",
        )
    if _PASSWORD_HASH_PATTERN.search(without_strings):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Querying password_hash directly is restricted.",
        )
    return cleaned


def _serialize_cell(value: Any, column_name: str) -> Any:
    if column_name.lower() == "password_hash":
        return "[REDACTED]"
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (dict, list)):
        return value
    return str(value)


@router.post("/query", response_model=SqlQueryResponse)
def execute_readonly_query(
    payload: SqlQueryRequest,
    _: AdminUser,
    db: ReadOnlyDatabaseSession,
) -> SqlQueryResponse:
    cleaned_sql = validate_readonly_sql(payload.query)
    started = time.perf_counter()
    dialect = db.get_bind().dialect.name

    try:
        # Ensure we start cleanly before applying transaction-local read-only guardrails.
        db.rollback()
        if dialect == "postgresql":
            db.execute(text("SET LOCAL TRANSACTION READ ONLY"))
            db.execute(text("SET LOCAL statement_timeout = '3000ms'"))

        result = db.execute(text(cleaned_sql))
        columns = list(result.keys())
        fetched = result.fetchmany(payload.max_rows + 1)
        truncated = len(fetched) > payload.max_rows
        limited = fetched[: payload.max_rows]
        rows = [
            [_serialize_cell(cell, col) for col, cell in zip(columns, row)]
            for row in limited
        ]
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError as error:
        db.rollback()
        detail = str(getattr(error, "orig", None) or error)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"SQL execution error: {detail}",
        ) from None
    finally:
        db.rollback()

    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    return SqlQueryResponse(
        columns=columns,
        rows=rows,
        row_count=len(rows),
        truncated=truncated,
        execution_ms=elapsed_ms,
    )

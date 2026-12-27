from collections.abc import Generator
from typing import Any

from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.orm import Session, SessionTransaction, sessionmaker
from sqlalchemy.pool import NullPool

from app.config import settings


RLS_CONTEXT_KEY = "cims_rls_context"
# Lets owner scripts read and write incidents even if the owner is not a superuser,
# because incidents has FORCE ROW LEVEL SECURITY.
OWNER_RLS_CONTEXT = ("ADMIN", "")


def _build_engine(url: str, **options: Any) -> Engine:
    if url.startswith(("postgresql://", "postgresql+psycopg://")):
        options["connect_args"] = {"connect_timeout": 3}
    return create_engine(url, pool_pre_ping=True, **options)


# The API runs as a restricted login so that PostgreSQL enforces grants and RLS.
engine = _build_engine(settings.runtime_database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

# Console users write their own SQL, so each request gets a fresh connection:
# session settings or advisory locks they take cannot leak into another request.
readonly_engine = _build_engine(settings.console_database_url, poolclass=NullPool)
ReadOnlySessionLocal = sessionmaker(bind=readonly_engine, autoflush=False)

# Schema owner, for seeding and maintenance scripts only. Never used by the API.
owner_engine = _build_engine(settings.database_url)
OwnerSessionLocal = sessionmaker(
    bind=owner_engine,
    autoflush=False,
    expire_on_commit=False,
    info={RLS_CONTEXT_KEY: OWNER_RLS_CONTEXT},
)


def _apply_rls_context(connection: Connection, context: tuple[str, str]) -> None:
    if connection.dialect.name != "postgresql":
        return
    role, user_id = context
    connection.execute(
        text(
            "SELECT set_config('app.current_user_role', :role, true), "
            "set_config('app.current_user_id', :user_id, true)"
        ),
        {"role": role, "user_id": user_id},
    )


@event.listens_for(Session, "after_begin")
def _restore_rls_context(
    session: Session, transaction: SessionTransaction, connection: Connection
) -> None:
    # The settings are transaction-local, so a pooled connection never carries one
    # user's identity to the next. They must be set again after every commit.
    context = session.info.get(RLS_CONTEXT_KEY)
    if context is not None and not transaction.nested:
        _apply_rls_context(connection, context)


def set_rls_context(db: Session, *, role: str, user_id: int) -> None:
    """Identify the user to the RLS policies for the rest of this session."""
    context = (role, str(user_id))
    db.info[RLS_CONTEXT_KEY] = context
    if db.in_transaction():
        _apply_rls_context(db.connection(), context)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_readonly_db() -> Generator[Session, None, None]:
    db = ReadOnlySessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_postgres_connection() -> bool:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return True

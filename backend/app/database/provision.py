"""Create or update the restricted PostgreSQL logins used by the API and SQL console."""

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url


def _provision_login(
    connection: psycopg.Connection, url: str, group_role: str, owner: str
) -> str:
    target = make_url(url)
    username, password = target.username, target.password
    if not username or not password:
        raise ValueError(f"The database URL for {group_role} needs a username and password.")
    if username in {owner, group_role}:
        raise ValueError(f"The login for {group_role} must be a separate role, not {username!r}.")

    existing = connection.execute(
        "SELECT rolsuper FROM pg_roles WHERE rolname = %s", (username,)
    ).fetchone()
    if existing and existing[0]:
        raise ValueError(f"Refusing to change {username!r}: it is a superuser.")

    # Hash locally so the plain password never reaches the server or its logs.
    verifier = connection.pgconn.encrypt_password(
        password.encode(), username.encode(), b"scram-sha-256"
    ).decode()
    role = sql.Identifier(username)
    connection.execute(
        sql.SQL(
            "{} ROLE {} LOGIN INHERIT NOSUPERUSER NOBYPASSRLS NOCREATEDB "
            "NOCREATEROLE NOREPLICATION PASSWORD {}"
        ).format(sql.SQL("ALTER" if existing else "CREATE"), role, sql.Literal(verifier))
    )
    connection.execute(sql.SQL("GRANT {} TO {}").format(sql.Identifier(group_role), role))
    return username


def provision_logins(owner_url: str, app_url: str, readonly_url: str) -> tuple[str, str]:
    """Idempotent. Run after migrations, which create the group roles and grants."""
    owner = make_url(owner_url)
    if make_url(app_url).username == make_url(readonly_url).username:
        raise ValueError("The API and the SQL console must use different database logins.")
    dsn = owner.set(drivername="postgresql").render_as_string(hide_password=False)
    with psycopg.connect(dsn, connect_timeout=5) as connection:
        app_login = _provision_login(connection, app_url, "cims_app", owner.username or "")
        readonly_login = _provision_login(
            connection, readonly_url, "cims_readonly", owner.username or ""
        )
        connection.execute(
            sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(
                sql.Identifier(readonly_login)
            )
        )
    return app_login, readonly_login

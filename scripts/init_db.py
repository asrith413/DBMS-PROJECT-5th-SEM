from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(ROOT / "backend"))

from app.config import settings  # noqa: E402
from app.database.provision import provision_logins  # noqa: E402


def main() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND,
        check=False,
    )
    if result.returncode:
        raise SystemExit(result.returncode)
    print("CIMS relational schema is up to date.")
    logins = provision_logins(
        settings.database_url, settings.runtime_database_url, settings.console_database_url
    )
    print(f"Restricted database logins are ready: {', '.join(logins)}")


if __name__ == "__main__":
    main()

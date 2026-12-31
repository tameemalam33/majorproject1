from ipaddress import ip_address
from pathlib import Path


def is_test_invocation(argv):
    command = [str(value).lower() for value in argv]
    executable = Path(command[0]).name if command else ""
    return (len(command) > 1 and command[1] == "test") or "pytest" in executable or "pytest" in command[1:]


def assert_local_test_database(database):
    """Fail closed unless Django tests use SQLite or a loopback PostgreSQL host."""
    engine = str(database.get("ENGINE", "")).lower()
    if engine.endswith("sqlite3"):
        return
    if not engine.endswith("postgresql"):
        raise RuntimeError("Automated tests require SQLite or disposable local PostgreSQL.")
    host = str(database.get("HOST") or "").strip().strip("[]").lower()
    if host == "localhost":
        return
    try:
        address = ip_address(host)
    except ValueError as exc:
        raise RuntimeError("Automated tests are blocked: PostgreSQL host is not loopback.") from exc
    if not address.is_loopback:
        raise RuntimeError("Automated tests are blocked: PostgreSQL host is not loopback.")


def assert_disposable_test_database(database, environment):
    """Require an explicit, script-verified disposable cluster before test DB creation."""
    if environment.get("MEDIQO_DISPOSABLE_TEST_DB") != "verified":
        raise RuntimeError("Automated tests are blocked until a disposable local PostgreSQL target is verified.")
    assert_local_test_database(database)
    expected_host = environment.get("MEDIQO_EXPECTED_TEST_DB_HOST")
    expected_port = environment.get("MEDIQO_EXPECTED_TEST_DB_PORT")
    expected_name = environment.get("MEDIQO_EXPECTED_TEST_DB_NAME")
    test_name = database.get("TEST", {}).get("NAME")
    if (str(database.get("HOST")) != expected_host or str(database.get("PORT")) != expected_port
            or str(database.get("NAME")) != "postgres" or not expected_name or test_name != expected_name
            or not expected_name.startswith("test_mediqo_sprint5_")):
        raise RuntimeError("Automated tests are blocked: Django test database does not match the verified disposable cluster.")

from pathlib import Path
import tomllib

from neo4j import GraphDatabase


SECRETS_FILE = Path(__file__).parent / ".streamlit" / "secrets.toml"


def main() -> int:
    if not SECRETS_FILE.exists():
        print(f"Secrets file not found: {SECRETS_FILE}")
        return 1

    secrets = tomllib.loads(SECRETS_FILE.read_text(encoding="utf-8"))
    uri = secrets.get("NEO4J_URI")
    user = secrets.get("NEO4J_USER") or secrets.get("NEO4J_USERNAME")
    password = secrets.get("NEO4J_PASSWORD")
    database = secrets.get("NEO4J_DATABASE", "neo4j")

    print("Secrets file: loaded")
    print("Neo4j URI present:", bool(uri))
    print("Neo4j user present:", bool(user))
    print("Neo4j password present:", bool(password))
    print("Neo4j database:", database)

    if not (uri and user and password):
        print("Missing one or more required Neo4j settings.")
        return 1

    try:
        driver = GraphDatabase.driver(uri, auth=(user, password))
        with driver.session(database=database) as session:
            result = session.run("RETURN 1 AS ok").single()
            print("Connection test:", "success" if result and result["ok"] == 1 else "unexpected result")
        driver.close()
        return 0
    except Exception as exc:
        print("Connection test: failed")
        print(type(exc).__name__)
        print(str(exc).splitlines()[0])
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

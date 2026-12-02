#!/usr/bin/env python3
"""Preview known empty test-team cleanup; --apply explicitly writes the target DB."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Delete the matching empty test teams")
    args = parser.parse_args()
    from database import engine
    from services.team_maintenance import cleanup_known_test_teams

    dialect = engine.dialect.name
    if dialect != "mysql":
        parser.error("Only MySQL is supported")
    connection = engine.raw_connection()
    try:
        ids = cleanup_known_test_teams(connection, dialect, apply=args.apply)
        if args.apply:
            connection.commit()
        else:
            connection.rollback()
        print(json.dumps({"applied": args.apply, "team_ids": ids}))
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
        engine.dispose()


if __name__ == "__main__":
    main()

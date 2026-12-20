#!/usr/bin/env python
"""Start a throwaway PostgreSQL for integration tests, without Docker.

    python scripts/local_pg.py --data-dir /tmp/aegis-pg --print-dsn

Runs an embedded PostgreSQL (bundled binaries via the ``pgserver`` dev
dependency), creates the ``aegis`` database if it is missing, prints a DSN and
keeps running until interrupted. With ``--print-dsn --no-wait`` it starts the
server, prints the DSN and exits, which is what CI-less local checks need when
they run the server and the tests in one shell.

This is a developer convenience. The real local stack is docker-compose.yml.
"""

from __future__ import annotations

import argparse
import pathlib
import sys
import time

import pgserver

DEFAULT_DATA_DIR = "/tmp/aegis-pg"
DATABASE_NAME = "aegis"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", default=DEFAULT_DATA_DIR)
    parser.add_argument("--database", default=DATABASE_NAME)
    parser.add_argument("--print-dsn", action="store_true")
    parser.add_argument(
        "--no-wait",
        action="store_true",
        help="Exit after printing the DSN instead of blocking (the server stops with this process).",
    )
    args = parser.parse_args()

    data_dir = pathlib.Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    server = pgserver.get_server(data_dir)

    databases = server.psql("SELECT datname FROM pg_database")
    if args.database not in databases.split():
        server.psql(f'CREATE DATABASE "{args.database}"')

    dsn = f"postgresql://postgres@/{args.database}?host={data_dir}"
    if args.print_dsn:
        print(dsn, flush=True)

    if args.no_wait:
        return 0

    print("PostgreSQL is running. Press Ctrl+C to stop.", file=sys.stderr, flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

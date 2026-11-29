"""Admin accounts CLI. The only way to create an admin: no endpoint can.

    python -m app.auth create-admin --username owner
    python -m app.auth set-admin-password --username owner
    python -m app.auth list-admins

The password is read from a hidden prompt (asked twice), or from stdin when stdin is not a
terminal (`... --password-stdin < file`). It is never taken from argv and never echoed.
The database is DB_PATH, else <DATA_DIR>/state/app.db, like the server.
"""

from __future__ import annotations

import argparse
import getpass
import sqlite3
import sys
from pathlib import Path
from typing import Optional, TextIO

from .. import db as dbmod
from ..config import load_settings
from . import store, usernames


def _read_password(stdin: TextIO, from_stdin: bool) -> str:
    if from_stdin or not stdin.isatty():
        line = stdin.readline()
        # Windows PowerShell 5.1 prefixes piped text with a UTF-8 byte order mark and ends lines with
        # CR LF; neither is part of the password.
        return line.lstrip("\ufeff").rstrip("\r\n")
    first = getpass.getpass("Admin password: ")
    second = getpass.getpass("Repeat password: ")
    if first != second:
        raise SystemExit("The two passwords do not match.")
    return first


def _check_password(password: str) -> Optional[str]:
    if len(password) < 10:
        return "The admin password must have at least 10 characters."
    if len(password) > 128:
        return "The admin password can have at most 128 characters."
    return None


def main(argv: Optional[list[str]] = None, *, stdin: TextIO = sys.stdin,
         out: TextIO = sys.stdout) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.auth")
    parser.add_argument("--db", help="SQLite file (default: DB_PATH or data/state/app.db)")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("create-admin", "set-admin-password"):
        p = sub.add_parser(name)
        p.add_argument("--username", required=True)
        p.add_argument("--password-stdin", action="store_true",
                       help="read the password from the first line of stdin")
    sub.add_parser("list-admins")
    args = parser.parse_args(argv)

    path = Path(args.db) if args.db else load_settings(load_dotenv_file=True).db_file
    dbmod.migrate(path)
    conn = dbmod.connect(path)
    try:
        if args.command == "list-admins":
            for row in conn.execute("SELECT id, username, created_at FROM admins ORDER BY id"):
                print(f"{row['id']}\t{row['username']}\t{row['created_at']}", file=out)
            return 0
        username = usernames.normalise(args.username)
        if not usernames.is_valid(username):
            print("Username must be 3 to 20 of a-z, 0-9, '_' or '.'.", file=out)
            return 2
        password = _read_password(stdin, args.password_stdin)
        problem = _check_password(password)
        if problem:
            print(problem, file=out)
            return 2
        if args.command == "create-admin":
            try:
                admin_id = store.create_admin(conn, username, password)
            except sqlite3.IntegrityError:
                print(f"Admin {username} already exists. Use set-admin-password.", file=out)
                return 1
            conn.commit()
            print(f"Created admin {username} (id {admin_id}) in {path}", file=out)
            return 0
        if not store.set_admin_password(conn, username, password):
            print(f"No admin named {username}.", file=out)
            return 1
        conn.execute("DELETE FROM admin_sessions WHERE admin_id = "
                     "(SELECT id FROM admins WHERE username = ? COLLATE NOCASE)", (username,))
        conn.commit()
        print(f"Password changed for admin {username}; their sessions were signed out.", file=out)
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())

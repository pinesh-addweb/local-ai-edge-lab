#!/usr/bin/env python3
"""Makes the owner's account, or gives the owner a new password. For the person who can reach the server's files:
  echo "name
  password" | python3 owner.py          (the password is read from the input: never in the command or the history)"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import accounts  # noqa: E402

if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["name"]:  # who owns this server?
        print(next((n for n, u in accounts.users().items() if u.get("admin")), ""))
        sys.exit()
    lines = sys.stdin.read().split("\n") + ["", ""]
    try:
        print("Owner:", accounts.set_owner(lines[0], lines[1]))
    except ValueError as e:
        sys.exit(f"! {e}")

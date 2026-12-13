"""`smartlab` CLI: serve, create-key, reset-password, demo, worker."""

from __future__ import annotations

import argparse
import secrets
import sys


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="smartlab", description="Smart Lab server and tools")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="run the server")
    s.add_argument("--host")
    s.add_argument("--port", type=int)
    k = sub.add_parser("create-key", help="create an API key for an account and print it once")
    k.add_argument("--email", required=True)
    k.add_argument("--name", default="CLI")
    k.add_argument("--scope", choices=("full", "read"), default="full")
    rp = sub.add_parser("reset-password", help="set a new random password for an account and print it")
    rp.add_argument("--email", required=True)
    d = sub.add_parser("demo", help="a throwaway server with made-up projects, runs and models")
    d.add_argument("--port", type=int, default=8901)
    d.add_argument("--host", default="127.0.0.1")
    sub.add_parser("worker", help="run smartlab-worker (same flags as worker.py)", add_help=False)
    a, rest = p.parse_known_args(argv)

    from .config import Settings

    if a.cmd == "worker":
        from .agent import worker

        sys.argv = ["smartlab-worker", *rest]
        worker.main()
        return 0
    if rest:
        p.error(f"unrecognized arguments: {' '.join(rest)}")
    if a.cmd == "serve":
        import uvicorn

        from .app import create_app

        st = Settings.from_env()
        uvicorn.run(create_app(st), host=a.host or st.bind, port=a.port or st.port, proxy_headers=False,
                    timeout_keep_alive=60)
        return 0
    if a.cmd == "demo":
        from .demo import run_demo

        return run_demo(a.host, a.port)

    from .auth import Auth
    from .db import DB

    st = Settings.from_env()
    st.data.mkdir(parents=True, exist_ok=True)
    auth = Auth(DB(st.data / "smartlab.sqlite"))
    user = auth.find_user(a.email)
    if not user:
        print(f"No account with the email {a.email}.", file=sys.stderr)
        return 2
    if a.cmd == "create-key":
        raw, _ = auth.issue(user["id"], "key", a.name, a.scope)
        print(raw)
        return 0
    if a.cmd == "reset-password":
        new = secrets.token_urlsafe(14)
        auth.set_password(user["id"], new)
        print(f"New password for {user['email']}: {new}\nOther sessions were signed out. Change it after signing in.")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())

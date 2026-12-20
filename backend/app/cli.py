"""Komut satırı araçları.

Yönetici oluşturma:
    python -m app.cli create-admin --email ad@ornek.com --name "Ad Soyad"
(Şifre güvenli biçimde sorulur, ekrana yazılmaz.)
"""

import argparse
import getpass
import sys

from app.bootstrap import create_admin
from app.db import SessionLocal


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("create-admin", help="Yeni bir yönetici hesabı oluşturur")
    p.add_argument("--email", required=True)
    p.add_argument("--name", default="Yönetici")
    args = parser.parse_args()

    if args.command == "create-admin":
        password = getpass.getpass("Şifre: ")
        if password != getpass.getpass("Şifre (tekrar): "):
            print("Şifreler eşleşmiyor.", file=sys.stderr)
            return 1
        try:
            with SessionLocal() as db:
                create_admin(db, args.email, password, args.name)
        except ValueError as exc:
            print(exc, file=sys.stderr)
            return 1
        print("Yönetici oluşturuldu.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

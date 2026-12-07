import argparse
import asyncio
import getpass
import sys
import time

from app.auth.domain.errors import UsernameTaken
from app.auth.infrastructure.factory import build_auth_service
from app.config import Settings, ensure_data_dir
from app.db import init_console_db, make_engine, make_sessionmaker
from app.logging_safety import install_logging_safety


def read_password(args: argparse.Namespace) -> str:
    if args.password_stdin:
        return sys.stdin.readline().rstrip("\n")
    first = getpass.getpass("密码：")
    second = getpass.getpass("再次输入密码：")
    if first != second:
        raise ValueError("两次输入的密码不一致")
    return first


async def run_command(args: argparse.Namespace) -> int:
    install_logging_safety()
    settings = Settings()
    ensure_data_dir(settings)
    engine = make_engine(settings.data_dir)
    try:
        await init_console_db(engine)
        auth = build_auth_service(make_sessionmaker(engine))
        try:
            password = read_password(args)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        if args.command == "create-user":
            try:
                await auth.create_user(args.username, password, int(time.time()))
            except UsernameTaken:
                print(f"用户名已存在：{args.username}", file=sys.stderr)
                return 1
            except ValueError as exc:
                print(str(exc), file=sys.stderr)
                return 1
            print(f"已创建账号：{args.username}")
            return 0
        if args.command == "reset-password":
            try:
                changed = await auth.reset_password(args.username, password)
            except ValueError as exc:
                print(str(exc), file=sys.stderr)
                return 1
            if not changed:
                print(f"用户名不存在：{args.username}", file=sys.stderr)
                return 1
            print(f"已重置密码：{args.username}")
            return 0
    finally:
        await engine.dispose()
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    subparsers = parser.add_subparsers(dest="command", required=True)
    for command in ("create-user", "reset-password"):
        subparser = subparsers.add_parser(command)
        subparser.add_argument("username")
        subparser.add_argument("--password-stdin", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    return asyncio.run(run_command(args))


if __name__ == "__main__":
    raise SystemExit(main())

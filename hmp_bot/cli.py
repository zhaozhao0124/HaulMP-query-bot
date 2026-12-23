"""Local HaulMP query CLI.

    python -m hmp_bot.cli kyyz
    python -m hmp_bot.cli kyyz --text
    python -m hmp_bot.cli kyyz --json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import asdict
from datetime import datetime

from .config import Config
from .render import render_text
from .service import ProfileService


def _jsonable(value):
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


async def run(args: argparse.Namespace) -> int:
    cfg = Config.load(args.env)
    service = ProfileService(cfg)
    try:
        profile = await service.query(args.handle, use_cache=not args.no_cache)
    except Exception as exc:
        print(f"查询失败: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(asdict(profile), ensure_ascii=False, indent=2, default=_jsonable))
        return 0
    print(render_text(profile, cfg.timezone))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="HaulMP 玩家查询")
    parser.add_argument("handle", help="HaulMP 用户名 / HMP 编号")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--no-cache", action="store_true", help="跳过缓存")
    parser.add_argument("--env", default=".env", help=".env 路径")
    args = parser.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())

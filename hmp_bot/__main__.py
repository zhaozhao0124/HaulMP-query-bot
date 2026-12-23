from __future__ import annotations

import asyncio
import logging
import signal
import sys

from .bot import HmpBot
from .config import Config


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    logging.getLogger("asyncio").setLevel(logging.WARNING)


async def main() -> int:
    cfg = Config.load()
    setup_logging(cfg.log_level)
    log = logging.getLogger("hmp-bot")
    log.info("HaulMP 查询机器人启动（不需要 @）")
    log.info("OneBot: %s", cfg.ws_url)
    log.info("触发词: %s", " / ".join(cfg.trigger_words))
    log.info("数据源: HaulMP（forum.haulmp.com）")

    bot = HmpBot(cfg)
    task = asyncio.create_task(bot.run())

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):
            pass

    try:
        done, _ = await asyncio.wait({task, asyncio.create_task(stop.wait())}, return_when=asyncio.FIRST_COMPLETED)
        for item in done:
            if item is task:
                item.result()
    except asyncio.CancelledError:
        pass
    finally:
        bot.client.stop()
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except KeyboardInterrupt:
        sys.exit(0)

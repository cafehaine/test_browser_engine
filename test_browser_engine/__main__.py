import asyncio
from argparse import ArgumentParser, ArgumentDefaultsHelpFormatter, Namespace
import importlib

from yarl import URL

from test_browser_engine.chrome.base import BaseChrome


async def main(args: Namespace):
    chrome_module = importlib.import_module(
        f"test_browser_engine.chrome.{args.chrome_provider}"
    )
    chrome_class: type[BaseChrome] = chrome_module.CHROME_CLASS
    async with chrome_class(*args.url) as chrome:
        await chrome.run()


if __name__ == "__main__":
    parser = ArgumentParser(formatter_class=ArgumentDefaultsHelpFormatter)

    parser.add_argument("--chrome-provider", "-c", choices=["urwid"], default="urwid")
    parser.add_argument("url", nargs="*", type=URL)

    try:
        asyncio.run(main(parser.parse_args()))
    except KeyboardInterrupt:
        pass

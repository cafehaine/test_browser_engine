"""
An experimental python async browser.

It has many limitations, including but not limited to:
- Always assume utf-8 encoding
- Incorrect rendering of CSS
- No support for deprecated APIs
- Only HTML5 (no xhtml, xml+xslt, …)

Inspired by: https://browser.engineering/
"""

import asyncio
from dataclasses import dataclass, field
from enum import Enum, auto
import html
from io import BytesIO
import re
import time
import traceback
from types import TracebackType
from typing import AsyncContextManager, Callable, Self

from aiohttp import ClientSession
from yarl import URL

VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)


@dataclass
class Selector:
    """A CSS selector."""


@dataclass
class Value:
    """A CSS value."""


@dataclass
class Rule:
    """A CSS rule."""

    selector: Selector
    properties: dict[str, Value] = field(default_factory=dict)

    nested_rules: list[Rule | AtRule] = field(default_factory=list)


@dataclass
class AtRule:
    """A CSS at-rule."""


@dataclass
class StyleSheet:
    """A CSS style sheet."""

    rules: list[Rule | AtRule] = field(default_factory=list)


@dataclass
class DOM:
    """The Document Object Model."""

    # See: https://html.spec.whatwg.org/#writing

    class GlobalState(Enum):
        BEFORE_DOCTYPE = auto()
        INSIDE_DOC = auto()

    class ParserState(Enum):
        INITIAL = auto()
        OPENING_TAG = auto()
        ATTRIBUTE_NAME = auto()
        ATTRIBUTE_VALUE = auto()
        UNQUOTED_ATTRIBUTE_VALUE = auto()
        CLOSING_TAG = auto()
        TEXT_NODE = auto()

    encoding: str = "utf-8"
    remaining_data: BytesIO = field(default_factory=BytesIO)
    root: "Element | TextNode | None" = None
    node_being_generated: "Element | TextNode | None" = None

    def feed(self, new_data: bytes, *, at_eof: bool) -> None:
        """Feed some data to generate the DOM tree."""
        self.remaining_data.write(new_data)
        data = self.remaining_data.getvalue()
        self.remaining_data.truncate(0)

        state = self.ParserState.INITIAL
        while data:
            print("Data to parse:", data[:20], "state", state)
            match state:
                case self.ParserState.INITIAL:
                    if data[0:2] == b"</":
                        data = data[2:]
                        state = self.ParserState.CLOSING_TAG
                    elif data[0:1] == b"<":
                        data = data[1:]
                        state = self.ParserState.OPENING_TAG
                    else:
                        state = self.ParserState.TEXT_NODE

                case self.ParserState.OPENING_TAG:

                    raise NotImplementedError()

                case self.ParserState.ATTRIBUTE_NAME:
                    raise NotImplementedError()

                case self.ParserState.ATTRIBUTE_VALUE:
                    raise NotImplementedError()

                case self.ParserState.UNQUOTED_ATTRIBUTE_VALUE:
                    raise NotImplementedError()

                case self.ParserState.CLOSING_TAG:
                    raise NotImplementedError()

                case self.ParserState.TEXT_NODE:
                    index = data.find(b"<")
                    if index == -1:
                        node = TextNode(..., html.unescape(data.decode(self.encoding)))
                        print("Text node", node.text)
                        data = b""
                        state = self.ParserState.INITIAL
                    else:
                        node = TextNode(
                            ..., html.unescape(data[0:index].decode(self.encoding))
                        )
                        data = data[index:]
                    print("Text node", repr(node.text))
                    state = self.ParserState.INITIAL

            time.sleep(0.1)

        if at_eof:
            print("Done.")
        else:
            self.remaining_data.write(data)


@dataclass
class ContentType:
    """
    The representation of the Content-Type HTTP header as defined by RFC 9110.
    """

    media_type: str
    encoding: str | None = None
    boundary: str | None = None

    @classmethod
    def parse(cls, header: str) -> Self:
        match = re.match(
            r"(?P<media_type>[a-z]+/[a-z0-9.+-]+)(?:;\s*(?:boundary=(?P<boundary>.{1,70})|charset=(?P<charset>.*)))?",
            header,
            re.IGNORECASE,
        )
        if match is None:
            print("Could not parse Content-Type header:", repr(header))
            return cls("application/octet-stream")
        groups = match.groupdict()
        return cls(
            groups["media_type"],
            encoding=groups.get("encoding"),
            boundary=groups.get("boundary"),
        )

    def __str__(self):
        if self.encoding:
            return f"{self.media_type}; charset={self.encoding}"
        elif self.boundary:
            return f"{self.media_type}; boundary={self.boundary}"
        return self.media_type


@dataclass
class BrowserWindow:
    """The window in a context of a web browser (a tab/popup)."""

    session: ClientSession
    on_close: Callable[[Self], None]
    history: list[URL] = field(default_factory=list)
    history_index: int = 0
    navigation_task: asyncio.Task[None] | None = None
    dom: DOM = field(default_factory=DOM)

    def navigate_done(self, task: asyncio.Task[None]) -> None:
        exc = task.exception()
        if exc is not None:
            print("Navigation failed:")
            traceback.print_exception(type(exc), exc, exc.__traceback__)
        self.navigation_task = None

    async def _navigate(self, url: URL) -> None:
        async with self.session.get(url) as response:
            content_type = ContentType.parse(response.headers["Content-Type"])
            if content_type.media_type != "text/html":
                print("Non html page", repr(content_type.media_type))
                self.dom = DOM()
                self.dom.feed(
                    f"<html><head><title>Unsupported content</title></head><body><p>Unsupported content-type: {html.escape(content_type.media_type)!r}</p></body></html>".encode(),
                    at_eof=True,
                )
            else:
                self.dom = DOM(encoding=content_type.encoding or "utf-8")
                async for chunk in response.content.iter_any():
                    self.dom.feed(chunk, at_eof=response.content.at_eof())

    def cancel_navigation(self) -> None:
        if self.navigation_task is not None:
            self.navigation_task.cancel()

    def navigate(self, url: URL) -> None:
        self.cancel_navigation()

        if not self.history:
            self.history.append(url)
        else:
            self.history = self.history[0 : self.history_index]
            self.history.append(url)
            self.history_index += 1

        self.navigation_task = asyncio.create_task(self._navigate(url))
        self.navigation_task.add_done_callback(self.navigate_done)


@dataclass
class Window:
    """A window in the context of the OS (including chrome)."""

    session: ClientSession
    on_close: Callable[[Self], None]
    """Called when this window is closed."""
    browser_windows: list[BrowserWindow] = field(default_factory=list)
    """The browser windows in this OS window."""
    is_popup: bool = False
    """If is popup, a reduced chrome will be shown, and only one tab is allowed."""

    def on_tab_closed(self, browser_window: BrowserWindow) -> None:
        self.browser_windows.remove(browser_window)
        if not self.browser_windows:
            self.on_close(self)

    def new_tab(self, url: URL) -> None:
        browser_window = BrowserWindow(
            session=self.session, on_close=self.on_tab_closed
        )
        browser_window.navigate(url)
        self.browser_windows.append(browser_window)


@dataclass
class Browser(AsyncContextManager["Browser"]):
    """A whole browser instance."""

    windows: list[Window] = field(default_factory=list)
    session: ClientSession = field(default_factory=ClientSession)
    stop_event: asyncio.Event = field(default_factory=asyncio.Event)

    async def __aenter__(self) -> "Browser":
        await self.session.__aenter__()
        return await super().__aenter__()

    def on_window_closed(self, window: Window) -> None:
        self.windows.remove(window)
        if not self.windows:
            self.stop_event.set()

    def new_window(self, url: URL) -> None:
        window = Window(session=self.session, on_close=self.on_window_closed)
        window.new_tab(url)
        self.windows.append(window)

    async def run(self) -> None:
        await self.stop_event.wait()

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
        /,
    ) -> None:
        await self.session.__aexit__(exc_type, exc_value, traceback)
        return None


async def main():
    async with Browser() as browser:
        browser.new_window(URL("https://marginalia-search.com/"))
        try:
            await browser.run()
        except asyncio.CancelledError:
            pass


if __name__ == "__main__":
    asyncio.run(main())

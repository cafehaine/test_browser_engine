from abc import abstractmethod
import asyncio
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
import html
import traceback
from types import TracebackType
from typing import Callable, Self

from aiohttp import (
    ClientResponse,
    RequestInfo,
    StreamReader,
)
from aiohttp.base_protocol import BaseProtocol
from aiohttp.client import ClientSession
from aiohttp.helpers import TimerContext
from aiohttp.typedefs import LooseHeaders, StrOrURL
from multidict import CIMultiDict, CIMultiDictProxy
from yarl import URL

from ..html_parser import Document
from ..utils import ContentType
from ..about_pages import route_request


@dataclass
class BrowserWindow:
    """The window in a context of a web browser (a tab/popup)."""

    session: ClientSession
    on_close: Callable[[Self], None] | None = None
    on_document_changed: Callable[[Document], None] | None = None
    history: list[URL] = field(default_factory=list)
    history_index: int = 0
    navigation_task: asyncio.Task[None] | None = None
    dom: Document = field(default_factory=Document)
    url: URL = URL("about:blank")

    def navigate_done(self, task: asyncio.Task[None]) -> None:
        exc = task.exception()
        if exc is not None:
            if isinstance(exc, Exception):
                print("Navigation failed:")
                traceback.print_exception(type(exc), exc, exc.__traceback__)
            else:
                raise exc
        self.navigation_task = None

    async def _navigate(self, url: URL) -> None:
        async with self.session.get(url) as response:
            content_type = ContentType.parse(response.headers["Content-Type"])
            if content_type.media_type != "text/html":
                self.dom = Document()
                self.dom.feed(
                    "<html><head><title>Unsupported content</title></head><body><p>Unsupported content-type: "
                    + repr(html.escape(content_type.media_type))
                    + "</p></body></html>",
                )
                if self.on_document_changed is not None:
                    self.on_document_changed(self.dom)
            else:
                self.dom = Document()
                if self.on_document_changed is not None:
                    self.on_document_changed(self.dom)
                async for chunk in response.content.iter_any():
                    # NOTE: Not great, a single glyph might get split between chunks…
                    decoded = chunk.decode(
                        content_type.encoding or "utf-8", errors="replace"
                    )
                    self.dom.feed(decoded)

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


class FakeStreamReader(StreamReader):
    def __init__(self, loop: asyncio.AbstractEventLoop, body: bytes) -> None:
        super().__init__(BaseProtocol(loop), 0, loop=loop)
        self.feed_data(body)
        self.feed_eof()


class AboutClientSession(ClientSession):
    async def _request(
        self,
        method: str,
        str_or_url: StrOrURL,
        *,
        headers: LooseHeaders | None = None,
        **kwargs,
    ) -> ClientResponse:
        url = URL(str_or_url)
        if url.scheme == "about":
            response = ClientResponse(
                method,
                url,
                writer=None,
                continue100=None,
                timer=TimerContext(self.loop),
                request_info=RequestInfo(
                    url, method, CIMultiDictProxy(self._prepare_headers(headers))
                ),
                traces=[],
                loop=self.loop,
                session=self,
            )
            about_response = route_request(
                method, url, CIMultiDictProxy(self._prepare_headers(headers))
            )
            response.status = about_response.status
            response.content = FakeStreamReader(self.loop, about_response.body)
            response._headers = CIMultiDictProxy(CIMultiDict(about_response.headers))
            return response
        return await super()._request(method, url, headers=headers, **kwargs)


class BaseChrome(AbstractAsyncContextManager):

    def __init__(self, *initial_urls: URL) -> None:
        self._initial_urls = initial_urls
        self._session: ClientSession

    async def __aenter__(self) -> Self:
        self._session = await AboutClientSession().__aenter__()
        return self

    @abstractmethod
    async def run(self) -> None: ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
        /,
    ) -> bool | None:
        await self._session.__aexit__(exc_type, exc_value, traceback)
        return None

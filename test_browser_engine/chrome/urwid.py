import asyncio
from dataclasses import dataclass
from typing import Callable, ClassVar, Hashable, Literal, Self
import urwid
from yarl import URL

from test_browser_engine.html_parser import Document, Element

from .base import BaseChrome, BrowserWindow


class UrlEdit(urwid.Edit):
    signals: ClassVar[list[str]] = [*urwid.Edit.signals, "submit"]

    def __init__(
        self,
        caption: str | tuple[Hashable, str] | list[str | tuple[Hashable, str]] = "",
        edit_text: str = "",
        align: Literal["left", "center", "right"] | urwid.Align = urwid.Align.LEFT,
        wrap: (
            Literal["space", "any", "clip", "ellipsis"] | urwid.WrapMode
        ) = urwid.WrapMode.SPACE,
        allow_tab: bool = False,
        edit_pos: int | None = None,
        layout: urwid.text_layout.TextLayout = None,
        mask: str | None = None,
    ) -> None:
        super().__init__(
            caption,
            edit_text,
            multiline=False,
            align=align,
            wrap=wrap,
            allow_tab=allow_tab,
            edit_pos=edit_pos,
            layout=layout,
            mask=mask,
        )

    def keypress(self, size: tuple[int], key: str) -> str | None:
        if key == "enter":
            self.highlight = None
            self._emit("submit", self.get_edit_text())
            return None
        return super().keypress(size, key)


@dataclass
class UrwidTab:
    tab_button: urwid.Button
    chrome: UrwidChrome
    browser: BrowserWindow
    on_close_callback: Callable[[Self], None] | None = None
    widget: urwid.Widget = urwid.Text("")

    def redraw(self, root: Element):
        print("REDRAW", str(root)[:100])

    def _on_tree_root_modified(self, root: Element) -> None:
        self.redraw(root)

    def _on_tree_set(self, element: Element) -> None:
        element.modified_callback = self._on_tree_root_modified
        self.redraw(element)

    def _on_document_changed(self, document: Document) -> None:
        document._on_tree_set = self._on_tree_set

    def __post_init__(self) -> None:
        self.browser.on_document_changed = self._on_document_changed


class UrwidChrome(BaseChrome):
    def __init__(self, *initial_urls: URL) -> None:
        super().__init__(*initial_urls)
        self._tabs_listbox: urwid.ListBox
        self._tab_contents_frame: urwid.Frame
        self._url_input: urwid.Edit
        self._current_tab: UrwidTab
        self._tabs: list[UrwidTab] = []
        self._browser_stop: asyncio.Event

    def build_chrome_widgets(self) -> urwid.Widget:
        self._tabs_listbox = urwid.ListBox([])
        sidebar = urwid.Frame(
            self._tabs_listbox,
            footer=urwid.Pile(
                [
                    urwid.Divider("-"),
                    urwid.Button(
                        "New tab",
                        on_press=lambda _: self._focus_tab(
                            self.new_tab(URL("about:blank"))
                        ),
                    ),
                ]
            ),
        )
        self._url_input = UrlEdit(wrap="ellipsis")
        urwid.connect_signal(
            self._url_input,
            "submit",
            lambda _, url: self._current_tab.browser.navigate(URL(url)),
        )
        self._tab_contents_frame = urwid.Frame(
            urwid.SolidFill(),
            header=urwid.Pile(
                [
                    urwid.Columns(
                        [
                            (
                                "pack",
                                urwid.Button(
                                    "Close Tab",
                                    on_press=lambda _: self._close_current_tab(),
                                ),
                            ),
                            ("pack", urwid.Text("[")),
                            self._url_input,
                            ("pack", urwid.Text("]")),
                            ("pack", urwid.Button("Refresh/Cancel")),
                            ("pack", urwid.Button("Downloads")),
                        ],
                    ),
                    urwid.Divider("-"),
                ]
            ),
        )
        return urwid.Columns(
            [
                (20, sidebar),
                (1, urwid.SolidFill("|")),
                self._tab_contents_frame,
            ],
            dividechars=1,
        )

    def _close_current_tab(self) -> None:
        current_tab = self._current_tab
        current_tab.browser.cancel_navigation()
        self._on_tab_closed(current_tab)

    def _on_tab_closed(self, tab: UrwidTab) -> None:
        tab_index = self._tabs.index(tab)
        self._tabs.remove(tab)
        if not self._tabs:
            self._browser_stop.set()
        else:
            self._focus_tab(self._tabs[min(tab_index, len(self._tabs) - 1)])

    def _focus_tab(self, tab: UrwidTab) -> None:
        self._url_input.set_edit_text(str(tab.browser.url))
        self._current_tab = tab

    def new_tab(self, url: URL) -> UrwidTab:
        button = urwid.Button(str(url))
        window = BrowserWindow(self._session, url=url)
        tab = UrwidTab(
            button,
            self,
            window,
            self._on_tab_closed,
        )
        urwid.connect_signal(button, "click", lambda _: self._focus_tab(tab))
        self._tabs.append(tab)
        self._tabs_listbox.body += [button]  # type: ignore
        window.navigate(url)
        return tab

    async def run(self) -> None:
        self._browser_stop = asyncio.Event()
        self._urwid_loop = urwid.MainLoop(
            self.build_chrome_widgets(),
            event_loop=urwid.AsyncioEventLoop(loop=asyncio.get_running_loop()),
        )
        first_tab: UrwidTab
        if self._initial_urls:
            for index, url in enumerate(self._initial_urls):
                tab = self.new_tab(url)
                if index == 0:
                    first_tab = tab
        else:
            first_tab = self.new_tab(URL("about:blank"))
        with self._urwid_loop.start():
            self._focus_tab(first_tab)  # type: ignore
            await self._browser_stop.wait()


CHROME_CLASS = UrwidChrome

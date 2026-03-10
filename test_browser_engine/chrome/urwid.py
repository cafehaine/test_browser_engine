import asyncio
from dataclasses import dataclass
from typing import Callable, Self
import urwid
from yarl import URL

from .base import BaseChrome, BrowserWindow


@dataclass
class UrwidTab:
    tab_button: urwid.Button
    chrome: UrwidChrome
    browser: BrowserWindow
    on_close_callback: Callable[[Self], None] | None = None
    widget: urwid.Widget = urwid.Text("")


class UrwidChrome(BaseChrome):
    def __init__(self, *initial_urls: URL) -> None:
        super().__init__(*initial_urls)
        self._tabs_listbox: urwid.ListBox
        self._tab_contents_frame: urwid.Frame
        self._tabs: list[UrwidTab] = []

    def build_chrome_widgets(self) -> urwid.Widget:
        self._tabs_listbox = urwid.ListBox([])
        sidebar = urwid.Frame(
            self._tabs_listbox,
            footer=urwid.Pile(
                [
                    urwid.Divider("-"),
                    urwid.Button(
                        "New tab", on_press=lambda _: self.new_tab(URL("about:blank"))
                    ),
                ]
            ),
        )
        self._tab_contents_frame = urwid.Frame(
            urwid.SolidFill(),
            header=urwid.Pile(
                [
                    urwid.Columns(
                        [
                            ("pack", urwid.Button("Close Tab")),
                            ("pack", urwid.Text("[")),
                            urwid.Edit(wrap="ellipsis"),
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

    def _on_tab_closed(self, tab: UrwidTab) -> None:
        # Remove tab button
        ...  # TODO
        # Switch content frame if needed
        ...  # TODO
        # Close browser if needed
        ...  # TODO

    def _focus_tab(self, tab: UrwidTab) -> None: ...  # TODO

    def new_tab(self, url: URL) -> UrwidTab:
        button = urwid.Button(str(url))
        window = BrowserWindow(self._session)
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
            while True:
                await asyncio.sleep(1)


CHROME_CLASS = UrwidChrome

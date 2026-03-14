"""
A basic, streaming HTML5 parser.

It is meant to be able to parse valid HTML5 markup, with some support for some
invalid markup.

My main goal is to be able to load most sites that I use daily:
- wikipedia.org
- docs.python.org
- pypi.org
- wiki.archlinux.org

Known quirks:
- DOCTYPES don't support legacy strings, and are allowed anywhere in the
  document
- CDATA aren't supported
- <meta charset=...> is ignored
"""

from dataclasses import dataclass, field
from enum import Enum, auto
import html
import re
from typing import Callable, Self

VOID_TAG_NAMES = frozenset(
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
        "source",
        "track",
        "wbr",
    }
)
"""
Tag names of void HTML5 elements.

See here for the list: https://html.spec.whatwg.org/multipage/syntax.html#void-elements
"""
CHAR_TAG_NAMES = frozenset(
    {
        "script",
        "style",
    }
)
"""
Tag names where contents are interpreted literally.

See here for the list: https://html.spec.whatwg.org/multipage/syntax.html#raw-text-elements
"""


class TokenizerState(Enum):
    """Possible states for the HTML5 tokenizer."""

    INITIAL = auto()
    IN_TAG_DECLARATION = auto()
    """
    Inside an opening tag.

    Waiting for an attribute name or the end of the tag.
    """
    TAG_ATTRIBUTE = auto()
    """
    Inside an opening tag, but an attribute name's was read.

    Waiting for an equal sign, an other attribute's name, or the end of the tag.
    """
    TAG_VALUE = auto()
    """
    Inside an opening tag, and waiting for an attribute's value.
    """
    IN_CHAR_TAG = auto()
    """Used for <style> and <script> tags, as their contents are to be interpreted literally."""
    IN_COMMENT = auto()


@dataclass
class TextNode:
    """An HTML text node."""

    text: str
    parent: "Element | None" = None
    modified_callback: Callable[[Self], None] | None = None

    def __eq__(self, value: object, /) -> bool:
        if not isinstance(value, TextNode):
            return False
        return self.text == value.text

    def on_modified(self) -> None:
        if self.modified_callback is not None:
            self.modified_callback(self)
        else:
            if self.parent is not None:
                self.parent.on_modified()

    def __str__(self) -> str:
        return html.escape(self.text)


@dataclass
class Element:
    """An HTML element."""

    name: str
    attributes: dict[str, str | None] = field(default_factory=dict)
    children: list["Element | TextNode"] = field(default_factory=list)
    parent: "Element | None" = None
    modified_callback: Callable[[Self], None] | None = None

    def __post_init__(self) -> None:
        for child in self.children:
            child.parent = self

    def __eq__(self, value: object, /) -> bool:
        if not isinstance(value, Element):
            return False
        return (
            self.name == value.name
            and self.attributes == value.attributes
            and self.children == value.children
        )

    def on_modified(self) -> None:
        if self.modified_callback is not None:
            self.modified_callback(self)
        else:
            if self.parent is not None:
                self.parent.on_modified()

    def __str__(self) -> str:
        output = ["<", self.name]
        for name, value in self.attributes.items():
            output.append(" ")
            output.append(name)
            if value is not None:
                output.append("=")
                # TODO escape value properly :)
                output.append(value)
        output.append(">")
        if self.name in VOID_TAG_NAMES:
            if self.children:
                print("A child was added to a void tag!")
            return "".join(output)
        for child in self.children:
            if isinstance(child, TextNode) and self.name in CHAR_TAG_NAMES:
                output.append(child.text)
            else:
                output.append(str(child))
        output.append("</")
        output.append(self.name)
        output.append(">")
        return "".join(output)


class Document:
    """An HTML document."""

    def __init__(self, on_tree_set: Callable[[Element], None] | None = None) -> None:
        self._tree: Element | None = None
        self._on_tree_set = on_tree_set
        self._current_element: Element | None = None
        self._tokenizer_state = TokenizerState.INITIAL
        self._buffered_data: str = ""
        self._node_name_being_read: str
        self._node_attributes: dict[str, str | None]

    @property
    def tree(self) -> Element | None:
        return self._tree

    def _add_node(self, tag_name: str, attributes: dict[str, str | None]) -> None:
        lowered = tag_name.lower()
        if lowered in VOID_TAG_NAMES:
            assert self._tree is not None
            assert self._current_element is not None
            element = Element(tag_name, attributes, parent=self._current_element)
            self._current_element.children.append(element)
        else:
            element = Element(name=lowered, attributes=attributes)
            if self._tree is None:
                self._tree = element
                self._current_element = element
                if self._on_tree_set is not None:
                    self._on_tree_set(element)
            else:
                assert self._current_element is not None
                element.parent = self._current_element
                self._current_element.children.append(element)
                self._current_element = element

    def _add_text(self, text: str) -> None:
        if self._tree is None or self._current_element is None:
            if not text.strip():
                return
            raise NotImplementedError(
                "Tried to add a text node, but no root node found!"
            )
        else:
            assert self._current_element is not None
            if not self._current_element.children:
                self._current_element.children.append(
                    TextNode(text, parent=self._current_element)
                )
                self._current_element.on_modified()

            elif isinstance(self._current_element.children[-1], TextNode):
                self._current_element.children[-1].text += text
                self._current_element.children[-1].on_modified()

            else:
                self._current_element.children.append(
                    TextNode(text, parent=self._current_element)
                )
                self._current_element.on_modified()

    def feed(self, data: str) -> None:
        self._buffered_data += data
        while self._buffered_data:
            match self._tokenizer_state:
                case TokenizerState.INITIAL:
                    # Doctypes
                    if match := re.match(
                        r"<!doctype\s+html\s*>",
                        self._buffered_data,
                        flags=re.IGNORECASE,
                    ):
                        self._buffered_data = self._buffered_data[len(match[0]) :]

                    # Comments
                    elif self._buffered_data.startswith("<!--"):
                        self._buffered_data = self._buffered_data[4:]
                        self._tokenizer_state = TokenizerState.IN_COMMENT

                    # Tags without attributes
                    elif match := re.match(
                        r"<([a-z0-9]+)\s*/?>", self._buffered_data, flags=re.IGNORECASE
                    ):
                        self._add_node(match[1], {})
                        self._buffered_data = self._buffered_data[len(match[0]) :]
                        if match[1].lower() in CHAR_TAG_NAMES:
                            self._tokenizer_state = TokenizerState.IN_CHAR_TAG
                        else:
                            pass  # Stay in initial state

                    # Tags with attributes
                    elif match := re.match(
                        r"<([a-z0-9]+)\s+", self._buffered_data, flags=re.IGNORECASE
                    ):
                        self._buffered_data = self._buffered_data[len(match[0]) :]
                        self._tokenizer_state = TokenizerState.IN_TAG_DECLARATION
                        self._node_name_being_read = match[1]
                        self._node_attributes = {}

                    # Text
                    elif match := re.match(r"[^<]+", self._buffered_data):
                        self._buffered_data = self._buffered_data[len(match[0]) :]
                        self._add_text(match[0])

                    # Unescaped open tag
                    elif match := re.match(r"<(?=[<\s])", self._buffered_data):
                        self._buffered_data = self._buffered_data[len(match[0]) :]
                        self._add_text(match[0])

                    # Closing tag
                    elif match := re.match(
                        r"</([a-z0-9]+)\s*>", self._buffered_data, flags=re.IGNORECASE
                    ):
                        closed_tag = match[1].lower()
                        while True:
                            assert self._current_element is not None
                            if self._current_element.name == closed_tag:
                                break
                            print(
                                f"Unmatched closing tag! Current: {self._current_element.name!r}, closing tag: {closed_tag!r} Checking parent"
                            )
                            self._current_element = self._current_element.parent
                        self._current_element = self._current_element.parent
                        self._buffered_data = self._buffered_data[len(match[0]) :]

                    else:
                        # We probably need more data
                        return

                case TokenizerState.IN_TAG_DECLARATION:
                    # Attribute
                    if match := re.match(
                        r"([^\x7f-\x9f \"'>/=]+)(?=[\s=>])",
                        self._buffered_data,
                    ):
                        self._attribute_name_being_read = match[1]
                        self._buffered_data = self._buffered_data[len(match[0]) :]
                        self._tokenizer_state = TokenizerState.TAG_ATTRIBUTE

                    # End of tag
                    elif match := re.match(r"/?>", self._buffered_data):
                        self._buffered_data = self._buffered_data[len(match[0]) :]
                        self._add_node(
                            self._node_name_being_read, self._node_attributes
                        )
                        self._tokenizer_state = (
                            TokenizerState.IN_CHAR_TAG
                            if self._node_name_being_read.lower() in CHAR_TAG_NAMES
                            else TokenizerState.INITIAL
                        )

                    # Whitespace
                    elif match := re.match(r"\s+", self._buffered_data):
                        self._buffered_data = self._buffered_data[len(match[0]) :]

                    else:
                        # We probably need more data
                        return

                case TokenizerState.TAG_ATTRIBUTE:
                    # Attribute
                    if match := re.match(r"=\s*", self._buffered_data):
                        self._buffered_data = self._buffered_data[len(match[0]) :]
                        self._tokenizer_state = TokenizerState.TAG_VALUE

                    # Boolean attribute and end of tag
                    elif match := re.match(r"/?>", self._buffered_data):
                        assert self._current_element is not None
                        self._node_attributes[self._attribute_name_being_read] = None
                        self._buffered_data = self._buffered_data[len(match[0]) :]
                        self._tokenizer_state = (
                            TokenizerState.IN_CHAR_TAG
                            if self._current_element.name in CHAR_TAG_NAMES
                            else TokenizerState.INITIAL
                        )
                        self._add_node(
                            self._node_name_being_read, self._node_attributes
                        )

                    # Boolean attribute and new attribute
                    elif match := re.match(
                        r"(?=[^\x7f-\x9f \"'>/=])", self._buffered_data
                    ):
                        self._node_attributes[self._attribute_name_being_read] = None
                        self._tokenizer_state = TokenizerState.IN_TAG_DECLARATION

                    # Whitespace
                    elif match := re.match(r"\s+", self._buffered_data):
                        self._buffered_data = self._buffered_data[len(match[0]) :]

                    else:
                        # We probably need more data
                        return

                case TokenizerState.TAG_VALUE:
                    # Quoted attribute
                    if self._buffered_data.startswith(('"', "'")):
                        quote_char = self._buffered_data[0]
                        match = re.search(
                            re.escape(quote_char) + r"\s*",
                            self._buffered_data[1:],
                            flags=re.MULTILINE,
                        )
                        if match is not None:
                            self._node_attributes[self._attribute_name_being_read] = (
                                self._buffered_data[1 : match.start() + 1]
                            )
                            self._buffered_data = self._buffered_data[match.end() + 1 :]
                            self._tokenizer_state = TokenizerState.IN_TAG_DECLARATION
                        else:
                            # We probably need more data
                            return

                    # Unquoted attribute
                    else:
                        match = re.match(r"[^>\s]+\s*(?=[>\s])", self._buffered_data)
                        if match is not None:
                            # TODO unquote value
                            self._node_attributes[self._attribute_name_being_read] = (
                                match[0]
                            )
                            self._buffered_data = self._buffered_data[len(match[0]) :]
                            self._tokenizer_state = TokenizerState.IN_TAG_DECLARATION
                        else:
                            # We probably need more data
                            return

                case TokenizerState.IN_CHAR_TAG:
                    assert self._current_element is not None
                    match = re.search(
                        r"</" + re.escape(self._current_element.name) + r"\s*>",
                        self._buffered_data,
                        flags=re.IGNORECASE,
                    )
                    if match is not None:
                        self._add_text(self._buffered_data[: match.start()])
                        self._buffered_data = self._buffered_data[match.end() :]
                        self._current_element = self._current_element.parent
                        self._tokenizer_state = TokenizerState.INITIAL
                    else:
                        # We probably need more data
                        return

                case TokenizerState.IN_COMMENT:
                    index = self._buffered_data.find("-->")
                    if index == -1:
                        # We probably need more data
                        return
                    self._buffered_data = self._buffered_data[index + 3 :]
                    self._tokenizer_state = TokenizerState.INITIAL


if __name__ == "__main__":
    from argparse import ArgumentParser

    parser = ArgumentParser()
    parser.add_argument("html_file")
    args = parser.parse_args()

    with open(args.html_file, "r") as file:
        document = Document()
        while True:
            chunk = file.read(1024)
            if not chunk:
                break
            document.feed(chunk)

    print(document.tree)

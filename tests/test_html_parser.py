from pathlib import Path

import pytest

from test_browser_engine.html_parser import Document, Element, TextNode


def test_iterative_parsing():
    """Ensure iterative parsing works as expected."""
    document = Document()
    document.feed("<!DOCTYPE HTML>\n<htm")
    assert document.tree == None

    document.feed("l lang")
    assert document.tree == None

    document.feed('="fr">')
    assert document.tree == Element("html", attributes={"lang": "fr"})

    document.feed("<head><title>test ")
    assert document.tree == Element(
        "html",
        attributes={"lang": "fr"},
        children=[
            Element(
                "head",
                children=[
                    Element(
                        "title",
                        children=[
                            TextNode(
                                "test ",
                            ),
                        ],
                    ),
                ],
            ),
        ],
    )

    document.feed("page</title></head></html>")
    assert document.tree == Element(
        "html",
        attributes={"lang": "fr"},
        children=[
            Element(
                "head",
                children=[
                    Element(
                        "title",
                        children=[
                            TextNode(
                                "test page",
                            ),
                        ],
                    ),
                ],
            ),
        ],
    )


@pytest.mark.parametrize(
    ["raw_html", "expected"],
    [
        (
            "<!-- Test :) --><p>hello<!--test 2 --></p>",
            Element("p", children=[TextNode("hello")]),
        ),
        (
            "<style>Raw text element! <> no escapes needed!</style>",
            Element(
                "style", children=[TextNode("Raw text element! <> no escapes needed!")]
            ),
        ),
    ],
    ids=["comment", "raw_text_element"],
)
def test_parser(raw_html: str, expected: Element):
    document = Document()
    document.feed(raw_html)
    assert document.tree == expected


@pytest.mark.parametrize(
    "path",
    [
        ("./en.wikipedia.org_python.html"),
        ("./docs.python.org_re.html"),
        ("./pypi.org_aiohttp.html"),
        ("./wiki.archlinux.org_python.html"),
    ],
)
def test_parse_real_document(path: str):
    with open(Path(__file__).parent / path, "r") as file:
        document = Document()
        document.feed(file.read())

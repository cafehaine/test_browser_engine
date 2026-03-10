from dataclasses import dataclass
from typing import Callable

from multidict import CIMultiDictProxy
from yarl import URL


@dataclass
class AboutResponse:
    status: int
    headers: dict[str, str]
    body: bytes


AboutRoute = Callable[[URL, CIMultiDictProxy], AboutResponse]

ROUTES: dict[tuple[str, str], AboutRoute] = {}


def register_route[T: AboutRoute](method: str, path: str) -> Callable[[T], T]:
    def wrapper(route: T) -> T:
        ROUTES[(method, path)] = route
        return route

    return wrapper


@register_route("GET", "blank")
def blank(url: URL, headers: CIMultiDictProxy) -> AboutResponse:
    return AboutResponse(
        200,
        {"content-type": "text/html"},
        b"<!DOCTYPE HTML><html><head><title>about:blank</title></head><body></body></html>",
    )


def route_request(method: str, url: URL, headers: CIMultiDictProxy) -> AboutResponse:
    # TODO
    return AboutResponse(
        404,
        {"content-type": "text/html"},
        b"<!DOCTYPE HTML><html><head><title>About page not found</title></head><body><p>Requested about page not found</p></body></html>",
    )

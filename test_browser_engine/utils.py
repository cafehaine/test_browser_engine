from dataclasses import dataclass
import re
from typing import Self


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

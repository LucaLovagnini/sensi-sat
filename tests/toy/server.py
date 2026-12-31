"""The producers' servers, on this machine: `requests` answered from a dictionary.

Nothing is looked up or connected, so rule 1 of tests/conftest.py is never tested here. An
address that was not planted answers 404, as the real servers do for a tile that is all sea.
"""

from __future__ import annotations

import json

import requests


class Answer:
    """The part of `requests.Response` that the package uses."""

    def __init__(self, url: str, status: int, body: bytes, breaks_after: int | None = None) -> None:
        self.url, self.status_code, self.content = url, status, body
        self.headers = {"Content-Length": str(len(body))}
        self.breaks_after = breaks_after

    @property
    def text(self) -> str:
        return self.content.decode()

    def json(self):
        return json.loads(self.content)

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} for {self.url}")

    def iter_content(self, chunk_size: int):
        # In small pieces whatever was asked for, so that a download has a middle.
        step = max(1, len(self.content) // 3)
        for start in range(0, len(self.content), step):
            if self.breaks_after is not None and start >= self.breaks_after:
                raise requests.ConnectionError("the connection was lost")
            yield self.content[start:start + step]

    def __enter__(self) -> Answer:
        return self

    def __exit__(self, *exc) -> None:
        pass


class Server:
    """What is online. Tests change it: `files[url] = bytes`, `down = True`, `breaks[url] = 100`."""

    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = dict(files)
        self.breaks: dict[str, int] = {}         # the connection is lost after so many bytes
        self.down = False
        self.asked: list[tuple[str, str]] = []   # ("GET", url), in order

    def _answer(self, method: str, url: str) -> Answer:
        self.asked.append((method, url))
        if self.down:
            raise requests.ConnectionError("no route to the server")
        # A search has its question in the address: the longest planted beginning answers.
        found = url if url in self.files else max((u for u in self.files if u.endswith("*") and url.startswith(u[:-1])),
                                                  key=len, default=None)
        if found is None:
            return Answer(url, 404, b"not found")
        return Answer(url, 200, self.files[found], self.breaks.get(url))

    def get(self, url, **options) -> Answer:
        return self._answer("GET", url)

    def head(self, url, **options) -> Answer:
        return self._answer("HEAD", url)

    def post(self, url, **options) -> Answer:
        self.sent = options.get("data")
        return self._answer("POST", url)

    def downloads(self) -> list[str]:
        return [url for method, url in self.asked if method == "GET"]

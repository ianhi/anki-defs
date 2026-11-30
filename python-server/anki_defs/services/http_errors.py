"""``ClientError``: a 4xx answer decided anywhere below a route (parsing, a store refusing).

Raise it instead of returning an error body; the app-wide plugin in ``routes/common.py`` turns
it into ``{"error": message}`` with its status, for every route of both servers.
"""

from __future__ import annotations


class ClientError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message

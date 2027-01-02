"""Errors of the native search. Messages are fixed texts: they never carry server text."""


class NntpError(Exception):
    """Base of every NNTP failure."""


class NntpTransportError(NntpError):
    """The connection is unusable (timeout, closed, broken framing): it must be discarded."""


class NntpCommandError(NntpError):
    """The server refused one command. The reply was fully read: the connection is healthy."""

    def __init__(self, code: int) -> None:
        super().__init__(f"reply code {code}")
        self.code = code


class NntpAuthError(NntpError):
    """The credentials were refused (481/482): retrying cannot help."""


class NntpLimitError(NntpError):
    """The server refused a connection (502): too many connections or access denied."""


class SearchFailedError(Exception):
    """The search cannot go on (fatal error or a chunk that kept failing after its retries).

    The text is a fixed sentence written to the entry's log: it is safe to show.
    """


class RequestFailedError(SearchFailedError):
    """A request failed on every attempt (timeout, broken connection, corrupt data).

    The same request may still work in smaller pieces: a server can stall on one exact range.
    """

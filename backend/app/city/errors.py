"""What can go wrong when we call the city, grouped by what the caller should do."""


class CityError(Exception):
    """The city refused the request. Sending the same request again won't help."""

    def __init__(self, status: int, code: str, message: str, case_id: str | None = None) -> None:
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.case_id = case_id


class CityUnavailable(CityError):
    """The request did not happen. It is safe to send it again."""


class CityOutcomeUnknown(CityError):
    """The request may have happened. Check first, for example with LIST_REQUESTS."""

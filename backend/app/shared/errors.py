class ApplicationError(Exception):
    def __init__(self, detail: str | dict[str, str]) -> None:
        super().__init__(detail)
        self.detail = detail


class InvalidInput(ApplicationError):
    pass


class NotFound(ApplicationError):
    def __init__(self, detail: str = "Not Found") -> None:
        super().__init__(detail)


class Conflict(ApplicationError):
    pass

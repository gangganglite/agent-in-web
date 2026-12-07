from app.shared.errors import ApplicationError, InvalidInput


class InvalidPath(ApplicationError):
    pass


class UnsupportedFile(ApplicationError):
    pass


class UploadTooLarge(ApplicationError):
    pass


class UploadRejected(InvalidInput):
    pass


class ImportFailed(ApplicationError):
    pass


class WorkspaceRefreshFailed(ApplicationError):
    def __init__(self) -> None:
        super().__init__("Internal Server Error")

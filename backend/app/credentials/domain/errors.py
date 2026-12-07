from app.shared.errors import Conflict


class StaleCredential(Conflict):
    def __init__(self) -> None:
        super().__init__("凭证已被修改，请重新加载")

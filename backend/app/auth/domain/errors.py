class LoginRejected(Exception):
    pass


class LoginLocked(Exception):
    def __init__(self, seconds_left: int) -> None:
        super().__init__(seconds_left)
        self.seconds_left = seconds_left


class UsernameTaken(Exception):
    pass

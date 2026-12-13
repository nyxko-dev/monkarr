"""Individual encryption of stored secrets with the Fernet key (`MONKARR_SECRET_KEY`)."""

from cryptography.fernet import Fernet, InvalidToken


class SecretBoxError(Exception):
    """A stored secret cannot be decrypted (wrong key or damaged value); no data in the message."""


class SecretBox:
    """Encrypts/decrypts one text value at a time (the database stores the token)."""

    def __init__(self, fernet: Fernet) -> None:
        self._fernet = fernet

    def seal(self, plain: str) -> str:
        return self._fernet.encrypt(plain.encode("utf-8")).decode("ascii")

    def open(self, token: str) -> str:
        try:
            return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except InvalidToken, UnicodeError:
            raise SecretBoxError(
                "cannot decrypt a stored secret: wrong MONKARR_SECRET_KEY or damaged data"
            ) from None

"""US-4 | AC-2: the web host's password lives in the system's own password store."""
import keyring
import keyring.errors

SERVICE = "treasure-tool"


class PasswordError(Exception):
    pass


def _store():
    """Never a store that writes the password into a plain file."""
    found = keyring.get_keyring()
    for store in getattr(found, "backends", [found]):
        if store.priority >= 1:
            return store
    raise PasswordError("This computer has no password store that can be used")


def load(user):
    """None if there is no password for this user."""
    try:
        return _store().get_password(SERVICE, user)
    except keyring.errors.KeyringError as e:
        raise PasswordError("The password store did not give the password. Allow it, or enter the password again") from e


def save(user, password):
    try:
        _store().set_password(SERVICE, user, password)
    except keyring.errors.KeyringError as e:
        raise PasswordError("The password could not be saved in the password store") from e

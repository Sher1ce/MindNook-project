"""Hash the actual UTF-8 bytes including original line endings."""
from hashlib import sha256
from . import workspace


def version(content):
    return "missing" if content is None else sha256(content.encode("utf-8")).hexdigest()


def read(path, user_id):
    try:
        return workspace.read_file(path, user_id)
    except workspace.WorkspaceError as exc:
        if exc.status_code != 404:
            raise
        return None


def verify(path, user_id, expected):
    actual = version(read(path, user_id))
    return dict(path=path, expected_hash=expected, actual_hash=actual, verified=expected == actual)

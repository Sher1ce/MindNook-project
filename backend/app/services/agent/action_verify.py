"""Hash the actual UTF-8 bytes including original line endings."""
from base64 import b64decode, b64encode
from pathlib import PurePosixPath
from hashlib import sha256
from . import workspace


def version(content):
    if isinstance(content, bytes):
        return sha256(content).hexdigest()
    return "missing" if content is None else sha256(content.encode("utf-8")).hexdigest()


def snapshot(content):
    return b64encode(content).decode("ascii") if isinstance(content, bytes) else content


def restore(step):
    if (step.tool_name == "export_study_document" and step.snapshot is not None
            and PurePosixPath(step.entity_ref).suffix.lower() in workspace.BINARY_ALLOWED_EXTS):
        return b64decode(step.snapshot, validate=True)
    return step.snapshot


def read(path, user_id, *, binary=False):
    try:
        if binary:
            return workspace.read_binary_file(path, user_id=user_id)
        return workspace.read_file(path, user_id)
    except workspace.WorkspaceError as exc:
        if exc.status_code != 404:
            raise
        return None


def verify(path, user_id, expected):
    suffix = PurePosixPath(path).suffix.lower()
    content = read(path, user_id, binary=suffix in workspace.BINARY_ALLOWED_EXTS)
    actual = version(content)
    return dict(path=path, expected_hash=expected, actual_hash=actual, verified=expected == actual)

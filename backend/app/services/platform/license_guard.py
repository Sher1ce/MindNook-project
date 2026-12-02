"""Optional local trial license for desktop distributions."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import logging
from math import ceil
from pathlib import Path
import sys

from typing_extensions import TypedDict

from ... import config


LICENSE_FILENAME = "trial_license.json"
logger = logging.getLogger(__name__)


class TrialStatus(TypedDict):
    active: bool
    expired: bool
    expires_at: str | None
    days_left: int | None
    label: str | None


@dataclass(frozen=True)
class TrialLicense:
    expires_at: datetime | None = None
    label: str | None = None

    def time_left(self) -> timedelta | None:
        if self.expires_at is None:
            return None
        return self.expires_at - datetime.now(timezone.utc)

    def is_expired(self) -> bool:
        remaining = self.time_left()
        return remaining is not None and remaining <= timedelta(0)


def load_trial_license() -> TrialLicense:
    """Look beside the desktop executable, then in runtime and bundle roots."""
    folders = [config.ROOT_DIR, config.BUNDLE_DIR]
    if getattr(sys, "frozen", False):
        folders.insert(0, Path(sys.executable).resolve().parent)
    for folder in dict.fromkeys(folders):
        path = folder / LICENSE_FILENAME
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict) or not isinstance(data.get("expires_at"), str):
                raise ValueError("expires_at must be an ISO timestamp")
            expires_at = datetime.fromisoformat(data["expires_at"])
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            label = data.get("label")
            return TrialLicense(expires_at, label if isinstance(label, str) else None)
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as exc:
            logger.warning("跳过无效的试用授权文件 %s（%s）", path, type(exc).__name__)
    return TrialLicense()


def check_trial_status(trial: TrialLicense | None = None) -> TrialStatus:
    if trial is None:
        trial = load_trial_license()
    remaining = trial.time_left()
    expired = remaining is not None and remaining <= timedelta(0)
    return {
        "active": not expired,
        "expired": expired,
        "expires_at": trial.expires_at.isoformat() if trial.expires_at is not None else None,
        "days_left": max(0, ceil(remaining / timedelta(days=1))) if remaining is not None else None,
        "label": trial.label,
    }

from datetime import datetime, timedelta, timezone
import json
import subprocess
import sys

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import sessionmaker

from app import config, db
from app.main import TrialGuardMiddleware, create_app
from app.services.platform import license_guard
from scripts import build_desktop


@pytest.fixture
def license_dirs(tmp_path, monkeypatch):
    runtime = tmp_path / "runtime"
    bundle = tmp_path / "bundle"
    runtime.mkdir()
    bundle.mkdir()
    monkeypatch.setattr(config, "ROOT_DIR", runtime)
    monkeypatch.setattr(config, "BUNDLE_DIR", bundle)
    return runtime, bundle


def write_license(folder, expires_at, label=None):
    data = {"expires_at": expires_at}
    if label is not None:
        data["label"] = label
    (folder / license_guard.LICENSE_FILENAME).write_text(
        json.dumps(data, ensure_ascii=False), encoding="utf-8",
    )


@pytest.mark.parametrize("days", [None, 3, -1], ids=["permanent", "active", "expired"])
def test_trial_over_http(days, license_dirs, tmp_path, monkeypatch):
    runtime, bundle = license_dirs
    now = datetime(2026, 11, 21, tzinfo=timezone.utc)

    class FrozenClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)

    monkeypatch.setattr(license_guard, "datetime", FrozenClock)
    deadline = None if days is None else now + timedelta(days=days)
    if deadline:
        write_license(bundle if days > 0 else runtime, deadline.isoformat(), "同学内测版")
    engine = db.make_engine("sqlite:///:memory:")
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(db, "SessionLocal", sessionmaker(bind=engine, expire_on_commit=False))
    application = create_app(dist_dir=tmp_path / "no-frontend")
    assert any(m.cls is TrialGuardMiddleware for m in application.user_middleware) == (days is not None)

    try:
        with TestClient(application) as client:
            expired = days is not None and days < 0
            expected = {
                "active": not expired,
                "expired": expired,
                "expires_at": deadline.isoformat() if deadline else None,
                "days_left": max(0, days) if days is not None else None,
                "label": "同学内测版" if deadline else None,
            }
            status = client.get("/api/system/trial-status")
            assert status.status_code == 200
            assert status.json() == license_guard.check_trial_status() == expected
            assert client.get("/api/health").status_code == 200
            assert client.get("/api/system/llm-config").status_code == 200

            subject = client.post("/api/subjects", json={"name": "试用测试"})
            assert subject.status_code == (403 if expired else 200), subject.text
            subjects = client.get("/api/subjects")
            assert subjects.status_code == 200
            assert [row["name"] for row in subjects.json()] == ([] if expired else ["试用测试"])
            if days == 3:
                now = deadline
                assert client.get("/api/system/trial-status").json()["expired"] is True
                assert client.post("/api/subjects", json={"name": "到期后"}).status_code == 403
            if expired:
                rejection = {"detail": "内测试用期已到期，请联系作者更新授权"}
                assert subject.json() == rejection
                assert client.post("/api/ai/assistant/ask", json={}).json() == rejection
                assert client.get("/api/ai/assistant/hints").json() == rejection
                assert client.get("/api/subjects/example/assistant").json() == rejection
                assert client.get("/api/quizzes/example/attempts/example/answers").json() == rejection
                assert client.get("/api/words/plan").json() == rejection
                assert client.put("/api/system/llm-config", json={"base_url": "invalid"}).status_code == 422
    finally:
        engine.dispose()


def test_frozen_executable_license_takes_precedence(license_dirs, tmp_path, monkeypatch):
    runtime, bundle = license_dirs
    exe_dir = tmp_path / "release"
    exe_dir.mkdir()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "AI-learner.exe"))
    write_license(exe_dir, "2000-01-01T00:00:00Z")
    write_license(runtime, "2099-01-01T00:00:00+08:00")
    write_license(bundle, "2099-02-01T00:00:00")

    assert license_guard.check_trial_status()["expired"] is True
    (exe_dir / license_guard.LICENSE_FILENAME).write_text("{", encoding="utf-8")
    assert license_guard.check_trial_status()["expires_at"] == "2099-01-01T00:00:00+08:00"
    (runtime / license_guard.LICENSE_FILENAME).unlink()
    assert license_guard.check_trial_status()["expires_at"] == "2099-02-01T00:00:00+00:00"


@pytest.mark.parametrize("onefile", [False, True], ids=["onedir", "onefile"])
def test_build_cli_writes_trial_sidecar(tmp_path, monkeypatch, onefile):
    monkeypatch.setattr(build_desktop, "ROOT", tmp_path)
    commands = []

    def run(command, *, cwd):
        assert cwd == tmp_path
        commands.append(command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(build_desktop.subprocess, "run", run)
    flags = ["--onefile"] if onefile else []
    before = datetime.now(timezone.utc)
    assert build_desktop.main([*flags, "--trial-days", "7"]) == 0
    after = datetime.now(timezone.utc)
    release_dir = tmp_path / "dist" / ("trial-onefile/AI-learner" if onefile else "AI-learner")
    license_path = release_dir / "trial_license.json"
    data = json.loads(license_path.read_text(encoding="utf-8"))
    expiry = datetime.fromisoformat(data["expires_at"])
    assert before + timedelta(days=7) <= expiry <= after + timedelta(days=7)
    assert expiry.utcoffset() == timedelta(0)
    assert data["label"] == "同学内测版"
    if onefile:
        assert commands[0][commands[0].index("--distpath") + 1] == str(release_dir)

    assert build_desktop.main(flags) == 0
    standard_dir = tmp_path / "dist" if onefile else release_dir
    assert not (standard_dir / "trial_license.json").exists()
    assert license_path.exists() == onefile


def test_build_cli_validates_trial_days(tmp_path, monkeypatch):
    monkeypatch.setattr(build_desktop, "ROOT", tmp_path)
    with pytest.raises(SystemExit) as error:
        build_desktop.main(["--trial-days", "0"])
    assert error.value.code == 2
    assert build_desktop.main(["--trial-days", "7", "--dry-run"]) == 0
    assert not (tmp_path / "dist").exists()

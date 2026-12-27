from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from isscontrol import iss_update
from isscontrol.iss_update import (
    UpdateState,
    UpstreamCheckError,
    check_for_update,
    get_upstream_head,
    start_update,
)


def _make_installed(tmp_path: Path, commit: str | None) -> Path:
    env_root = tmp_path / "Python312"
    scripts = env_root / "Scripts"
    scripts.mkdir(parents=True)
    iss_path = scripts / "iss.exe"
    iss_path.touch()
    dist_info = env_root / "site-packages" / "isharescreen-0.1.0.dist-info"
    dist_info.mkdir(parents=True)
    if commit is not None:
        direct_url = {"vcs_info": {"commit_id": commit}}
        (dist_info / "direct_url.json").write_text(json.dumps(direct_url), encoding="utf-8")
    return iss_path


class _FakeCompletedProcess:
    def __init__(self, stdout: str = "", stderr: str = "", returncode: int = 0) -> None:
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


class TestGetUpstreamHead:
    def test_parses_sha_from_ls_remote_output(self, monkeypatch: pytest.MonkeyPatch) -> None:
        sha = "a" * 40
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *a, **k: _FakeCompletedProcess(stdout=f"{sha}\tHEAD\n"),
        )

        assert get_upstream_head() == sha

    def test_undecodable_output_is_an_error_not_a_crash(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """#41: Python 3.15 decodes as strict UTF-8 unless told otherwise."""
        real_run = subprocess.run
        code = r"import sys; sys.stdout.buffer.write(b'\x93\n')"
        monkeypatch.setattr(
            subprocess, "run", lambda args, **k: real_run([sys.executable, "-c", code], **k)
        )

        with pytest.raises(UpstreamCheckError, match="Unexpected output"):
            get_upstream_head()

    def test_git_not_found_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def _raise(*a, **k):
            raise FileNotFoundError

        monkeypatch.setattr(subprocess, "run", _raise)

        with pytest.raises(UpstreamCheckError):
            get_upstream_head()

    def test_nonzero_exit_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *a, **k: _FakeCompletedProcess(
                stderr="fatal: could not read", returncode=128
            ),
        )

        with pytest.raises(UpstreamCheckError):
            get_upstream_head()

    def test_timeout_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def _raise(*a, **k):
            raise subprocess.TimeoutExpired(cmd="git", timeout=10)

        monkeypatch.setattr(subprocess, "run", _raise)

        with pytest.raises(UpstreamCheckError):
            get_upstream_head()


class TestCheckForUpdate:
    def test_matching_commits_is_up_to_date(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sha = "b" * 40
        iss_path = _make_installed(tmp_path, commit=sha)
        monkeypatch.setattr(iss_update, "get_upstream_head", lambda *a, **k: sha)

        status = check_for_update(iss_path)

        assert status.state is UpdateState.UP_TO_DATE

    def test_differing_commits_is_update_available(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        iss_path = _make_installed(tmp_path, commit="c" * 40)
        monkeypatch.setattr(iss_update, "get_upstream_head", lambda *a, **k: "d" * 40)

        status = check_for_update(iss_path)

        assert status.state is UpdateState.UPDATE_AVAILABLE

    def test_no_local_commit_is_unversioned_without_checking_upstream(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        iss_path = _make_installed(tmp_path, commit=None)

        def _fail(*a, **k):
            raise AssertionError("should not query upstream when there's no local commit")

        monkeypatch.setattr(iss_update, "get_upstream_head", _fail)

        status = check_for_update(iss_path)

        assert status.state is UpdateState.UNVERSIONED


@pytest.mark.skipif(sys.platform != "win32", reason="Windows per-user layout")
class TestStartUpdate:
    @pytest.mark.parametrize(
        ("site_packages", "stays_per_user"),
        [("site-packages", True), ("Lib/site-packages", False)],
    )
    def test_updates_the_copy_that_was_found(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        site_packages: str,
        stays_per_user: bool,
    ) -> None:
        env_root = tmp_path / "Python315"
        (env_root / site_packages).mkdir(parents=True)
        (env_root / "Scripts").mkdir()
        (env_root / "python.exe").touch()
        commands = []

        class _FakeProcess:
            def __init__(self, exe: Path, args: list[str]) -> None:
                commands.append(args)

            def start(self) -> None:
                pass

        monkeypatch.setattr(iss_update, "ManagedProcess", _FakeProcess)

        start_update(env_root / "Scripts" / "iss.exe")

        assert ("--user" in commands[0]) is stays_per_user

"""Finding a launcher that still works, among those left by several Pythons."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from isscontrol import iss_locate
from isscontrol.iss_locate import IssNotFoundError, find_iss, launcher_interpreter

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows launcher format")


def make_launcher(path: Path, interpreter: str) -> Path:
    """A file with the layout of pip's launcher: stub, shebang, zip."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"MZ stub #! \r\n" + f"#!{interpreter}\r\n".encode() + b"PK\x03\x04zip")
    return path


@pytest.fixture
def appdata(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty APPDATA, with every other place find_iss() looks closed off."""
    monkeypatch.delenv(iss_locate.ENV_OVERRIDE, raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(iss_locate.sys, "exec_prefix", str(tmp_path / "nowhere"))
    monkeypatch.setattr(iss_locate.shutil, "which", lambda name: None)
    return tmp_path


def _install(appdata: Path, folder: str, interpreter: Path) -> Path:
    return make_launcher(appdata / "Python" / folder / "Scripts" / "iss.exe", str(interpreter))


class TestLauncherInterpreter:
    @pytest.mark.parametrize("quote", ["", '"'])
    def test_reads_the_path_pip_wrote(self, tmp_path: Path, quote: str) -> None:
        launcher = make_launcher(
            tmp_path / "iss.exe", rf"{quote}C:\Program Files\Python\python.exe{quote}"
        )

        assert launcher_interpreter(launcher) == Path(r"C:\Program Files\Python\python.exe")

    def test_is_none_for_a_file_pip_did_not_write(self, tmp_path: Path) -> None:
        other = tmp_path / "iss.exe"
        other.write_bytes(b"MZ something else")

        assert launcher_interpreter(other) is None

    def test_is_none_for_a_relative_interpreter(self, tmp_path: Path) -> None:
        assert launcher_interpreter(make_launcher(tmp_path / "iss.exe", "python.exe")) is None


class TestFindIss:
    def test_passes_over_a_launcher_whose_python_is_gone(self, appdata: Path) -> None:
        python = appdata / "python.exe"
        python.touch()
        _install(appdata, "Python315", appdata / "removed" / "python.exe")
        working = _install(appdata, "Python314", python)

        assert find_iss() == working

    def test_says_so_when_only_such_a_launcher_exists(self, appdata: Path) -> None:
        _install(appdata, "Python314", appdata / "removed" / "python.exe")

        with pytest.raises(IssNotFoundError, match="is gone"):
            find_iss()

    def test_newest_python_is_compared_as_a_number(self, appdata: Path) -> None:
        python = appdata / "python.exe"
        python.touch()
        _install(appdata, "Python39", python)
        newest = _install(appdata, "Python315", python)

        assert find_iss() == newest

    def test_accepts_a_launcher_it_cannot_read_an_interpreter_from(
        self, appdata: Path
    ) -> None:
        launcher = _install(appdata, "Python315", appdata / "unused")
        launcher.write_bytes(b"MZ some other kind of launcher")

        assert find_iss() == launcher

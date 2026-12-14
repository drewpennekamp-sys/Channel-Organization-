import subprocess
import sys

from rcdrift.cli import main, run_smoke


def test_smoke_in_process() -> None:
    lines: list[str] = []
    assert run_smoke(lines.append) == 0
    assert lines[-1] == "smoke: OK"
    assert not any("FAIL" in line for line in lines)


def test_version_command(capsys: object) -> None:
    assert main(["version"]) == 0


def test_module_entry_point_runs() -> None:
    r = subprocess.run([sys.executable, "-m", "rcdrift", "smoke"],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "smoke: OK" in r.stdout

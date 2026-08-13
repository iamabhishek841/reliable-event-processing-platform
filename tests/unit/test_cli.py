import json
from pathlib import Path

from typer.testing import CliRunner

from rep.cli.main import app

runner = CliRunner()


def test_health_reports_pending_queue_count(tmp_path: Path, monkeypatch: object) -> None:
    # Typer's runner invokes the command in-process, so the environment selects isolated state.
    import os

    os.environ["REP_DATA_DIR"] = str(tmp_path)
    try:
        result = runner.invoke(app, ["health"])
    finally:
        os.environ.pop("REP_DATA_DIR", None)

    assert result.exit_code == 0
    assert json.loads(result.stdout) == {
        "dead_letters": 0,
        "failures": 0,
        "pending": 0,
        "status": "ok",
    }


def test_failures_json_is_machine_readable(tmp_path: Path) -> None:
    import os

    os.environ["REP_DATA_DIR"] = str(tmp_path)
    try:
        result = runner.invoke(app, ["failures", "--json"])
    finally:
        os.environ.pop("REP_DATA_DIR", None)

    assert result.exit_code == 0
    assert json.loads(result.stdout) == []

"""`concierge ingest` end to end. These tests are sync: the command calls asyncio.run(), which
cannot run inside a running event loop."""

from typer.testing import CliRunner

from concierge.cli import app


def test_cli_end_to_end(clean_db, sql, source, tmp_path):
    runner = CliRunner()
    args = ["ingest", "--data-dir", str(source), "--rejected-dir", str(tmp_path / "rej")]
    result = runner.invoke(app, [*args, "--max-reject-rate", "0.5"])
    assert result.exit_code == 0, result.output
    assert "== seattle 2026-09-20" in result.output
    assert sql("SELECT count(*) FROM listings") == [(2,)]

    too_strict = runner.invoke(app, [*args, "--max-reject-rate", "0.01"])
    assert too_strict.exit_code == 1
    assert "Ingest failed" in too_strict.output


def test_cli_input_errors(clean_db, source):
    runner = CliRunner()
    assert runner.invoke(app, ["ingest", "--city", "atlantis"]).exit_code == 2
    bad_date = runner.invoke(app, ["ingest", "--data-dir", str(source), "--snapshot", "tomorrow"])
    assert bad_date.exit_code == 2
    assert "2026-09-20" in bad_date.output

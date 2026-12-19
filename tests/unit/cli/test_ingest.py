"""`concierge ingest` before any database work (the database tests are in integration/)."""

import pytest

from concierge import cli


def test_ingest_without_postgres_settings_exits_2_and_names_variables_only(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["concierge", "ingest"])

    with pytest.raises(SystemExit) as exit_info:
        cli.run()

    assert exit_info.value.code == 2
    err = capsys.readouterr().err
    assert "POSTGRES_USER" in err
    assert "POSTGRES_PASSWORD" in err
    assert "Traceback" not in err

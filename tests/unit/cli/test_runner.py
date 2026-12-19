"""run_with_database: the database is open exactly around the use case, also when it fails."""

import pytest

from concierge.cli import runner


class FakeDatabase:
    """Records enter and exit instead of opening Postgres."""

    events: list[str] = []

    async def __aenter__(self):
        self.events.append("open")
        return self

    async def __aexit__(self, *exc_info):
        self.events.append("close")


@pytest.fixture
def events(monkeypatch) -> list[str]:
    monkeypatch.setattr(FakeDatabase, "events", [])
    monkeypatch.setattr(runner, "Database", FakeDatabase)
    return FakeDatabase.events


def test_the_use_case_runs_inside_an_open_database_and_its_result_is_returned(events):
    async def use_case(a, *, b):
        events.append("use case")
        return a + b

    assert runner.run_with_database(use_case, 1, b=2) == 3
    assert events == ["open", "use case", "close"]


def test_the_database_is_closed_when_the_use_case_fails(events):
    async def failing():
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        runner.run_with_database(failing)
    assert events == ["open", "close"]

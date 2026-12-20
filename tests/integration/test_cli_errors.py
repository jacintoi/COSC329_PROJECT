"""CLI validation, demo output, and live-check skips."""

from study_planner.cli import main
from study_planner.paths import FIXTURES


def test_demo_command_prints_the_offline_table(capsys):
    code = main(["demo"])
    output = capsys.readouterr().out
    assert code == 0
    assert "Offline demo" in output
    assert "1. Struggling student, near exam" in output


def test_plan_without_fixture_or_apply_is_rejected(capsys):
    code = main(["plan", "--exam-name", "Networks midterm", "--exam-start", "2026-12-01T21:00:00-07:00"])
    assert code == 2
    assert "calendar-fixture" in capsys.readouterr().out


def test_apply_rejects_a_fixture_and_missing_calendar(capsys, monkeypatch):
    monkeypatch.delenv("GOOGLE_CALENDAR_ID", raising=False)
    code = main(
        [
            "plan",
            "--apply",
            "--calendar-fixture",
            str(FIXTURES / "open_day.json"),
            "--exam-name",
            "Networks midterm",
            "--exam-start",
            "2026-12-01T21:00:00-07:00",
            "--concept",
            "Search|hard|low",
            "--concept",
            "Bayes nets|hard|low",
            "--concept",
            "Elimination|hard|low",
            "--stress",
            "low",
        ]
    )
    assert code == 2
    assert "Remove --calendar-fixture" in capsys.readouterr().out

    code = main(
        [
            "plan",
            "--apply",
            "--yes",
            "--exam-name",
            "Networks midterm",
            "--exam-start",
            "2026-12-01T21:00:00-07:00",
            "--concept",
            "Search|hard|low",
            "--concept",
            "Bayes nets|hard|low",
            "--concept",
            "Elimination|hard|low",
            "--stress",
            "low",
        ]
    )
    assert code == 2
    assert "GOOGLE_CALENDAR_ID" in capsys.readouterr().out


def test_invalid_concept_and_missing_fixture_file(capsys):
    code = main(
        [
            "plan",
            "--calendar-fixture",
            str(FIXTURES / "open_day.json"),
            "--exam-name",
            "Networks midterm",
            "--exam-start",
            "2026-12-01T21:00:00-07:00",
            "--concept",
            "Search|hard",
            "--concept",
            "Bayes nets|hard|low",
            "--concept",
            "Elimination|hard|low",
            "--stress",
            "low",
            "--now",
            "2026-12-01T09:00:00-07:00",
        ]
    )
    assert code == 2
    code = main(
        [
            "plan",
            "--calendar-fixture",
            "fixtures/does-not-exist.json",
            "--exam-name",
            "Networks midterm",
            "--exam-start",
            "2026-12-01T21:00:00-07:00",
            "--concept",
            "Search|hard|low",
            "--concept",
            "Bayes nets|hard|low",
            "--concept",
            "Elimination|hard|low",
            "--stress",
            "low",
        ]
    )
    assert code == 2
    assert "was not found" in capsys.readouterr().out


def test_live_check_skips_when_credentials_are_absent(capsys):
    code = main(["live-check"])
    output = capsys.readouterr().out
    assert code == 0
    assert "skipped" in output
    assert "token" in output.lower()

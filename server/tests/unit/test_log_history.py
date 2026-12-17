from unittest.mock import Mock

from app.services import logging_config as logs


def test_tail_window_parses_only_returned_rows_and_preserves_rotation(tmp_path, monkeypatch):
    path = tmp_path / "ferelix.log"
    monkeypatch.setattr(logs, "get_log_path", lambda: path)
    parse = Mock(wraps=logs._schema_for_line)
    monkeypatch.setattr(logs, "_schema_for_line", parse)
    path.with_suffix(".log.1").write_text("first\nsecond\nthird\n")
    path.write_text("dernière\n")
    result = logs.read_logs(2)
    assert [(row.number, row.text) for row in result.lines] == [(3, "third"), (4, "dernière")]
    assert result.truncated and parse.call_count == 2
    with path.open("a") as stream:
        stream.write("new\n")
    assert [row.text for row in logs.tail_logs(result.next_offset).lines] == ["new"]


def test_history_filters_before_limiting(tmp_path, monkeypatch):
    path = tmp_path / "ferelix.log"
    monkeypatch.setattr(logs, "get_log_path", lambda: path)
    path.write_text(
        "".join(
            f"2026-01-01T01:02:03+0000 - server - worker - {level} - event\n"
            for level in ("ERROR", "INFO", "ERROR", "INFO", "INFO")
        )
    )
    result = logs.read_logs(1, levels={"ERROR"})
    assert result.truncated and [line.number for line in result.lines] == [3]
    assert len(logs.read_logs(None).lines) == 5

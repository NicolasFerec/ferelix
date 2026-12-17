from app.services import log_window as logs


def test_history_and_live_search_across_rotation(tmp_path, monkeypatch):
    path = tmp_path / "ferelix.log"
    monkeypatch.setattr(logs, "get_log_path", lambda: path)
    monkeypatch.setattr(logs, "BLOCK", 7)
    prefix = "2026-01-01T01:02:03+0000 - web - worker - INFO - "
    path.write_text("".join(prefix + s + "\n" for s in ["début", "un", "deux", "trois", "fin"]))
    args = {"limit": 2, "levels": {"INFO"}, "channels": {"web"}, "search": "worker INFO"}
    page = logs.read_window(logs.LogWindowQuery(**args))
    assert page.more and [row.number for row in page.lines] == [4, 5]
    path.rename(tmp_path / "ferelix.log.1")
    path.write_text(prefix + "six\n" + prefix + "sept\n" + prefix + "huit\n")
    older = logs.read_window(logs.LogWindowQuery(cursor=page.lines[0].before, **args))
    assert [row.message for row in older.lines] == ["un", "deux"]
    new = logs.read_window(logs.LogWindowQuery(cursor=page.end, forward=True, **args))
    assert [row.number for row in new.lines] == [6, 7] and new.more
    last = logs.read_window(logs.LogWindowQuery(cursor=new.end, forward=True, **args))
    assert [row.message for row in last.lines] == ["huit"] and not last.more
    result = logs.read_window(logs.LogWindowQuery(search="DÉBUT web", limit=1))
    assert [row.number for row in result.lines] == [1] and not result.more
    (tmp_path / "ferelix.log.1").unlink()
    assert logs.read_window(logs.LogWindowQuery(cursor=page.end)).expired


def test_filtered_poll_does_not_rescan_skipped_lines(tmp_path, monkeypatch):
    path = tmp_path / "ferelix.log"
    monkeypatch.setattr(logs, "get_log_path", lambda: path)
    path.write_bytes(b"one\r\n\ntwo\n")
    first = logs.read_window(logs.LogWindowQuery(search="missing"))
    assert not first.lines and first.end
    with path.open("a") as stream:
        stream.write("ignored\n")
    second = logs.read_window(logs.LogWindowQuery(search="missing", cursor=first.end, forward=True))
    assert not second.lines and second.end != first.end
    with path.open("a") as stream:
        stream.write("missing\n")
    third = logs.read_window(logs.LogWindowQuery(search="missing", cursor=second.end, forward=True))
    assert [line.number for line in third.lines] == [5]

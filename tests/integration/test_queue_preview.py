import pytest
from fastapi.testclient import TestClient

from app import state
from app.bazarr.schemas import MovieDetail, SubtitleCue, SubtitleCueTime, SubtitleInfo
from app.config import settings
from app.db import database, repository
from app.engine.selector import SourceCandidate
from app.main import app

from tests.integration.conftest import log_in


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = str(tmp_path / "test.db")
    seed_conn = database.connect(db_path)
    database.apply_migrations(seed_conn)
    repository.upsert_item_seen(
        seed_conn, item_type="movie", bazarr_id=1, series_id=None,
        title="Fastball", series_title=None, season_episode=None,
        target_language="it",
    )
    seed_conn.close()

    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "bazarr_base_url", "http://bazarr.test:6767")
    monkeypatch.setattr(settings, "bazarr_api_key", "testkey")
    with TestClient(app) as c:
        log_in(c)
        yield c


def _t(sec: int) -> SubtitleCueTime:
    return SubtitleCueTime(
        hours=0, minutes=0, seconds=sec, total_seconds=sec, microseconds=0,
    )


def _mark_done(item_id: int) -> None:
    with state.db_lock:
        repository.update_item_status(
            state.get_conn(), item_id, "done", source_language="en", mark_completed=True,
        )


def _stub_bazarr(monkeypatch) -> None:
    from app.engine import preview as preview_module

    async def fake_build_source_map(client_, item_type, bazarr_id):
        return {"en": SourceCandidate(path="/x.en.srt", hi=False)}

    async def fake_get_movie_detail(radarr_id):
        return MovieDetail(
            monitored=True, path="/m.mkv", radarrId=1, title="Fastball",
            subtitles=[
                SubtitleInfo(name="English", code2="en", code3="eng", path="/x.en.srt"),
                SubtitleInfo(name="Italian", code2="it", code3="ita", path="/x.it.srt"),
            ],
        )

    async def fake_get_subtitle_contents(path):
        if path.endswith(".en.srt"):
            return [SubtitleCue(index=1, content="Hello.", start=_t(1), end=_t(2))]
        return [
            SubtitleCue(
                index=1,
                content="Subtitlarr used AI to translate this from English into Italian.",
                start=_t(0), end=_t(1),
            ),
            SubtitleCue(index=2, content="Ciao.", start=_t(1), end=_t(2)),
        ]

    monkeypatch.setattr(preview_module.selector, "build_source_map", fake_build_source_map)
    monkeypatch.setattr(state.get_client(), "get_movie_detail", fake_get_movie_detail)
    monkeypatch.setattr(state.get_client(), "get_subtitle_contents", fake_get_subtitle_contents)


def test_preview_done_item_aligns_cues_and_drops_disclaimer(client, monkeypatch):
    item = client.get("/api/queue").json()["data"][0]
    _mark_done(item["id"])
    _stub_bazarr(monkeypatch)

    resp = client.get(f"/api/queue/{item['id']}/preview")
    assert resp.status_code == 200
    body = resp.json()
    assert body["source_lang"] == "en"
    assert body["target_lang"] == "it"
    assert body["source"] == [{"start_ms": 1000, "end_ms": 2000, "text": "Hello."}]
    assert body["translated"] == [{"start_ms": 1000, "end_ms": 2000, "text": "Ciao."}]
    assert client.get(f"/api/queue/{item['id']}").json()["status"] == "done"


def test_preview_rejects_pending_without_changing_status(client, monkeypatch):
    item = client.get("/api/queue").json()["data"][0]
    assert item["status"] == "pending"
    _stub_bazarr(monkeypatch)

    resp = client.get(f"/api/queue/{item['id']}/preview")
    assert resp.status_code == 422
    assert "done" in resp.json()["detail"]
    assert client.get(f"/api/queue/{item['id']}").json()["status"] == "pending"


def test_preview_unknown_item_is_404(client):
    resp = client.get("/api/queue/99999/preview")
    assert resp.status_code == 404

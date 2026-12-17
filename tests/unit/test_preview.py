from datetime import timedelta

import pytest
import srt

from app.engine.preview import PreviewError, cues_for_preview, load_preview


def _sub(index, text, start, end):
    return srt.Subtitle(
        index=index,
        start=timedelta(seconds=start),
        end=timedelta(seconds=end),
        content=text,
    )


def test_cues_for_preview_drops_disclaimer_and_uses_ms():
    cues = cues_for_preview([
        _sub(1, "Subtitlarr used AI to translate this from English into Italian.", 0, 1),
        _sub(2, "Ciao.", 1, 2),
    ])
    assert cues == [{"start_ms": 1000, "end_ms": 2000, "text": "Ciao."}]


@pytest.mark.asyncio
async def test_load_preview_rejects_non_done():
    item = {"id": 1, "status": "pending"}
    with pytest.raises(PreviewError, match="only available for done"):
        await load_preview(None, None, item)

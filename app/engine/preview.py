"""Read-only source-vs-translated cue lists for a done Queue item.

Does not change item status. Source and translated files are fetched live
from Bazarr — same files Language Check / a normal run would see.
"""
from __future__ import annotations

import sqlite3

import httpx

from app import state
from app.bazarr.client import BazarrClient, BazarrError
from app.db import repository
from app.engine import selector
from app.subtitles import srt_io


class PreviewError(Exception):
    """Expected preview failure (wrong status, missing file)."""


def cues_for_preview(subs) -> list[dict]:
    """Timestamps as integer ms for exact pairing; drop the AI disclaimer."""
    out = []
    for sub in subs:
        if "subtitlarr" in sub.content.lower():
            continue
        out.append({
            "start_ms": int(sub.start.total_seconds() * 1000),
            "end_ms": int(sub.end.total_seconds() * 1000),
            "text": sub.content,
        })
    return out


async def load_preview(conn: sqlite3.Connection, client: BazarrClient, item) -> dict:
    if item["status"] != "done":
        raise PreviewError("Preview is only available for done items.")

    with state.db_lock:
        source_priority = repository.get_config(conn, "source_lang_priority", default=[])

    try:
        source_map = await selector.build_source_map(client, item["item_type"], item["bazarr_id"])
    except (httpx.HTTPError, BazarrError) as exc:
        raise PreviewError(f"Could not read source from Bazarr: {exc}") from exc

    recorded = item["source_language"]
    if recorded and recorded in source_map and recorded != item["target_language"]:
        source_lang = recorded
    else:
        source_lang = selector.pick_source_language(
            source_map, item["target_language"], source_priority
        )
    if source_lang is None:
        raise PreviewError("No usable source subtitle found on Bazarr.")

    try:
        source_cues = await client.get_subtitle_contents(source_map[source_lang].path)
    except (httpx.HTTPError, BazarrError) as exc:
        raise PreviewError(f"Could not read source subtitle: {exc}") from exc
    if not source_cues:
        raise PreviewError("Source subtitle has no cues.")

    try:
        if item["item_type"] == "episode":
            detail = await client.get_episode_detail(item["bazarr_id"])
        else:
            detail = await client.get_movie_detail(item["bazarr_id"])
    except (httpx.HTTPError, BazarrError) as exc:
        raise PreviewError(f"Could not read translated subtitle from Bazarr: {exc}") from exc

    match = None
    if detail is not None:
        match = next(
            (
                s for s in detail.subtitles
                if s.code2 == item["target_language"] and s.path and not s.forced
            ),
            None,
        )
    if match is None:
        raise PreviewError("No translated subtitle found on Bazarr for this item.")

    try:
        translated_cues = await client.get_subtitle_contents(match.path)
    except (httpx.HTTPError, BazarrError) as exc:
        raise PreviewError(f"Could not read translated subtitle: {exc}") from exc
    if not translated_cues:
        raise PreviewError("Translated subtitle has no cues.")

    return {
        "item_id": item["id"],
        "title": item["series_title"] or item["title"],
        "source_lang": source_lang,
        "target_lang": item["target_language"],
        "source": cues_for_preview(srt_io.cues_from_bazarr(source_cues)),
        "translated": cues_for_preview(srt_io.cues_from_bazarr(translated_cues)),
    }

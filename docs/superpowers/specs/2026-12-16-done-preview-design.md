# Done-item translation preview

## Intent

From Queue → **Done**, open a side-by-side view of the source SRT and the uploaded translation so a person can spot bad cues by eye (untranslated lines, calques, empty/misaligned text). Look only — no edit, no re-upload from this view.

## Goals

- A **Preview** action on `done` rows only (not Pending upload, Failed, or others).
- Overlay wider than the existing error modal; two columns (source | translated), cue-aligned, scrollable.
- Reuse Compare’s word-level highlight so differing wording is visible without a new library.
- Read live from Bazarr. Nothing new stored.

## Non-goals

- Preview on Pending upload or History.
- Approving/blocking uploads, editing cues, or starting a re-run from the overlay.
- A second LLM “quality” score (Language Check stays the automatic check).
- Persisting either SRT in the DB.

## Anti-goal

Pairing by SRT index. The AI disclaimer is prepended and `srt.compose` renumbers, so index 1 on the translated file is usually not the first dialogue line. Pair by **start/end timestamps**. Drop the disclaimer cue (content contains “subtitlarr”) from the translated side before pairing.

## Approaches

| | What | Why not / why |
|---|---|---|
| A (picked) | Modal on the Done row | Stays in the list; same pattern as the error modal. |
| B | Dedicated `/queue/{id}/preview` page | Better for huge files, more navigation and surface area. |
| C | Reuse Compare engines | That page compares two engines, not a real `done` item. |

## How it works

1. Queue shows **Preview** next to **re-run** when `item.status === 'done'`.
2. `GET /api/queue/{id}/preview` (same login/MCP auth as the rest of Queue):
   - 404 if missing; 422 if not `done`.
   - Source: same resolution as a normal run (`resolve_and_gate` + Bazarr contents).
   - Translated: target-language track on Bazarr (same lookup as Language Check for `done`).
   - Response: `{ source_lang, target_lang, source: [{start, end, text}], translated: [{start, end, text}] }` after stripping the disclaimer.
   - If Bazarr has no source or no target file: 422 with a short reason; the overlay shows that, it does not change item status.
3. Overlay: title + `EN → ES`, table `#` / source / translated. Rows matched by timing; leftover cues still listed. Word-diff when texts differ (copy the small `wordDiff` from `compare.js`, do not extract a shared module unless it stays a few lines).
4. One integration test: `done` item, mocked Bazarr, aligned cues; plus 422 when status is not `done`.

## Left to the builder

Exact overlay CSS (must be wider than the error modal). Whether to show timestamps as a hint on the row. Extract vs copy `wordDiff`.

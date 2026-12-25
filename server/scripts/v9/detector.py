"""V9 reference for offline regression tests only."""

import asyncio
from contextlib import suppress

from app.models import MediaFile
from app.models.segments import Analysis
from scripts.v9 import audio

from . import season

audio_unavailable = False


async def intro(row: Analysis, file: MediaFile, refs: list[Analysis], sources: dict[int, MediaFile], device=None):
    limit = min(1200, (file.duration or 0) / 2)
    chapter = await audio.chapter(file.file_path, limit)
    if chapter:
        row.segments = [chapter.model_dump()]
        if audio_unavailable or not any(not ref.segments for ref in refs):
            return
    if audio_unavailable:
        raise RuntimeError("Chromaprint unavailable")
    samples = await reference_audio(refs, sources)
    if chapter:
        if len(samples) >= 2:
            with suppress(OSError, RuntimeError, TimeoutError, ValueError):
                row.fingerprint = await chapter_audio(file, row.segments[0])
                await revisit(row, refs, sources, samples, device)
        return
    first_pass = audio.initial_window(file.duration or 0)
    raw = await audio.fingerprint(file.file_path, first_pass)
    found = await asyncio.to_thread(audio.match_intro, raw, list(samples.values()))
    if not found and len(samples) >= 2:
        # Check short titles before decoding the full twenty-minute audio window.
        with suppress(RuntimeError, TimeoutError, OSError):
            await season.short_intro([row, *refs], sources | {row.file_id: file}, device)
        if row.segments:
            row.fingerprint = raw
            return
    # Wait until consensus is possible before spending time on late intros.
    if len(samples) >= 2 and limit > first_pass and (not found or found.end_ms >= (first_pass - 4) * 1000):
        for ref in refs[:2]:
            source = sources.get(ref.file_id)
            if (
                source
                and not ref.segments
                and ref.fingerprint
                and len(ref.fingerprint) * audio.STEP / 4 <= audio.initial_window(source.duration or 0)
                and (source.duration or 0) / 2 > audio.initial_window(source.duration or 0)
            ):
                source_raw = await audio.fingerprint(source.file_path, min(1200, (source.duration or 0) / 2))
                ref.fingerprint = source_raw
                samples[ref.episode] = source_raw
        raw = await audio.fingerprint(file.file_path, limit)
        found = await asyncio.to_thread(audio.match_intro, raw, list(samples.values()))
    row.fingerprint = raw
    tails: list[tuple[Analysis, season.Clip]] = []
    if found:
        row.segments = await season.refine(found, file.file_path, device, row, tails)
    await revisit(row, refs, sources, samples, device, tails)


async def reference_audio(refs: list[Analysis], sources: dict[int, MediaFile]) -> dict[int, bytes]:
    # Keep explicit chapters authoritative. Only fingerprint a chaptered
    # episode when an unresolved neighbour needs it to reach consensus.
    samples = {ref.episode: ref.fingerprint for ref in refs if ref.fingerprint}
    if len({r.episode for r in refs}) >= 2:
        for ref in refs:
            if len(samples) >= 2:
                break
            if ref.segments and not ref.fingerprint and ref.episode not in samples:
                with suppress(OSError, RuntimeError, TimeoutError, ValueError):
                    raw = await chapter_audio(sources[ref.file_id], ref.segments[0])
                    samples[ref.episode] = raw
                    ref.fingerprint = raw
    return samples


async def chapter_audio(file: MediaFile, segment: dict) -> bytes:
    # Preserve the surrounding audio for chapter boundaries that are
    # imprecise. Only relative offsets matter for a reference.
    start = max(0, segment["start_ms"] / 1000 - 15)
    return await audio.fingerprint(file.file_path, segment["end_ms"] / 1000 + 15 - start, start=start)


async def revisit(
    row: Analysis,
    refs: list[Analysis],
    sources: dict[int, MediaFile],
    samples: dict[int, bytes],
    device,
    tails: list[tuple[Analysis, season.Clip]] | None = None,
):
    if tails is None:
        tails = []
    raw = row.fingerprint
    if not raw:
        return
    resolved = [ref for ref in refs if ref.segments]
    for ref in refs:
        if ref.segments or not ref.fingerprint:
            continue
        others = {k: v for k, v in samples.items() if k != ref.episode}
        others[row.episode] = raw
        hit = await asyncio.to_thread(audio.match_intro, ref.fingerprint, list(others.values()))
        if hit:
            ref.segments = await season.refine(hit, sources[ref.file_id].file_path, device, ref, tails)
    await season.confirm_tails(tails, resolved, sources, device)


async def fallback(row, file, refs, sources, device, tail):
    if row.season and row.episode and not row.segments and tail:
        with suppress(RuntimeError, TimeoutError, ValueError, OSError):
            await season.ending(row, file, refs, sources, device, tail)

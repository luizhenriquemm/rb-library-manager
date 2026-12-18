import random
import wave
from pathlib import Path

import pytest

from rb_library_manager.core import fingerprint as fp
from rb_library_manager.modules.duplicates.logic import AudioSettings, Criterion, search

from .test_duplicates import library_of, track

RATE = 11025


def noise(seconds: float, seed: int) -> bytes:
    generator = random.Random(seed)
    return bytes(generator.getrandbits(8) for _ in range(int(seconds * RATE) * 2))


def write_wav(path: Path, frames: bytes) -> Path:
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(RATE)
        audio.writeframes(frames)
    return path


def test_compare_finds_the_offset():
    generator = random.Random(1)
    a = [generator.getrandbits(32) for _ in range(600)]
    b = [generator.getrandbits(32) for _ in range(50)] + a[100:400]
    match = fp.compare(a, b)
    # Compared where both overlap: the 300 shared items and the 50 unrelated before them
    assert round(match.overlap_s) == round(350 * fp.ITEM_SECONDS)
    assert 300 / 350 < match.similarity < 1
    unrelated = [generator.getrandbits(32) for _ in range(600)]
    assert fp.compare(a, unrelated) is None or fp.compare(a, unrelated).similarity < 0.6


def test_matching_pairs_only_pairs_similar_fingerprints():
    generator = random.Random(2)
    a = [generator.getrandbits(32) for _ in range(800)]
    noisy = [v ^ (1 << generator.randrange(32)) if generator.random() < 0.3 else v for v in a]
    other = [generator.getrandbits(32) for _ in range(800)]
    pairs = fp.matching_pairs({"a": a, "noisy": noisy, "other": other})
    assert [(x, y) for x, y, _ in pairs] == [("a", "noisy")]
    assert pairs[0][2].similarity > 0.95


def test_cache_skips_files_already_read(tmp_path, monkeypatch):
    calls = []

    def fake(fpcalc, path):
        calls.append(path)
        return [1, 2, 3]

    monkeypatch.setattr(fp, "fingerprint_file", fake)
    song = tmp_path / "song.wav"
    song.write_bytes(b"audio")
    cache = fp.FingerprintCache(tmp_path / "cache.sqlite")
    assert fp.fingerprints({"s": song}, Path("fpcalc"), cache) == {"s": [1, 2, 3]}
    assert fp.fingerprints({"s": song}, Path("fpcalc"), cache) == {"s": [1, 2, 3]}
    assert len(calls) == 1
    song.write_bytes(b"changed audio")  # a changed file is read again
    fp.fingerprints({"s": song}, Path("fpcalc"), cache)
    assert len(calls) == 2
    cache.close()


@pytest.mark.skipif(fp.find_fpcalc() is None, reason="fpcalc not installed")
def test_same_audio_and_other_versions_with_fpcalc(tmp_path):
    body = noise(40, seed=1)
    original = write_wav(tmp_path / "original.wav", body)
    copy = write_wav(tmp_path / "renamed copy.wav", body)
    extended = write_wav(tmp_path / "extended.wav", body + noise(30, seed=2))
    different = write_wav(tmp_path / "different.wav", noise(40, seed=3))
    library = library_of(
        [
            track("o", "Original", "A", 40, original),
            track("c", "Something else", "B", 40, copy),
            track("e", "Original (Extended)", "A", 70, extended),
            track("d", "Different", "A", 40, different),
        ]
    )
    settings = AudioSettings(fp.find_fpcalc(), tmp_path / "cache.sqlite")

    result = search(library, None, {Criterion.SAME_AUDIO}, False, audio=settings)
    assert [sorted(t.id for t in g.tracks) for g in result.groups] == [["c", "o"]]
    assert result.groups[0].reasons == {Criterion.SAME_AUDIO}

    with_versions = AudioSettings(settings.fpcalc, settings.cache, versions=True)
    result = search(library, None, {Criterion.SAME_AUDIO}, False, audio=with_versions)
    assert [sorted(t.id for t in g.tracks) for g in result.groups] == [["c", "e", "o"]]
    assert result.groups[0].reasons == {Criterion.SAME_AUDIO, Criterion.SIMILAR_AUDIO}

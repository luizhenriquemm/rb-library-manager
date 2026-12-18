import math
import struct
import wave
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from rb_library_manager.core.domain import Track
from rb_library_manager.core.player import Player
from rb_library_manager.ui.player_bar import PlayerBar, format_time
from rb_library_manager.ui.track_table import COLUMN_BPM, TrackTable


def make_wav(path: Path, seconds: float = 2.0, rate: int = 44100) -> Path:
    frames = b"".join(
        struct.pack("<h", int(3000 * math.sin(2 * math.pi * 440 * i / rate)))
        for i in range(int(seconds * rate))
    )
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(frames)
    return path


def track(track_id: str, path: Path, title: str, bpm: float | None = None) -> Track:
    return Track(
        id=track_id, title=title, artist="Someone", album="", genre="", key="",
        bpm=bpm, length_s=2, rating=0, path=str(path), file_size=0, file_type="WAV",
        bitrate=0, sample_rate=44100, date_added=None, analysed=True,
    )  # fmt: skip


@pytest.fixture
def player(settings):
    settings.volume = 0.0  # tests stay silent
    p = Player(settings)
    yield p
    p.clear()


@pytest.fixture
def audio(tmp_path):
    return make_wav(tmp_path / "tone.wav")


def test_plays_pauses_and_seeks(qtbot, player, audio):
    player.play_file(audio)
    qtbot.waitUntil(lambda: player.is_playing and player.duration > 0, timeout=5000)
    assert abs(player.duration - 2000) < 100
    assert player.current.title == "tone"

    player.toggle()
    qtbot.waitUntil(lambda: not player.is_playing, timeout=2000)
    player.seek(1500)
    qtbot.waitUntil(lambda: abs(player.position - 1500) < 100, timeout=2000)


def test_missing_file_reports_error(qtbot, player, tmp_path):
    with qtbot.waitSignal(player.error) as signal:
        player.play_file(tmp_path / "gone.mp3")
    assert "File not found" in signal.args[0]
    assert player.current is None


def test_volume_is_saved(player, settings):
    player.set_volume(0.35)
    assert settings.volume == pytest.approx(0.35)


def test_bar_appears_when_something_plays(qtbot, player, audio):
    bar = PlayerBar(player)
    qtbot.addWidget(bar)
    assert bar.isHidden()
    player.play_file(audio)
    assert not bar.isHidden()
    assert bar.title.full_text() == "tone"
    player.clear()
    assert bar.isHidden()


def test_track_table_space_toggles_the_row(qtbot, player, audio):
    table = TrackTable(player)
    qtbot.addWidget(table)
    table.set_tracks([track("t1", audio, "B side"), track("t2", audio, "A side")])
    table.setCurrentIndex(table.proxy.index(0, 1))  # sorted by title: "A side"
    qtbot.keyClick(table, Qt.Key.Key_Space)
    qtbot.waitUntil(lambda: player.is_playing, timeout=5000)
    assert player.current.track_id == "t2"
    qtbot.keyClick(table, Qt.Key.Key_Space)
    qtbot.waitUntil(lambda: not player.is_playing, timeout=2000)


def test_track_table_sorts_numbers_and_filters(qtbot, player, audio):
    table = TrackTable(player)
    qtbot.addWidget(table)
    table.set_tracks(
        [track("a", audio, "Slow", 90.0), track("b", audio, "Fast", 128.0),
         track("c", audio, "Mid", 100.5)]
    )  # fmt: skip
    table.sortByColumn(COLUMN_BPM, Qt.SortOrder.AscendingOrder)
    order = [table.track_at(table.proxy.index(r, 0)).id for r in range(3)]
    assert order == ["a", "c", "b"]
    table.set_filter("fa")
    assert table.proxy.rowCount() == 1


def test_format_time():
    assert format_time(0) == "0:00"
    assert format_time(65_400) == "1:05"

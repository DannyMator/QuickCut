"""Audio tracks and the sound of videos: model, export, preview and editing."""
import math
import os
import subprocess
import time
from array import array

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from conftest import frame_count, run_ffmpeg
from quickcut import audio
from quickcut.export import RATE, SPF, audio_graph, build_command, build_mix_command
from quickcut.media import probe_audio
from quickcut.model import MIN_DB, AudioClip, Clip, Project
from test_gui import qapp, window  # noqa: F401  (fixtures)
from test_images import drop, settle, still, warnings  # noqa: F401
from test_timeline import check, drag, mouse, row_y

ffmpeg = pytest.mark.ffmpeg
gui = [pytest.mark.gui, pytest.mark.ffmpeg]


def track(path="C:/a.mp3", frames=60, **kw):
    return AudioClip(**{**dict(path=path, src_frames=frames, trim_out=frames), **kw})


@pytest.fixture(scope="session")
def sounds(media):
    """tone: 2 s, 44.1 kHz mono, constant level (peak about -6 dB).
    steps: 3 s, silent except for the middle second. talkie: a video with a 3 s tone."""
    d = media["dir"]
    tone, steps, talkie = d / "tóne [1].wav", d / "steps.flac", d / "talkie.mp4"
    sine = "aevalsrc='0.5*sin(2*PI*200*t)':s=44100:d={}"
    run_ffmpeg("-f", "lavfi", "-i", sine.format(2), str(tone))
    run_ffmpeg("-f", "lavfi", "-i", "aevalsrc='0.25*between(t,1,1.99999)':s=48000:d=3", str(steps))
    run_ffmpeg("-i", media["mp4"], "-f", "lavfi", "-i", sine.format(3), "-c:v", "copy",
               "-c:a", "aac", str(talkie))
    return {"tone": str(tone), "steps": str(steps), "talkie": str(talkie)}


def levels(p, tmp_path):
    """Peak (0..1) of the left channel in every frame of the project's sound."""
    out = str(tmp_path / "mix.pcm")
    r = subprocess.run(build_mix_command(p, out), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    with open(out, "rb") as f:
        s = array("h", f.read())[::2]
    assert len(s) == (p.comp_out - p.comp_in) * SPF
    return [max(map(abs, s[i:i + SPF])) / 32768 for i in range(0, len(s), SPF)]


def comp(frames=90, **kw):
    return Project(comp_auto=False, comp_out=frames, **kw)


# ---- model --------------------------------------------------------------------
class TestModel:
    def test_round_trip_and_relative_paths(self, tmp_path):
        (tmp_path / "a.mp3").write_bytes(b"x")
        p = Project(audio=[track(str(tmp_path / "a.mp3"), loop=True, volume=-3.5, fade_in=4)])
        p.save(str(tmp_path / "p.qcut"))
        assert Project.load(str(tmp_path / "p.qcut")).dumps() == p.dumps()
        moved = tmp_path / "moved"
        moved.mkdir()
        os.rename(tmp_path / "a.mp3", moved / "a.mp3")
        os.rename(tmp_path / "p.qcut", moved / "p.qcut")
        assert Project.load(str(moved / "p.qcut")).audio[0].path == str(moved / "a.mp3")

    def test_older_projects_stay_silent(self):
        d = Clip(path="a.mp4", src_w=2, src_h=2, src_frames=9, trim_out=9).__dict__.copy()
        for key in ("has_audio", "muted", "volume", "fade_in", "fade_out"):
            del d[key]
        c = Project.from_dict({"clips": [d]}).clips[0]
        assert c.muted and c.has_audio is None
        c.has_audio = True
        assert not c.has_sound

    def test_music_does_not_lengthen_the_video(self):
        p = Project(audio=[track(frames=900)])
        p.refresh_auto()
        assert p.comp_out == 900                 # nothing else there
        p.add_clip(still("a.png"))
        p.refresh_auto()
        assert p.comp_out == 150

    def test_fades_fit_where_it_is_heard(self):
        c = track(frames=900, start=10, fade_in=30, fade_out=30)
        assert c.sound_span(0, 100) == (10, 100)
        assert c.fades((10, 100)) == (30, 30)
        assert c.fades((10, 50)) == (30, 10)
        assert c.sound_span(20, 100) == (20, 100)
        assert c.sound_span(910, 1000) is None
        c.loop = True
        assert c.sound_span(910, 1000) == (910, 1000)
        c.visible = False
        assert c.sound_span(0, 100) is None


# ---- export command ---------------------------------------------------------------
def test_silent_projects_export_without_sound():
    for p in (comp(), comp(audio=[track(visible=False)]), comp(audio=[track(volume=MIN_DB)]),
              comp(audio=[track(start=90)]),
              comp(clips=[still("a.png", has_audio=False)])):
        assert audio_graph(p) == ([], [])
        assert build_mix_command(p, "x") is None
        args, script, _ = build_command(p, "o.mp4")
        os.remove(script)
        assert "-an" in args and "-c:a" not in args


def test_sound_inputs_follow_the_video_inputs():
    p = comp(clips=[still("a.png")], audio=[track("b.mp3"), track("c.mp3")])
    args, script, _ = build_command(p, "o.mp4")
    with open(script, encoding="utf-8") as f:
        graph = f.read()
    os.remove(script)
    inputs = [args[i + 1] for i, a in enumerate(args) if a == "-i"]
    assert inputs == ["a.png", "b.mp3", "c.mp3"]
    assert "[1:a:0]" in graph and "[2:a:0]" in graph and "amix=inputs=2" in graph
    assert "-an" not in args


# ---- what it sounds like ------------------------------------------------------------
@ffmpeg
def test_probe_audio(sounds, media):
    assert probe_audio(sounds["tone"]) == 60
    assert probe_audio(sounds["talkie"]) == pytest.approx(90, abs=1)
    assert probe_audio(media["mp4"]) is None and probe_audio(media["gif"]) is None


@ffmpeg
def test_position_trim_and_volume(sounds, tmp_path):
    # the loud second (30..60 of the source), from 5 frames in, starting at frame 20
    p = comp(audio=[track(sounds["steps"], 90, trim_in=35, trim_out=80, start=20, volume=6.0206)])
    v = levels(p, tmp_path)
    assert max(v[:20]) == 0
    assert all(x == pytest.approx(0.5, abs=0.02) for x in v[20:45])
    assert max(v[46:]) < 0.02


@ffmpeg
def test_loop_is_seamless_from_any_comp_in(sounds, tmp_path):
    c = track(sounds["steps"], 90, trim_in=30, trim_out=50, loop=True)
    p = comp(150, audio=[c])
    p.comp_in = 33
    assert min(levels(p, tmp_path)) == pytest.approx(0.25, abs=0.02)
    c.trim_in, c.trim_out = 20, 40               # half silent: the phase shows
    v = levels(p, tmp_path)
    assert [x > 0.1 for x in v] == [(t % 20) >= 10 for t in range(33, 150)]


@ffmpeg
def test_fades_reach_the_end_of_the_composition(sounds, tmp_path):
    p = comp(50, audio=[track(sounds["tone"], 60, fade_in=10, fade_out=20)])
    v = levels(p, tmp_path)
    assert v[0] < 0.06 and v[5] == pytest.approx(0.3, abs=0.04)
    assert v[20] == pytest.approx(0.5, abs=0.02)
    assert v[40] == pytest.approx(0.25, abs=0.04) and v[49] < 0.04


@ffmpeg
def test_mix_adds_up_and_never_clips(sounds, tmp_path):
    a, b = (track(sounds["steps"], 90) for _ in "ab")
    assert max(levels(comp(audio=[a, b]), tmp_path)) == pytest.approx(0.5, abs=0.02)
    for c in (a, b):
        c.volume = 12
    v = levels(comp(audio=[a, b]), tmp_path)
    assert 0.95 < max(v) <= 1


@ffmpeg
def test_export_has_picture_and_sound(sounds, render):
    v = Clip(path=sounds["talkie"], src_w=320, src_h=240, src_frames=90, w=320, h=240,
             trim_out=90, has_audio=True)
    out, total = render(Project(width=320, height=240, comp_auto=False, comp_out=75, clips=[v],
                                audio=[track(sounds["tone"], loop=True)]))
    assert frame_count(out) == total == 75
    assert probe_audio(out) == pytest.approx(75, abs=2)
    v.muted = True
    out, _ = render(Project(width=320, height=240, comp_auto=False, comp_out=75, clips=[v]), "b.mp4")
    assert probe_audio(out) is None


@ffmpeg
def test_normalize_measures_the_trimmed_part(sounds):
    assert audio.peak_db(sounds["steps"], 30, 60) == pytest.approx(20 * math.log10(0.25), abs=0.1)
    assert audio.peak_db(sounds["steps"], 0, 25) is None
    assert audio.normalize_gain(-12) == 11 and audio.normalize_gain(-80) == 24


# ---- preview playback -----------------------------------------------------------------
def wait(ready, seconds=30):
    end = time.time() + seconds
    while not ready() and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.005)
    assert ready()


@pytest.fixture
def player(qapp):  # noqa: F811
    at = {"t": 0.0}
    m = audio.MixPlayer(lambda: at["t"])
    m.at = at
    yield m
    m.close()


def heard(sink):
    s = array("h", bytes(sink.data))[::2]
    return [max(map(abs, s[i:i + SPF])) / 32768 > 0.1 for i in range(0, len(s) // SPF * SPF, SPF)]


@ffmpeg
def test_player_starts_at_the_playhead_and_wraps(player, sounds, sinks):
    p = comp(62, audio=[track(sounds["steps"], 90)])     # heard from 30 on
    p.comp_in = 28
    player.update(p)
    wait(lambda: not player.pending)
    player.at["t"] = 60
    player.play()
    sink = sinks[-1]
    for t in (61, 28, 29, 30):                 # the device plays on, and so does the playhead
        sink.play(SPF * 4)
        player.at["t"] = t
        player.pump()
    # 60, 61, then round to 28, 29 (still silent), 30, ...
    assert heard(sink)[:6] == [False, False, False, False, True, True]
    player.stop()
    assert player.sink is None


@ffmpeg
def test_player_catches_up_when_it_drifts(player, sounds, sinks):
    player.update(comp(90, audio=[track(sounds["tone"], loop=True)]))
    wait(lambda: not player.pending)
    player.play()
    queued = sinks[-1].queued // 4
    player.at["t"] = 0.5                       # a little off is left alone, or it would crackle
    player.pump()
    assert player.pos == queued
    player.at["t"] = 40
    player.pump()
    assert player.pos == 40 * SPF + queued


@ffmpeg
def test_player_renders_only_when_the_sound_changes(player, sounds):
    p = comp(audio=[track(sounds["tone"])], clips=[still("gone.png")])
    player.update(p)
    wait(lambda: not player.pending)
    first = player.file.name
    p.clips[0].x = 50
    player.update(p)
    assert not player.pending
    p.audio[0].volume = -6
    player.update(p)
    player.update(p)
    wait(lambda: not player.pending)
    assert player.file.name != first and not os.path.exists(first)
    p.audio.append(track("C:/not there.mp3"))      # doesn't silence the others
    player.update(p)
    assert not player.pending and player.file
    p.audio.clear()
    player.update(p)
    assert player.file is None
    player.close()


@ffmpeg
def test_player_without_a_sound_card(player, sounds, monkeypatch):
    monkeypatch.setattr(audio, "open_sink", lambda: None)
    player.update(comp(audio=[track(sounds["tone"])]))
    player.play()
    wait(lambda: not player.pending)
    player.resync()
    player.stop()


@ffmpeg
def test_length_of_files_that_dont_store_it(media, tmp_path):
    """Raw AAC, MP3 without a Xing header, and FLAC written to a pipe."""
    d = media["dir"]
    # loud, then silent, then loud: the bitrate changes a lot, so a guess from it is far off
    src = "aevalsrc='(random(0)-0.5)*(lt(t,5)+gte(t,11))':s=48000:d=12"
    aac, mp3, flac = d / "ráw.aac", d / "no xing.mp3", d / "piped.flac"
    run_ffmpeg("-f", "lavfi", "-i", src, "-c:a", "aac", str(aac))
    run_ffmpeg("-f", "lavfi", "-i", src, "-c:a", "libmp3lame", "-q:a", "4",
               "-write_xing", "0", str(mp3))
    flac.write_bytes(subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", src, "-f", "flac", "pipe:1"],
        capture_output=True, check=True).stdout)
    for f in (aac, mp3, flac):
        assert probe_audio(str(f)) == pytest.approx(360, abs=3), f.name
    # and a trimmed raw file plays the right part
    heard = levels(comp(60, audio=[track(str(aac), 360, trim_in=300)]), tmp_path)
    assert max(heard[:27]) < 0.05 and min(heard[33:57]) > 0.2


# ---- editor -----------------------------------------------------------------------------
@pytest.fixture
def with_tone(window, sounds):  # noqa: F811
    """The 90-frame video plus a 60-frame audio track, selected."""
    window.import_files([sounds["tone"]])
    wait(lambda: not window.waves.running and not window.player.pending)
    window.timeline.fit()
    return window, window.project.audio[0]


class TestEditor:
    pytestmark = gui

    def test_import_and_panels(self, with_tone):
        w, a = with_tone
        assert (a.src_frames, a.length, a.start) == (60, 60, 0)
        assert w.selected() is a and w.project.comp_out == 90
        assert not w.clip_box.isVisible() and w.sound_box.isVisible()
        assert w.clip_list.item(1).text().startswith("♪")
        assert len(w.waves.get(a.path)) == pytest.approx(240, abs=2)
        assert max(w.waves.get(a.path)) == pytest.approx(127, abs=8)
        w.select_clip(w.project.clips[0].id)
        assert w.clip_box.isVisible() and not w.sound_box.isVisible()     # a silent video
        assert w.selected() is w.project.clips[0]

    def test_panel_edits_and_undo(self, with_tone):
        w, a = with_tone
        box = w.sound_box
        box.slider.setValue(-12)
        box.fade_out.setValue(15)
        box.trim_in.setValue(10)
        box.start.setValue(5)
        box.loop.setChecked(True)
        assert (a.volume, a.fade_out, a.trim_in, a.start, a.loop) == (-12, 15, 10, 5, True)
        w.commit()
        w.undo()
        assert w.project.audio[0].volume == 0
        w.redo()
        assert w.project.audio[0].volume == -12 and w.selected() is w.project.audio[0]

    def test_canvas_controls_leave_audio_alone(self, with_tone):
        w, a = with_tone
        before = w.project.dumps()
        w.size_preset("fill")
        w.reset_crop()
        w.on_transform_spin()
        w.on_timing_spin()
        assert w.project.dumps() == before

    def test_split_duplicate_remove(self, with_tone):
        w, a = with_tone
        a.fade_in = a.fade_out = 5
        w.set_time(0)
        w.split_clip()
        assert len(w.project.audio) == 1               # nothing to cut there
        w.set_time(25)
        w.split_clip()
        a, b = w.project.audio
        assert (a.trim_in, a.trim_out, a.start, a.fade_in, a.fade_out) == (0, 25, 0, 5, 0)
        assert (b.trim_in, b.trim_out, b.start, b.fade_in, b.fade_out) == (25, 60, 25, 0, 5)
        assert w.selected() is b
        w.duplicate_clip()
        assert [c.start for c in w.project.audio] == [0, 25, 25]
        w.remove_clip()
        assert w.project.audio == [a, b] and w.selected() is None

    def test_cut_at_playhead(self, with_tone):
        w, a = with_tone
        w.set_time(20)
        w.timing_preset("in")
        w.set_time(39)
        w.timing_preset("out")
        assert (a.start, a.trim_in, a.trim_out) == (20, 20, 40)

    def test_normalize(self, with_tone, monkeypatch):
        w, a = with_tone
        w.normalize_sound()
        assert a.volume == pytest.approx(5, abs=0.2)     # peak -6 dB to -1 dB

    def test_video_sound_and_detach(self, window, sounds):  # noqa: F811
        w = window
        w.import_files([sounds["talkie"]])
        settle(w)
        c = w.project.clips[-1]
        assert c.has_audio and c.has_sound
        assert w.clip_box.isVisible() and w.sound_box.isVisible()
        w.sound_box.play.setChecked(False)
        assert c.muted and not w.sound_box.volume.isEnabled()
        w.sound_box.play.setChecked(True)
        c.start, c.volume, c.after = 12, -4, "loop"
        w.detach_sound()
        a = w.project.audio[0]
        assert c.muted and w.selected() is a
        assert (a.path, a.start, a.volume, a.loop, a.length) == (c.path, 12, -4, True, c.length)
        wait(lambda: not w.waves.running)
        assert max(w.waves.get(a.path)) > 100

    def test_add_only_the_sound_of_a_video(self, window, sounds, media, monkeypatch, warnings):  # noqa: F811
        files = [sounds["talkie"], media["mp4"]]
        monkeypatch.setattr(QFileDialog, "getOpenFileNames",
                            staticmethod(lambda *a, **k: (files, "")))
        window.add_audio()
        assert [c.path for c in window.project.audio] == [sounds["talkie"]]
        assert len(window.project.clips) == 1 and "no sound" in warnings[0]

    def test_drop_audio_on_the_timeline(self, window, sounds):  # noqa: F811
        from PySide6.QtCore import QPointF
        t = window.timeline
        t.fit()
        assert drop(window, [sounds["tone"]], t, QPointF(t.fx(47), row_y(0)))
        assert window.project.audio[0].start == window.shown_drop > 0

    def test_older_project_can_be_unmuted(self, window, sounds, tmp_path):  # noqa: F811
        import json
        path = tmp_path / "old.qcut"
        d = Project(clips=[Clip(path=sounds["talkie"], src_w=320, src_h=240, src_frames=90,
                                w=320, h=240, trim_out=90)]).to_dict()
        for key in ("has_audio", "muted", "volume", "fade_in", "fade_out"):
            del d["clips"][0][key]
        del d["audio"]
        path.write_text(json.dumps(d), encoding="utf-8")
        assert window.open_project(str(path), ask_save=False)
        settle(window)
        c = window.project.clips[0]
        assert c.has_audio and c.muted and not window.is_dirty()
        window.select_clip(c.id)
        assert window.sound_box.isVisible() and not window.sound_box.play.isChecked()

    def test_playing_starts_and_stops_the_sound(self, with_tone, sinks):
        w, a = with_tone
        w.set_time(10)
        w.toggle_play()
        assert w.player.sink is sinks[-1] and sinks[-1].data
        w.seek(40)
        assert int(w.play_pos()) in (40, 41) and w.player.sink is sinks[-1]
        w.btn_mute.setChecked(True)
        assert sinks[-1].volume == 0
        w.toggle_play()
        assert w.player.sink is None

    def test_mute_button_says_when_theres_no_output(self, with_tone, monkeypatch):
        w, _ = with_tone
        found = audio.open_sink
        monkeypatch.setattr(audio, "open_sink", lambda: None)
        w.toggle_play()
        w.toggle_play()
        assert "No output" in w.btn_mute.text() and "No usable audio" in w.btn_mute.toolTip()
        w.btn_mute.toggle()                            # still there after muting and back
        w.btn_mute.toggle()
        assert "No output" in w.btn_mute.text()
        monkeypatch.setattr(audio, "open_sink", found)
        w.toggle_play()                                # connected: Play finds it
        w.toggle_play()
        assert w.btn_mute.text() == "🔊" and w.btn_mute.toolTip().startswith("Mute")

    def test_changing_the_range_after_looping_keeps_the_playhead(self, with_tone, monkeypatch):
        w, _ = with_tone
        w.set_time(0)
        w.toggle_play()
        w.play_timer.setInterval(10**6)      # only the calls below move the playhead
        ms = 0
        monkeypatch.setattr(w, "clock", type("Clock", (), {"elapsed": lambda _: ms})())
        for ms in range(0, 6501, 500):       # 195 frames: two passes of 90, and 15 more
            w.play_pos()
        assert w.play_pos() == pytest.approx(15)
        w.project.comp_out = 100
        assert w.play_pos() == pytest.approx(15)
        ms += 1000
        assert w.play_pos() == pytest.approx(45)
        w.stop()


class TestTimeline:
    pytestmark = gui

    def test_move_trim_and_toggle(self, with_tone):
        w, a = with_tone
        t, y, alt = w.timeline, row_y(1), Qt.AltModifier
        drag(t, (t.fx(30), y), (t.fx(30) + 6, y), (t.fx(40), y), mods=alt)
        assert a.start == pytest.approx(10, abs=1)
        end = a.end()
        drag(t, (t.fx(a.start), y + 6), (t.fx(a.start + 15), y + 6), mods=alt)
        assert a.trim_in == pytest.approx(15, abs=1) and a.end() == end
        assert w.project.comp_out == 90
        check(t, 1)
        assert not a.visible and w.selected() is a

    def test_fade_handles(self, with_tone):
        w, a = with_tone
        t, y = w.timeline, row_y(1) - 7
        x_in, x_out = t.fade_handles(a)
        drag(t, (x_in, y), (x_in + 10, y), (x_in + 20 * t.pps(), y))
        assert a.fade_in == pytest.approx(20, abs=1)
        x_out = t.fade_handles(a)[1]
        drag(t, (x_out, y), (x_out - 10, y), (x_out - 5000, y))
        assert a.fade_in + a.fade_out == a.length          # stops where the fades meet
        assert (a.start, a.trim_in, a.trim_out) == (0, 0, 60)
        w.undo()
        assert w.project.audio[0].fade_out == 0

    def test_audio_and_clips_do_not_mix(self, with_tone, sounds):
        w, a = with_tone
        w.import_files([sounds["steps"]])
        b = w.project.audio[1]
        t = w.timeline
        x = t.fx(30)
        drag(t, (x, row_y(2)), (x, row_y(2) - 8), (x, row_y(0)))      # up past the video
        assert w.project.audio == [b, a] and len(w.project.clips) == 1
        drag(t, (x, row_y(0)), (x, row_y(0) + 8), (x, row_y(2)))      # the video, down
        assert [type(c) for c in t.rows()] == [Clip, AudioClip, AudioClip]
        mouse(t, QEvent.MouseButtonPress, x, row_y(1))
        mouse(t, QEvent.MouseButtonRelease, x, row_y(1))
        assert w.selected() is b

    def test_paints_every_state(self, with_tone):
        w, a = with_tone
        a.start, a.fade_in, a.fade_out, a.volume = 5, 10, 30, -5
        for loop in (False, True):
            a.loop = loop
            for a.visible in (True, False):
                for zoom in (1, 40, 0.01):
                    w.timeline.zoom(zoom, 500)
                    assert not w.timeline.grab().isNull()
        assert RATE == SPF * 30


@pytest.mark.gui
@ffmpeg
def test_saving_is_offered_for_audio_only_projects(window, monkeypatch, sounds):  # noqa: F811
    window.new_project()
    window.import_files([sounds["tone"]])
    asked = []
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: asked.append(1) or QMessageBox.Discard))
    assert window.project.comp_out == 60 and window.maybe_save() and asked



import json
import os

import pytest

from quickcut.model import FPS, Clip, Project, fmt_time


def clip(**kw):
    base = dict(path="C:/clips/a.mp4", src_w=640, src_h=360, src_frames=90,
                w=640, h=360, trim_in=0, trim_out=90)
    base.update(kw)
    return Clip(**base)


class TestTiming:
    def test_plays_inside_range_only(self):
        c = clip(trim_in=10, trim_out=40, start=5)
        assert c.length == 30 and c.end() == 35
        assert c.source_frame_at(4) is None
        assert c.source_frame_at(5) == 10
        assert c.source_frame_at(34) == 39
        assert c.source_frame_at(35) is None

    def test_loop_wraps_to_trim_in(self):
        c = clip(trim_in=10, trim_out=40, start=0, after="loop")
        assert c.source_frame_at(29) == 39
        assert c.source_frame_at(30) == 10
        assert c.source_frame_at(95) == 15

    def test_hidden_clip_shows_nothing(self):
        c = clip(visible=False)
        assert c.source_frame_at(0) is None
        assert c.display_at(0) is None

    def test_crop_size(self):
        c = clip(crop_l=10, crop_r=30, crop_t=5, crop_b=15)
        assert (c.crop_w, c.crop_h) == (600, 340)


class TestOutsidePlayback:
    def test_default_is_hidden(self):
        c = clip(trim_in=10, trim_out=40, start=20)
        assert c.before == c.after == "hidden"
        assert c.display_at(0) is None
        assert c.display_at(100) is None

    def test_hold_uses_first_and_last_frame(self):
        c = clip(trim_in=10, trim_out=40, start=20, before="hold", after="hold")
        assert c.display_at(0) == (10, "hold")
        assert c.display_at(25) == (15, "play")
        assert c.display_at(100) == (39, "hold")

    def test_hold_dim(self):
        c = clip(trim_in=10, trim_out=40, start=20, before="hold_dim")
        assert c.display_at(0) == (10, "hold_dim")

    def test_looping_clip_only_holds_before_start(self):
        c = clip(trim_in=0, trim_out=30, start=20, before="hold", after="loop")
        assert c.display_at(0) == (0, "hold")
        assert c.display_at(500)[1] == "play"

    def test_unknown_mode_treated_as_hidden(self):
        c = clip(start=20, before="something-new")
        assert c.display_at(0) is None


class TestProject:
    def test_auto_out_follows_longest_visible_clip(self):
        p = Project(clips=[clip(trim_out=30), clip(trim_out=60, start=10),
                           clip(trim_out=90, start=50, visible=False)])
        p.refresh_auto()
        assert p.comp_out == 70

    def test_manual_out_is_kept(self):
        p = Project(comp_auto=False, comp_out=12, clips=[clip()])
        p.refresh_auto()
        assert p.comp_out == 12

    def test_empty_project_defaults_to_ten_seconds(self):
        p = Project()
        p.refresh_auto()
        assert p.comp_out == FPS * 10

    def test_dumps_round_trip(self):
        p = Project(width=1080, height=1350, clips=[clip(before="hold_dim", after="loop")])
        assert Project.loads(p.dumps()).dumps() == p.dumps()

    def test_save_load_round_trip(self, tmp_path):
        src = tmp_path / "a.mp4"
        src.write_bytes(b"")
        p = Project(clips=[clip(path=str(src), x=12, y=34, crop_l=5)])
        f = tmp_path / "proj.json"
        p.save(str(f))
        assert Project.load(str(f)).dumps() == p.dumps()

    def test_load_falls_back_to_relative_path(self, tmp_path):
        """A project folder moved together with its clips still finds them."""
        old = tmp_path / "old"
        old.mkdir()
        (old / "clips").mkdir()
        (old / "clips" / "a.mp4").write_bytes(b"")
        Project(clips=[clip(path=str(old / "clips" / "a.mp4"))]).save(str(old / "p.json"))
        new = tmp_path / "new"
        old.rename(new)
        loaded = Project.load(str(new / "p.json"))
        assert os.path.normpath(loaded.clips[0].path) == os.path.normpath(new / "clips" / "a.mp4")

    def test_old_projects_without_newer_fields_load(self, tmp_path):
        """Projects saved before outside playback existed default to hidden."""
        d = json.loads(Project(clips=[clip()]).dumps())
        del d["clips"][0]["before"], d["clips"][0]["after"], d["added"]
        loaded = Project.from_dict(d)
        assert loaded.clips[0].before == loaded.clips[0].after == "hidden"

    @pytest.mark.parametrize("loop, outside, before, after", [
        (False, "hidden", "hidden", "hidden"), (False, "hold", "hold", "hold"),
        (True, "hidden", "hidden", "loop"), (True, "hold_dim", "hold_dim", "loop")])
    def test_projects_up_to_0_3_keep_their_look(self, loop, outside, before, after):
        d = json.loads(Project(clips=[clip()]).dumps())
        del d["clips"][0]["before"], d["clips"][0]["after"]
        d["clips"][0].update(loop=loop, outside=outside)
        c = Project.from_dict(d).clips[0]
        assert (c.before, c.after) == (before, after)

    def test_added_order_ignores_layering_and_survives_saving(self):
        a, b, c = clip(), clip(), clip()
        p = Project()
        for x in (a, b, c):
            p.add_clip(x)
        p.clips = [c, a, b]
        assert p.clips_by_added() == [a, b, c]
        p = Project.loads(p.dumps())
        assert [x.id for x in p.clips_by_added()] == [a.id, b.id, c.id]
        p.remove_clip(p.find(b.id))
        assert p.added == [a.id, c.id]

    def test_find(self):
        c = clip()
        p = Project(clips=[c])
        assert p.find(c.id) is c
        assert p.find("nope") is None


def test_fmt_time():
    assert fmt_time(0) == "00:00:00"
    assert fmt_time(FPS * 61 + 7) == "01:01:07"
    assert fmt_time(-5) == "00:00:00"

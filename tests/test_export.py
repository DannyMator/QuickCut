"""Export command building (no ffmpeg needed)."""
import os
import re

from quickcut.export import build_command, holds, occurrences
from quickcut.model import Clip, Project


def clip(**kw):
    base = dict(path="C:/clips/a.gif", src_w=200, src_h=120, src_frames=43,
                w=200, h=120, trim_in=0, trim_out=43)
    base.update(kw)
    return Clip(**base)


class TestOccurrences:
    def test_single_pass(self):
        assert list(occurrences(clip(start=10), 0, 100)) == [(0, 43, 10)]

    def test_clipped_by_comp_range(self):
        # comp 20..40: clip plays 10..53, visible part starts 10 frames in
        assert list(occurrences(clip(start=10), 20, 40)) == [(10, 20, 0)]

    def test_outside_comp_range(self):
        assert list(occurrences(clip(start=200), 0, 100)) == []

    def test_loop_covers_whole_range_without_gaps(self):
        segs = list(occurrences(clip(after="loop"), 0, 172))
        assert [s[2] for s in segs] == [0, 43, 86, 129]
        assert sum(s[1] for s in segs) == 172
        # each pass starts where the previous ended
        for (_, ln, off), (_, _, nxt) in zip(segs, segs[1:]):
            assert off + ln == nxt

    def test_loop_starting_mid_comp_in(self):
        segs = list(occurrences(clip(after="loop"), 50, 100))
        assert segs[0] == (7, 36, 0)          # 50 = 43 + 7
        assert sum(s[1] for s in segs) == 50


class TestHolds:
    def test_none_when_hidden(self):
        assert list(holds(clip(start=10), 0, 100)) == []

    def test_before_and_after(self):
        c = clip(start=10, before="hold", after="hold")
        assert list(holds(c, 0, 100)) == [(0, 10, 0, False), (42, 47, 53, False)]

    def test_loop_has_no_after_hold(self):
        c = clip(start=10, before="hold_dim", after="loop")
        assert list(holds(c, 0, 100)) == [(0, 10, 0, True)]

    def test_respects_comp_in(self):
        c = clip(start=30, before="hold", after="hold")
        assert list(holds(c, 20, 100))[0] == (0, 10, 0, False)


class TestBuildCommand:
    def build(self, p):
        args, script, total = build_command(p, "out.mp4")
        with open(script, encoding="utf-8") as f:
            graph = f.read()
        os.remove(script)
        return args, graph, total

    def test_frame_count_and_inputs(self):
        p = Project(comp_auto=False, comp_out=172, clips=[clip(after="loop")])
        args, graph, total = self.build(p)
        assert total == 172
        assert args.count("-i") == 4
        assert args[args.index("-frames:v") + 1] == "172"

    def test_offsets_are_whole_frames(self):
        """Regression: float second offsets were truncated a frame early -> black seam."""
        p = Project(comp_auto=False, comp_out=172, clips=[clip(after="loop")])
        _, graph, _ = self.build(p)
        offsets = [int(m) for m in re.findall(r"setpts=N\+(\d+)\[", graph)]
        assert offsets == [0, 43, 86, 129]
        assert "/TB" not in graph

    def test_segments_padded_to_exact_length(self):
        p = Project(comp_auto=False, comp_out=50, clips=[clip(after="loop")])
        _, graph, _ = self.build(p)
        assert "tpad=stop_mode=clone" in graph
        assert "trim=end_frame=43" in graph and "trim=end_frame=7" in graph

    def test_hidden_clips_are_skipped(self):
        p = Project(comp_auto=False, comp_out=50, clips=[clip(), clip(visible=False)])
        args, _, _ = self.build(p)
        assert args.count("-i") == 1

    def test_crop_scale_and_even_sizes(self):
        c = clip(crop_l=10, crop_t=4, crop_r=20, crop_b=6, w=101, h=55, x=7, y=9)
        p = Project(width=1081, height=721, comp_auto=False, comp_out=10, clips=[c])
        _, graph, _ = self.build(p)
        assert "s=1080x720" in graph                 # canvas rounded to even (x264 needs it)
        assert "crop=170:110:10:4" in graph
        assert re.search(r"scale=(\d+):(\d+)", graph).groups() == ("100", "56")
        assert "overlay=x=7:y=9" in graph

    def test_dim_hold_darkens(self):
        p = Project(comp_auto=False, comp_out=100,
                    clips=[clip(start=10, before="hold_dim", after="hold_dim")])
        _, graph, _ = self.build(p)
        assert graph.count("colorchannelmixer=rr=0.5") == 2

#!/usr/bin/env python3
"""Regression fixtures: actual short 1080p encodes, cache integrity and draft alignment."""
import os
import tempfile
import unittest
from pathlib import Path
os.environ["VELVET_ACCELERATOR"]="cpu"
import velvet_v3_performance as p
from velvet_unified_pipeline import run,probe
from velvet_v3_alignment import align,plan_cues

class PerformanceTests(unittest.TestCase):
    def test_cache_detects_corruption(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);src=root/"src";src.write_bytes(b"fixture")
            dst=root/"x.mp4"
            with p.cache_lock(root,"x"):
                p.publish_cache(src,dst)
                self.assertTrue(p.valid_cache(dst))
                dst.write_bytes(b"broken")
                self.assertFalse(p.valid_cache(dst))
    def test_cut_and_fade_groups(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);clips=[]
            for i,color in enumerate(("red","blue","green")):
                clip=root/f"{i}.mp4"
                run(["ffmpeg","-v","error","-y","-f","lavfi","-i",f"color={color}:s=1920x1080:r=25:d=1",
                     "-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-t","1",*p.video_args(),
                     "-pix_fmt","yuv420p","-c:a","aac","-b:a","160k",clip])
                clips.append(clip)
            cut=root/"cut.mp4";fade=root/"fade.mp4"
            shots=[{"duration":1.0} for _ in clips]
            stats=p.assemble(shots,clips,cut,run,probe)
            self.assertEqual(stats["fade_groups_encoded"],0)
            self.assertEqual(stats["stream_copy_groups"],3)
            shots[1]["transition_out"]={"type":"crossfade","seconds":.4}
            stats=p.assemble(shots,clips,fade,run,probe)
            self.assertEqual(stats["fade_groups_encoded"],1)
            self.assertEqual(stats["fade_input_seconds"],2)
            for out,duration in ((cut,3),(fade,2.6)):
                run(["ffmpeg","-v","error","-xerror","-i",out,"-f","null","-"])
                self.assertLess(abs(float(probe(out)["format"]["duration"])-duration),.25)
    def test_alignment_does_not_invent_missing_times(self):
        observed=[{"text":w,"start":i*.3,"end":i*.3+.25,"probability":.95} for i,w in enumerate(["Bonjour","Paris","extra","ici"])]
        a=align("Bonjour Paris est ici",observed)
        self.assertEqual(a["matched_words"],3)
        self.assertTrue(a["issues"])
        plans=plan_cues(a,[{"plan_id":"p1","first_word":0,"last_word_exclusive":2},{"plan_id":"p2","first_word":2,"last_word_exclusive":4}])
        self.assertEqual(plans[0]["status"],"DRAFT_NOT_APPROVED")
        self.assertIsNone(plans[1]["start"])

if __name__=="__main__":
    unittest.main(verbosity=2)

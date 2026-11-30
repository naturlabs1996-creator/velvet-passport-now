#!/usr/bin/env python3
"""Small real-media regression test. No private content or commercial claims."""
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from PIL import Image
from velvet_v3_ledger import Ledger
from velvet_v3_batch import run_batch

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

class BatchTests(unittest.TestCase):
    def test_parallel_pair_resume_and_failure_isolation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            image = root/"fixture.png"
            Image.new("RGB",(640,480),(50,80,110)).save(image)
            # Deliberately synthetic test data, never used as historical content.
            entries=[]
            for lang in ("fr","en"):
                manifest=root/(lang+".json")
                shot={"id":"P01","kind":"photo","source":image.name,"sha256":sha(image),
                      "duration":1.0,"spoken":False,"audio":{"mode":"silence"}}
                manifest.write_text(json.dumps({"schema":"velvet-unified-av/v2",
                    "global_video_template":"velvet-master-frame/v1","route_id":"TEST-V3-01",
                    "expected_plan_ids":["P01"],"scenes":[{"id":"S01","plans":[shot]}]}))
                entries.append({"manifest":str(manifest),"root":str(root),"language":lang})
            work=root/"work"; work.mkdir()
            db=work/"production.sqlite"; ledger=Ledger(db); ledger.close()
            bad={"manifest":str(root/"missing.json"),"root":str(root),"language":"fr"}
            first=run_batch(entries+[bad],work,db,2,1)
            self.assertEqual(first["bilingual_private_qa_pairs"],1,first)
            self.assertEqual(sorted(r["status"] for r in first["results"]),
                             ["PREFLIGHT_BLOCKED","PRIVATE_QA_DONE","PRIVATE_QA_DONE"],first)
            second=run_batch(entries,work,db,2,1)
            self.assertEqual([r["status"] for r in second["results"]],["REUSED","REUSED"],second)
            ledger=Ledger(db)
            try: self.assertEqual([r["attempt"] for r in ledger.status()],[1,1])
            finally: ledger.close()


    def test_two_bilingual_pairs_auto_cpu_and_verified_resume(self):
        """Synthetic non-editorial integration fixture; never a full-route benchmark."""
        import time
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            entries=[]
            for route_idx in (1,2):
                route=f"TEST-INTEGRATION-{route_idx:02d}"
                plans=[]
                for shot_idx in (1,2):
                    image=root/f"fixture-{route_idx}-{shot_idx}.png"
                    Image.new("RGB",(640,480),(40*route_idx,60*shot_idx,110)).save(image)
                    plans.append({"id":f"P{shot_idx:02d}","kind":"photo","source":image.name,
                                  "sha256":sha(image),"duration":1.0,"spoken":False,
                                  "audio":{"mode":"silence"}})
                for lang in ("fr","en"):
                    manifest=root/f"{route}-{lang}.json"
                    manifest.write_text(json.dumps({"schema":"velvet-unified-av/v2",
                        "global_video_template":"velvet-master-frame/v1","route_id":route,
                        "expected_plan_ids":[x["id"] for x in plans],
                        "scenes":[{"id":"S01","plans":plans}]}))
                    entries.append({"manifest":str(manifest),"root":str(root),"language":lang})
            work=root/"work";work.mkdir();db=work/"production.sqlite"
            ledger=Ledger(db);ledger.close()
            start=time.monotonic()
            first=run_batch(entries,work,db,None,1,"cpu",2)
            first_seconds=time.monotonic()-start
            self.assertEqual(first["bilingual_private_qa_pairs"],2,first)
            self.assertEqual([x["status"] for x in first["results"]],["PRIVATE_QA_DONE"]*4,first)
            self.assertIsNotNone(first["resource_governor"]["selected"])
            ledger=Ledger(db)
            try:
                initial={row["id"]:ledger.claim(row["id"])["outputs"] for row in ledger.status()}
                self.assertEqual(len(initial),4)
            finally:ledger.close()
            start=time.monotonic()
            second=run_batch(entries,work,db,None,1,"cpu",2)
            resume_seconds=time.monotonic()-start
            self.assertEqual(second["bilingual_private_qa_pairs"],2,second)
            self.assertEqual([x["status"] for x in second["results"]],["REUSED"]*4,second)
            self.assertIsNone(second["resource_governor"],"Resume must not recalibrate")
            ledger=Ledger(db)
            try:
                self.assertEqual([x["attempt"] for x in ledger.status()],[1]*4)
                final={row["id"]:ledger.claim(row["id"])["outputs"] for row in ledger.status()}
                self.assertEqual(initial,final)
            finally:ledger.close()
            print("VALIDATION_TWO_PAIR "+json.dumps({"scope":"SYNTHETIC_PRIVATE_QA_ONLY",
                "films":4,"plans_per_film":2,"first_seconds":round(first_seconds,3),
                "resume_seconds":round(resume_seconds,3),"new_renders_on_resume":0,
                "recalibration_on_resume":False,"selected":first["resource_governor"]["selected"]},
                sort_keys=True))

if __name__=="__main__":
    unittest.main(verbosity=2)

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

if __name__=="__main__":
    unittest.main(verbosity=2)

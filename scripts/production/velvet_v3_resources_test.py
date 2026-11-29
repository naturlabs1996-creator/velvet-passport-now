#!/usr/bin/env python3
"""Deterministic policy tests plus optional real FFmpeg calibration smoke."""
import tempfile
import unittest
from pathlib import Path
from velvet_v3_resources import Resources,capacity,candidates,choose,calibrate,adaptive_batches,estimated_job_ram

class ResourceTests(unittest.TestCase):
    def test_memory_and_cpu_caps(self):
        self.assertEqual(capacity(Resources(16,3840,(),50000),"cpu"),2)
        self.assertEqual(capacity(Resources(2,32000,(),50000),"cpu"),1)
        self.assertEqual(capacity(Resources(16,1800,(),50000),"cpu"),0)
        self.assertEqual(capacity(Resources(16,32000,(),100),"cpu"),0)
    def test_gpu_not_summed(self):
        self.assertEqual(capacity(Resources(16,32000,(1000,12000),50000),"gpu"),0)
        self.assertEqual(capacity(Resources(16,32000,(16000,16000),50000),"gpu"),2)
        self.assertEqual(capacity(Resources(16,32000,(),50000),"gpu"),0)
    def test_calibration_measured_not_maximum(self):
        r=Resources(16,32000,(),50000)
        def fake(m,n,total,w):
            self.assertEqual(total,8)
            return {"mode":m,"workers":n,"seconds":total/{1:1,2:2,4:2.02,8:1.8}[n]}
        result=calibrate(Path("."),measure=fake,detect=lambda _:r)
        self.assertEqual(result["selected"]["workers"],2)
        self.assertEqual(candidates(3),[1,2,3])
    def test_gpu_failure_uses_successful_cpu_trial(self):
        r=Resources(8,32000,(16000,),50000)
        def fake(m,n,total,w):
            if m=="gpu":raise RuntimeError("NVENC unavailable")
            return {"mode":m,"workers":n,"seconds":total/n}
        report=calibrate(Path("."),measure=fake,detect=lambda _:r)
        self.assertEqual(report["selected"]["mode"],"cpu")
        self.assertTrue(any("error" in row for row in report["trials"]))
    def test_resource_drop_does_not_retry_or_kill(self):
        specs=[{"route":str(n),"language":"fr"} for n in range(5)]
        readings=iter([Resources(8,8000,(),50000),Resources(8,2400,(),50000),Resources(8,1000,(),50000)])
        calls=[]
        def worker(s):calls.append(s["route"]);return dict(s,status="PRIVATE_QA_DONE")
        results,waves=adaptive_batches(specs,Path("."),"cpu",2,1536,worker,lambda _:next(readings))
        self.assertEqual([w["workers"] for w in waves],[2,1])
        self.assertEqual(set(calls),{"0","1","2"})
        self.assertEqual(sum(r["status"]=="RESOURCE_BLOCKED" for r in results),2)
    def test_failure_reduces_next_wave(self):
        specs=[{"route":str(n),"language":"en"} for n in range(5)]
        r=Resources(16,32000,(),50000)
        results,waves=adaptive_batches(specs,Path("."),"cpu",4,1536,
            lambda s:dict(s,status="FAILED" if s["route"]=="0" else "PRIVATE_QA_DONE"),lambda _:r)
        self.assertEqual([w["workers"] for w in waves],[4,2])
        self.assertEqual(len(results),5)
    def test_crossfade_memory_estimate(self):
        shot={"transition_out":{"type":"crossfade","seconds":.5}}
        self.assertGreater(estimated_job_ram({"scenes":[{"plans":[shot,shot,shot,{}]}]}),1536)
    def test_no_feasible_config(self):
        report=calibrate(Path("."),detect=lambda _:Resources(8,1000,(),50000))
        self.assertIsNone(report["selected"])

if __name__=="__main__":unittest.main(verbosity=2)

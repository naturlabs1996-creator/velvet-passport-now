#!/usr/bin/env python3
"""Experimental V3 resource governor. Linux local machine; private QA only.
Calibrate with synthetic FFmpeg workloads, never editorial media. Estimates are
admission limits, not hard OS quotas. No cloud provisioning or paid API calls.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from statistics import median
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

MIB=1024*1024

@dataclass(frozen=True)
class Resources:
    cpu: int
    ram_mib: int
    gpu_free_mib: tuple = ()
    disk_mib: int = 0

def read(path):
    try:return Path(path).read_text().strip()
    except OSError:return ""

def integer(value):
    try:return int(value)
    except (TypeError,ValueError):return None

def inventory(work):
    cpu=len(os.sched_getaffinity(0)) if hasattr(os,"sched_getaffinity") else (os.cpu_count() or 1)
    # Honor container CPU/memory limits, including nested cgroup v2 paths.
    root=Path("/sys/fs/cgroup")
    group=next((line.split(":",2)[2] for line in read("/proc/self/cgroup").splitlines() if line.startswith("0::")),"/")
    leaf=root/group.lstrip("/")
    groups=[leaf,*leaf.parents] if leaf.is_relative_to(root) else [root]
    groups=[g for g in groups if g.is_relative_to(root)]
    mem={}
    for line in read("/proc/meminfo").splitlines():
        parts=line.split()
        if len(parts)>=2 and parts[1].isdigit():mem[parts[0].rstrip(":")]=int(parts[1])//1024
    available=mem.get("MemAvailable",mem.get("MemFree",0))
    for g in groups:
        q=read(g/"cpu.max").split()
        if len(q)==2 and q[0].isdigit() and q[1].isdigit() and int(q[1])>0:
            cpu=min(cpu,max(1,int(q[0])//int(q[1])))
        limit=integer(read(g/"memory.max"));used=integer(read(g/"memory.current"))
        if limit is not None and used is not None:available=min(available,max(0,(limit-used)//MIB))
    # cgroup v1 fallback for older hosts.
    quota=integer(read(root/"cpu/cpu.cfs_quota_us"));period=integer(read(root/"cpu/cpu.cfs_period_us"))
    if quota and quota>0 and period and period>0:cpu=min(cpu,max(1,quota//period))
    limit=integer(read(root/"memory/memory.limit_in_bytes"));used=integer(read(root/"memory/memory.usage_in_bytes"))
    if limit and used is not None:available=min(available,max(0,(limit-used)//MIB))
    gpu=[]
    try:
        visible=os.environ.get("CUDA_VISIBLE_DEVICES")
        if visible not in ("","-1"):
            rows=subprocess.check_output(["nvidia-smi","--query-gpu=index,uuid,memory.free","--format=csv,noheader,nounits"],text=True,timeout=5)
            allowed=None if visible is None else set(visible.split(","))
            for row in rows.splitlines():
                index,uuid,free=(x.strip() for x in row.split(","))
                if allowed is None or index in allowed or uuid in allowed:gpu.append(int(free))
    except (OSError,ValueError,subprocess.SubprocessError):gpu=[]
    return Resources(max(1,cpu),max(0,available),tuple(gpu),shutil.disk_usage(work).free//MIB)

def capacity(r,mode,job_ram=1536,max_workers=8,reserve=768,disk_floor=2048):
    if job_ram<=0 or not 1<=max_workers<=8:raise ValueError("Invalid worker budget")
    if r.disk_mib<disk_floor or r.ram_mib<reserve+job_ram:return 0
    cpu_limit=max(1,r.cpu//2)
    ram_limit=(r.ram_mib-reserve)//job_ram
    gpu_limit=8
    if mode=="gpu":
        # One encoder device only: do not sum VRAM across cards. Conservative session cap.
        gpu_limit=min(2,max(0,(min(r.gpu_free_mib,default=0)-768)//768))
    return max(0,min(max_workers,cpu_limit,ram_limit,gpu_limit))

def estimated_job_ram(data):
    # Decode buffers grow with the largest contiguous crossfade group.
    longest=1;current=1
    for scene in data.get("scenes",[]):
        if scene.get("deleted"):continue
        for plan in scene.get("plans",[]):
            if (plan.get("transition_out") or {}).get("type")=="crossfade":
                current+=1;longest=max(longest,current)
            else:current=1
    return 1536+max(0,longest-2)*192

def candidates(cap):
    return sorted({n for n in (1,2,4,8,cap) if 1<=n<=cap})

def encode_fixture(mode,dest):
    enc=["-c:v","h264_nvenc","-preset","p4","-rc","vbr","-cq","23","-b:v","0"] if mode=="gpu" else ["-c:v","libx264","-preset","veryfast","-crf","24","-threads","2"]
    cmd=["ffmpeg","-v","error","-xerror","-y","-filter_threads","1","-f","lavfi","-i",
         "testsrc2=s=1920x860:r=25:d=1.2","-f","lavfi","-i","anullsrc=r=48000:cl=stereo",
         "-vf","pad=1920:1080:0:0,format=yuv420p,setsar=1",*enc,"-c:a","aac","-t","1.2",str(dest)]
    subprocess.run(cmd,check=True,capture_output=True,timeout=45)
    subprocess.run(["ffmpeg","-v","error","-xerror","-threads","1","-i",str(dest),"-f","null","-"],check=True,capture_output=True,timeout=30)

def trial(mode,n,total,work):
    start=time.monotonic()
    with tempfile.TemporaryDirectory(prefix="v3_calibration_",dir=work) as td:
        with ThreadPoolExecutor(max_workers=n) as pool:
            jobs=[pool.submit(encode_fixture,mode,Path(td)/f"{i}.mp4") for i in range(total)]
            for job in as_completed(jobs):job.result()
    seconds=time.monotonic()-start
    return {"mode":mode,"workers":n,"seconds":round(seconds,3),"jobs_per_second":total/max(seconds,.001)}

def choose(rows):
    passed=[x for x in rows if x.get("jobs_per_second",0)>0]
    if not passed:return None
    best=max(x["jobs_per_second"] for x in passed)
    # Prefer fewer workers and CPU on near ties; reduce contention and GPU use.
    return min((x for x in passed if x["jobs_per_second"]>=best*.95),
               key=lambda x:(x["workers"],x["mode"]!="cpu",-x["jobs_per_second"]))

def calibrate(work,mode="auto",max_workers=8,job_ram=1536,measure=trial,detect=inventory):
    initial=detect(work);rows=[]
    # Same sample count for every CPU/GPU configuration; two measured repetitions.
    modes=("cpu","gpu") if mode=="auto" else (mode,)
    for m in modes:
        cap=capacity(initial,m,job_ram,max_workers)
        for n in candidates(cap):
            if capacity(detect(work),m,job_ram,max_workers)<n:break
            try:
                samples=[]
                for _ in range(2):
                    if capacity(detect(work),m,job_ram,max_workers)<n:
                        raise RuntimeError("Resource headroom decreased during calibration")
                    samples.append(measure(m,n,8,work))
                durations=[x["seconds"] for x in samples]
                elapsed=median(durations)
                rows.append({"mode":m,"workers":n,"seconds":elapsed,
                             "samples_seconds":durations,"jobs_per_second":8/max(elapsed,.001)})
            except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:
                rows.append({"mode":m,"workers":n,"error":str(exc)[-400:]})
                # Do not try higher concurrency after failure in this mode.
                break
    selected=choose(rows)
    return {"resources":asdict(initial),"trials":rows,"selected":selected,
            "status":"CALIBRATED_FIXTURE" if selected else "RESOURCE_BLOCKED",
            "job_ram_estimate_mib":job_ram,
            "limitation":"Synthetic encode/decode proxy; not a certified full-route optimum."}

def adaptive_batches(specs,work,mode,target,job_ram,run_one,detect=inventory):
    """Recheck between waves. Never terminate/retry an active or failed job."""
    pending=list(specs);results=[];waves=[]
    if not 1<=target<=8:raise ValueError("Invalid target")
    while pending:
        r=detect(work)
        cap=capacity(r,mode,job_ram,target)
        if cap==0:
            results.extend({"route":s["route"],"language":s["language"],"status":"RESOURCE_BLOCKED",
                            "reason":"Insufficient available memory, disk or GPU headroom"} for s in pending)
            break
        wave,pending=pending[:cap],pending[cap:]
        start=time.monotonic();done=[]
        with ThreadPoolExecutor(max_workers=cap) as pool:
            jobs={pool.submit(run_one,s):s for s in wave}
            for f in as_completed(jobs):
                try:done.append(f.result())
                except Exception as exc:
                    s=jobs[f];done.append({"route":s["route"],"language":s["language"],"status":"FAILED","reason":str(exc)})
        results.extend(done)
        waves.append({"workers":cap,"jobs":len(wave),"seconds":round(time.monotonic()-start,3),"resources":asdict(r)})
        if any(x["status"]=="FAILED" for x in done):target=max(1,target//2)
    return results,waves

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work",required=True,type=Path)
    p.add_argument("--accelerator",choices=["auto","cpu","gpu"],default="auto")
    p.add_argument("--max-workers",type=int,default=8,choices=range(1,9))
    p.add_argument("--inventory-only",action="store_true")
    a=p.parse_args();a.work.mkdir(parents=True,exist_ok=True)
    result=asdict(inventory(a.work)) if a.inventory_only else calibrate(a.work,a.accelerator,a.max_workers)
    print(json.dumps(result,indent=2))
    return 0 if a.inventory_only or result["selected"] else 2

if __name__=="__main__":raise SystemExit(main())

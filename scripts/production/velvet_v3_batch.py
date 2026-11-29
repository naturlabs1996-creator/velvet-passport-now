#!/usr/bin/env python3
"""V3 experimental batch adapter for the canonical V2 renderer (private QA only).
No publishing, no TTS, no approval mutation. Run on a private persistent local disk.
Batch JSON: {"routes":[{"manifest":"...","root":"...","language":"fr"}, ...]}
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from velvet_v3_ledger import Ledger, artifact, canonical, digest
import velvet_unified_pipeline as v2
import velvet_v3_resources as resources
import fcntl

HERE = Path(__file__).resolve().parent

def within(root, name):
    path = (root / name).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("Invalid source path: " + str(name))
    return path

def prepare(entry, accelerator="auto"):
    root = Path(entry["root"]).resolve(strict=True)
    manifest = Path(entry["manifest"]).resolve(strict=True)
    language = entry["language"]
    if language not in ("fr", "en"):
        raise ValueError("Invalid language")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    route = data["route_id"]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,100}", route):
        raise ValueError("Unsafe route identifier")
    # Paris 05 remains on its independently controlled production path.
    if re.search(r"PAR(?:IS)?(?:-NOW)?-?0?5(?:-|$)|STOP04", route, re.I):
        raise ValueError("Protected pilot: use its existing approved workflow")
    report = v2.inspect(data, root, final=False)
    # Reject technical anomalies before a worker starts. Draft captions are not approval.
    if report["issues"] or report["warnings"]:
        raise ValueError("Preflight: " + "; ".join(report["issues"] + report["warnings"]))
    files = {manifest, HERE / "velvet_unified_pipeline.py", HERE / "velvet_gabarit_maitre.py",
             HERE / "velvet_v3_ledger.py", HERE / "velvet_v3_performance.py", HERE / "velvet_v3_resources.py", Path(__file__).resolve()}
    for _, shot in v2.entries(data):
        files.add(within(root, shot["source"]))
        audio = shot.get("audio", {})
        if audio.get("mode") == "voice":
            files.add(within(root, audio["path"]))
    spec = {"route": route, "stage": "private_qa_v2_adapter", "language": language,
            "engine_version": "v3-batch-alpha-2", "accelerator": accelerator, "root": str(root), "manifest": str(manifest),
            "inputs": [artifact(p) for p in sorted(files)]}
    return spec

def check_video(path):
    q = v2.probe(path)
    streams = {s["codec_type"]: s for s in q["streams"]}
    v = streams.get("video", {})
    if (v.get("width"), v.get("height")) != (1920, 1080) or "audio" not in streams:
        raise ValueError("Invalid video/audio format")
    if float(q["format"]["duration"]) <= 0:
        raise ValueError("Empty video")
    v2.run(["ffmpeg", "-v", "error", "-xerror", "-i", path, "-f", "null", "-"])

def run_job(spec, db, work, plan_workers):
    ledger = Ledger(db)
    start = time.monotonic()
    token = None
    jid = None
    try:
        jid = ledger.enqueue(spec)
        claim = ledger.claim(jid)
        if claim["status"] != "CLAIMED":
            return {"job": jid, "route": spec["route"], "language": spec["language"],
                    "status": claim["status"], "elapsed_seconds": round(time.monotonic()-start, 3)}
        token = claim["token"]
        # Each attempt has its own output directory; the plan cache is locked and content-addressed.
        dest = work / jid / token
        dest.mkdir(parents=True, exist_ok=False)
        cmd = [sys.executable, str(HERE/"velvet_unified_pipeline.py"), "render",
               "--manifest", spec["manifest"], "--root", spec["root"], "--out", str(dest),
               "--cache", str(work/"verified_plan_cache"), "--language", spec["language"],
               "--workers", str(plan_workers)]
        with (dest/"worker.log").open("wb") as log:
            subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, check=True,
                           env=dict(os.environ, VELVET_V3_PRIVATE_QA="1", VELVET_ACCELERATOR=spec["accelerator"]))
        receipt_path = dest/"render_receipt.json"
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        if receipt.get("status") != "PRIVATE_QA_NOT_RELEASE" or receipt.get("route_id") != spec["route"]:
            raise ValueError("Unexpected renderer receipt")
        video = Path(receipt["video"]).resolve(strict=True)
        if not video.is_relative_to(dest) or video.suffix != ".mp4":
            raise ValueError("Unexpected output path")
        check_video(video)
        ledger.complete(jid, token, [video, receipt_path, dest/"quality_report.json"])
        return {"job": jid, "route": spec["route"], "language": spec["language"],
                "status": "PRIVATE_QA_DONE", "encoder": receipt.get("encoder"),
                "cache_hits": receipt.get("cache_hits"), "assembly_stats": receipt.get("assembly_stats"), "elapsed_seconds": round(time.monotonic()-start, 3)}
    except Exception as exc:
        if token:
            ledger.fail(jid, token, str(exc))
        return {"job": jid, "route": spec["route"], "language": spec["language"],
                "status": "FAILED", "reason": str(exc), "elapsed_seconds": round(time.monotonic()-start, 3)}
    finally:
        ledger.close()

def run_batch(entries, work, db, workers, plan_workers, accelerator="auto", max_workers=8):
    start = time.monotonic()
    results, specs = [], {}
    for entry in entries:
        try:
            spec = prepare(entry, accelerator)
            specs[digest(spec)] = spec
        except Exception as exc:
            results.append({"manifest": entry.get("manifest"), "language": entry.get("language"),
                            "status": "PREFLIGHT_BLOCKED", "reason": str(exc)})
    resource_report = None
    if workers is None and specs:
        # Reuse verified finished work before calibration, independent of the
        # current machine's selected backend. Never change an existing job's
        # backend merely to bypass a failure or an in-flight claim.
        state = Ledger(db)
        try:
            known = {j["id"]:j["status"] for j in state.status()}
            pending = {}
            for key,spec in specs.items():
                modes = ("cpu","gpu","auto") if accelerator=="auto" else (accelerator,)
                previous = [(dict(spec,accelerator=m),known.get(digest(dict(spec,accelerator=m)))) for m in modes]
                done = next((p for p,status in previous if status=="DONE"),None)
                if done:
                    jid=digest(done)
                    claim=state.claim(jid)
                    results.append({"job":jid,"route":spec["route"],"language":spec["language"],"status":claim["status"]})
                    continue
                existing = next(((p,status) for p,status in previous if status in ("RUNNING","FAILED","BLOCKED")),None)
                if existing:
                    p,status=existing
                    results.append({"job":digest(p),"route":spec["route"],"language":spec["language"],"status":status,
                                    "reason":"Existing job retained; explicit recovery required if failed or blocked"})
                    continue
                pending[key]=spec
            specs=pending
        finally:
            state.close()
    if workers is None and specs:
        # Auto mode limits each route worker to one plan encoder.
        job_ram = max(resources.estimated_job_ram(json.loads(Path(s["manifest"]).read_text(encoding="utf-8"))) for s in specs.values())
        resource_report = resources.calibrate(work, accelerator, max_workers, job_ram)
        selected = resource_report["selected"]
        if not selected:
            results.extend({"route": s["route"], "language": s["language"],
                            "status": "RESOURCE_BLOCKED", "reason": "No viable calibrated configuration"} for s in specs.values())
        else:
            # Accelerator is part of the immutable job fingerprint. No implicit retry.
            configured = [dict(s, accelerator=selected["mode"]) for s in specs.values()]
            batch_results, waves = resources.adaptive_batches(configured, work, selected["mode"],
                selected["workers"], job_ram, lambda s: run_job(s, db, work, 1))
            results.extend(batch_results)
            resource_report["waves"] = waves
    elif specs:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(run_job, s, db, work, plan_workers) for s in specs.values()]
            for f in as_completed(futures):
                results.append(f.result())
    # Only count route pairs with distinct FR/EN entries and successful private QA.
    pairs = {}
    for r in results:
        if r["status"] in ("PRIVATE_QA_DONE", "REUSED"):
            pairs.setdefault(r["route"], set()).add(r["language"])
    return {"status": "PRIVATE_QA_BATCH_NOT_RELEASE",
            "elapsed_seconds": round(time.monotonic()-start, 3),
            "bilingual_private_qa_pairs": sum(x == {"fr", "en"} for x in pairs.values()),
            "resource_governor": resource_report,
            "results": results}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--batch", type=Path, required=True)
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--workers", default="auto", help="auto (default) or explicit 1-8 for controlled tests")
    p.add_argument("--max-workers", type=int, default=8, choices=range(1,9))
    p.add_argument("--plan-workers", type=int, default=1)
    p.add_argument("--accelerator", choices=["auto","cpu","gpu"], default="auto")
    a = p.parse_args()
    try: workers = None if a.workers == "auto" else int(a.workers)
    except ValueError: p.error("--workers must be auto or 1-8")
    if (workers is not None and not 1 <= workers <= 8) or not 1 <= a.plan_workers <= 4:
        p.error("Resource limits: 1-8 jobs and 1-4 plan workers")
    if workers is None and a.plan_workers != 1:
        p.error("Auto mode requires one plan worker per route")
    work = a.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    entries = json.loads(a.batch.read_text(encoding="utf-8"))["routes"]
    db = work/"production.sqlite"
    init = Ledger(db); init.close()
    # One local batch controller per persistent work directory.
    with (work/".batch-controller.lock").open("a") as lock:
        try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError: p.error("Another batch is active in this directory")
        if workers is not None:
            inventory=resources.inventory(work)
            if workers*a.plan_workers > max(1,inventory.cpu):
                p.error("Requested workers exceed detected CPU allocation")
        result = run_batch(entries, work, db, workers, a.plan_workers, a.accelerator, a.max_workers)
    print(canonical(result))
    return 2 if any(r["status"] not in ("PRIVATE_QA_DONE", "REUSED") for r in result["results"]) else 0

if __name__ == "__main__":
    raise SystemExit(main())

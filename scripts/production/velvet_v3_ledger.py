#!/usr/bin/env python3
"""V3 local production ledger prototype. No media upload, publication or automatic approvals.
Use a PRIVATE persistent local disk for the database; SQLite is not a distributed job broker.
Run: python scripts/production/velvet_v3_ledger.py selftest
"""
import argparse
import hashlib
import json
import sqlite3
import tempfile
import time
import unittest
import uuid
from contextlib import contextmanager
from pathlib import Path

def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)

def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()

def artifact(path):
    p = Path(path).resolve(strict=True)
    if not p.is_file() or p.stat().st_size == 0:
        raise ValueError("Missing or empty artifact: " + str(p))
    before = p.stat()
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    after = p.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("Artifact changed while hashing")
    return {"path": str(p), "sha256": h.hexdigest(), "bytes": after.st_size}

def verified(records):
    try:
        return bool(records) and all(artifact(r["path"]) == r for r in records)
    except (OSError, ValueError, KeyError):
        return False

class Ledger:
    def __init__(self, path):
        p = Path(path).resolve()
        p.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(p, timeout=30, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS decisions (
          item TEXT NOT NULL, scope TEXT NOT NULL, fingerprint TEXT NOT NULL,
          payload TEXT NOT NULL, evidence TEXT NOT NULL, actor TEXT NOT NULL,
          created REAL NOT NULL, PRIMARY KEY(item,scope)
        );
        CREATE TABLE IF NOT EXISTS jobs (
          id TEXT PRIMARY KEY, spec TEXT NOT NULL, status TEXT NOT NULL,
          owner TEXT, attempt INTEGER NOT NULL DEFAULT 0, output TEXT,
          detail TEXT, updated REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS events (
          seq INTEGER PRIMARY KEY AUTOINCREMENT, subject TEXT NOT NULL,
          action TEXT NOT NULL, detail TEXT NOT NULL, created REAL NOT NULL
        );
        """)
    def close(self):
        self.db.close()
    @contextmanager
    def tx(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
    def event(self, subject, action, detail):
        self.db.execute("INSERT INTO events(subject,action,detail,created) VALUES(?,?,?,?)",
                        (subject, action, canonical(detail), time.time()))
    def lock(self, item, scope, fingerprint, payload, evidence, actor):
        # Evidence records a supplied decision; never infers clearance from a source URL.
        if not all(isinstance(x,str) and x.strip() for x in (item,scope,evidence,actor)):
            raise ValueError("Explicit decision scope, evidence and actor required")
        if len(fingerprint)!=64 or any(c not in "0123456789abcdef" for c in fingerprint):
            raise ValueError("Expected lowercase SHA256")
        value=(fingerprint,canonical(payload),evidence,actor)
        with self.tx():
            old=self.db.execute("SELECT fingerprint,payload,evidence,actor FROM decisions WHERE item=? AND scope=?",(item,scope)).fetchone()
            if old:
                if tuple(old)!=value:
                    raise ValueError("LOCK_CONFLICT: explicit reviewed migration required")
                return "ALREADY_LOCKED"
            self.db.execute("INSERT INTO decisions VALUES(?,?,?,?,?,?,?)",
                            (item,scope,*value,time.time()))
            self.event(item,"LOCK_RECORDED",{"scope":scope,"fingerprint":fingerprint})
            return "LOCK_RECORDED"
    def enqueue(self, spec):
        # Caller must supply the versioned engine/config and all input files, including media.
        for key in ("route","stage","engine_version","inputs"):
            if not spec.get(key): raise ValueError("Missing job field: "+key)
        if not isinstance(spec["inputs"],list) or not verified(spec["inputs"]):
            raise ValueError("Inputs must be physically verified")
        jid=digest(spec)
        with self.tx():
            cur=self.db.execute("INSERT OR IGNORE INTO jobs(id,spec,status,updated) VALUES(?,?,?,?)",
                                (jid,canonical(spec),"QUEUED",time.time()))
            if cur.rowcount:
                self.event(jid,"ENQUEUED",{})
        return jid
    def claim(self, jid):
        # No automatic time-based reclaim: a slow worker may still be alive.
        with self.tx():
            row=self.db.execute("SELECT * FROM jobs WHERE id=?",(jid,)).fetchone()
            if not row: raise KeyError(jid)
            if row["status"]=="DONE":
                if verified(json.loads(row["output"] or "[]")):
                    return {"status":"REUSED","outputs":json.loads(row["output"])}
                self.db.execute("UPDATE jobs SET status='BLOCKED',detail=?,updated=? WHERE id=?",
                                ("Output absent or changed",time.time(),jid))
                self.event(jid,"OUTPUT_MISMATCH",{})
                return {"status":"BLOCKED"}
            if row["status"]!="QUEUED": return {"status":row["status"]}
            if not verified(json.loads(row["spec"])["inputs"]):
                self.db.execute("UPDATE jobs SET status='BLOCKED',detail=?,updated=? WHERE id=?",
                                ("Input absent or changed",time.time(),jid))
                self.event(jid,"INPUT_MISMATCH",{})
                return {"status":"BLOCKED"}
            token=uuid.uuid4().hex
            self.db.execute("UPDATE jobs SET status='RUNNING',owner=?,attempt=attempt+1,updated=? WHERE id=?",
                            (token,time.time(),jid))
            self.event(jid,"CLAIMED",{})
            return {"status":"CLAIMED","token":token}
    def complete(self,jid,token,paths):
        outputs=[artifact(p) for p in paths]
        if not outputs: raise ValueError("Output evidence required")
        with self.tx():
            row=self.db.execute("SELECT * FROM jobs WHERE id=?",(jid,)).fetchone()
            if not row or row["status"]!="RUNNING" or row["owner"]!=token:
                raise ValueError("Worker token mismatch")
            if not verified(json.loads(row["spec"])["inputs"]):
                raise ValueError("Inputs changed during processing")
            if not verified(outputs): raise ValueError("Output changed during processing")
            self.db.execute("UPDATE jobs SET status='DONE',owner=NULL,output=?,updated=? WHERE id=?",
                            (canonical(outputs),time.time(),jid))
            self.event(jid,"OUTPUT_RECORDED",{"count":len(outputs)})
    def fail(self,jid,token,reason):
        with self.tx():
            cur=self.db.execute("UPDATE jobs SET status='FAILED',owner=NULL,detail=?,updated=? WHERE id=? AND status='RUNNING' AND owner=?",
                                (reason,time.time(),jid,token))
            if not cur.rowcount: raise ValueError("Worker token mismatch")
            self.event(jid,"FAILED",{"reason":reason})
    def recover(self,jid,reason,worker_confirmed_stopped=False):
        # Explicit recovery only, after verifying the process stopped. Never auto-regenerate.
        if not reason or not worker_confirmed_stopped: raise ValueError("Stopped worker confirmation required")
        with self.tx():
            cur=self.db.execute("UPDATE jobs SET status='QUEUED',owner=NULL,detail=?,updated=? WHERE id=? AND status IN ('RUNNING','FAILED','BLOCKED')",
                                (reason,time.time(),jid))
            if not cur.rowcount: raise ValueError("Job is not recoverable")
            self.event(jid,"RECOVERY_AUTHORIZED",{"reason":reason})
    def status(self):
        return [dict(r) for r in self.db.execute("SELECT id,status,attempt,detail,updated FROM jobs ORDER BY updated DESC")]

class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.p=Path(self.temp.name)
        self.source=self.p/"source"; self.source.write_text("original")
        self.output=self.p/"output"; self.output.write_text("render")
        self.l=Ledger(self.p/"state.sqlite")
        self.spec={"route":"test","stage":"private_qa","engine_version":"test-v1","inputs":[artifact(self.source)]}
    def tearDown(self):
        self.l.close(); self.temp.cleanup()
    def test_reuse_across_restart(self):
        j=self.l.enqueue(self.spec); t=self.l.claim(j)["token"]
        self.l.complete(j,t,[self.output])
        self.l.close(); self.l=Ledger(self.p/"state.sqlite")
        self.assertEqual(self.l.enqueue(self.spec),j)
        self.assertEqual(self.l.claim(j)["status"],"REUSED")
        self.assertEqual(self.l.status()[0]["attempt"],1)
    def test_lock_conflict(self):
        args=("asset","editorial",artifact(self.source)["sha256"],{"approved":True},"fixture approval","test")
        self.assertEqual(self.l.lock(*args),"LOCK_RECORDED")
        self.assertEqual(self.l.lock(*args),"ALREADY_LOCKED")
        with self.assertRaises(ValueError):
            self.l.lock(*args[:3],{"approved":False},*args[4:])
    def test_recovery_and_stale_token(self):
        j=self.l.enqueue(self.spec); t=self.l.claim(j)["token"]
        other=Ledger(self.p/"state.sqlite")
        try:
            self.assertEqual(other.claim(j)["status"],"RUNNING")
            with self.assertRaises(ValueError): other.recover(j,"interrupted")
            other.recover(j,"test worker stopped",True)
            new=other.claim(j)["token"]
            with self.assertRaises(ValueError): self.l.complete(j,t,[self.output])
            other.complete(j,new,[self.output])
        finally: other.close()
    def test_corrupt_output(self):
        j=self.l.enqueue(self.spec); t=self.l.claim(j)["token"]
        self.l.complete(j,t,[self.output]); self.output.write_text("changed")
        self.assertEqual(self.l.claim(j)["status"],"BLOCKED")
    def test_changed_source(self):
        j=self.l.enqueue(self.spec); self.source.write_text("changed")
        self.assertEqual(self.l.claim(j)["status"],"BLOCKED")
    def test_failure_isolated(self):
        j=self.l.enqueue(self.spec)
        k=self.l.enqueue(dict(self.spec,route="test2"))
        self.l.fail(j,self.l.claim(j)["token"],"test")
        self.assertEqual(self.l.claim(k)["status"],"CLAIMED")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("command",choices=["selftest","status","enqueue","claim","complete","fail","recover","lock"])
    p.add_argument("--db",type=Path)
    p.add_argument("--json",type=Path,help="Private JSON with arguments for enqueue or lock")
    p.add_argument("--job"); p.add_argument("--token"); p.add_argument("--reason")
    p.add_argument("--output",action="append",default=[])
    p.add_argument("--worker-confirmed-stopped",action="store_true")
    a=p.parse_args()
    if a.command=="selftest":
        return 0 if unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests)).wasSuccessful() else 1
    if not a.db: p.error("--db must specify private persistent storage")
    l=Ledger(a.db)
    try:
        if a.command=="status": result=l.status()
        elif a.command=="enqueue": result={"job":l.enqueue(json.loads(a.json.read_text()))}
        elif a.command=="lock": result={"status":l.lock(**json.loads(a.json.read_text()))}
        elif a.command=="claim": result=l.claim(a.job)
        elif a.command=="complete": l.complete(a.job,a.token,a.output); result={"status":"DONE"}
        elif a.command=="fail": l.fail(a.job,a.token,a.reason); result={"status":"FAILED"}
        else: l.recover(a.job,a.reason,a.worker_confirmed_stopped); result={"status":"QUEUED"}
        print(canonical(result))
    finally: l.close()
    return 0

if __name__=="__main__":
    raise SystemExit(main())

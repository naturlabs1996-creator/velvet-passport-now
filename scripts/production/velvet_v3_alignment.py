#!/usr/bin/env python3
"""Draft narration alignment from real audio + locked canonical text.
Never invent a timestamp or approve a script, subtitle, or visual.
Optional faster-whisper model must already be installed/cached locally.
"""
import argparse
import difflib
import json
import math
import re
import unicodedata
from pathlib import Path
from velvet_v3_ledger import artifact

def normalized(word):
    return "".join(c for c in unicodedata.normalize("NFKC",word).casefold() if c.isalnum())

def align(script, observed, min_prob=.65):
    canonical=[w for w in re.findall(r"\S+",script) if normalized(w)]
    heard=[w for w in observed if normalized(w["text"])]
    for w in heard:
        if not all(math.isfinite(float(w[k])) for k in ("start","end","probability")) or not 0<=w["start"]<w["end"] or not 0<=w["probability"]<=1:
            raise ValueError("Invalid ASR evidence")
    if any(b["start"]<a["start"] for a,b in zip(heard,heard[1:])):
        raise ValueError("Nonmonotonic ASR evidence")
    a=[normalized(w) for w in canonical];b=[normalized(w["text"]) for w in heard]
    match=difflib.SequenceMatcher(None,a,b,autojunk=False)
    cues=[];issues=[]
    for tag,i,j,k,l in match.get_opcodes():
        if tag!="equal":
            issues.append({"kind":tag,"script_range":[i,j],"observed_range":[k,l],
                           "expected":" ".join(canonical[i:j]),"heard":" ".join(w["text"] for w in heard[k:l]),
                           "observed_start":heard[k]["start"] if k<l else None,
                           "observed_end":heard[l-1]["end"] if k<l else None})
            continue
        for x,y in zip(range(i,j),range(k,l)):
            w=heard[y]
            if w["probability"]<min_prob:
                issues.append({"kind":"LOW_CONFIDENCE","script_range":[x,x+1],"observed_range":[y,y+1],
                               "expected":canonical[x],"heard":w["text"],"observed_start":w["start"],"observed_end":w["end"]})
                continue
            cues.append({"script_index":x,"observed_index":y,"text":canonical[x],"start":w["start"],
                         "end":w["end"],"asr_probability":w["probability"]})
    return {"status":"DRAFT_ALIGNMENT_NOT_APPROVED","script_words":len(canonical),"observed_words":len(heard),
            "matched_words":len(cues),"coverage":len(cues)/max(1,len(canonical)),
            "words":cues,"issues":issues,
            "limitation":"ASR sequence matching, not independently verified forced alignment. Review repetitions, pronunciation, names and all gaps."}

def plan_cues(alignment, anchors):
    """Explicit editorial word-index anchors; unresolved plans remain blocked."""
    indexed={w["script_index"]:w for w in alignment["words"]}
    plans=[]
    seen=set()
    for anchor in anchors:
        first,last=anchor["first_word"],anchor["last_word_exclusive"]
        ident=anchor["plan_id"]
        if ident in seen or not isinstance(first,int) or not isinstance(last,int) or not 0<=first<last<=alignment["script_words"]:
            raise ValueError("Invalid or repeated plan anchor")
        seen.add(ident)
        words=[indexed.get(i) for i in range(first,last)]
        contiguous=all(words) and all(b["observed_index"]==a["observed_index"]+1 for a,b in zip(words,words[1:]))
        if not contiguous:
            plans.append({"plan_id":ident,"status":"REVIEW_REQUIRED","start":None,"end":None})
        else:
            plans.append({"plan_id":ident,"status":"DRAFT_NOT_APPROVED","start":words[0]["start"],"end":words[-1]["end"]})
    return plans

def transcribe(audio, language, model_path, accelerator):
    from faster_whisper import WhisperModel
    devices=["cuda","cpu"] if accelerator=="auto" else ["cuda" if accelerator=="gpu" else "cpu"]
    failures=[]
    for device in devices:
        try:
            model=WhisperModel(str(model_path),device=device,compute_type="float16" if device=="cuda" else "int8",local_files_only=True)
            segments,_=model.transcribe(str(audio),language=language,word_timestamps=True,beam_size=3)
            words=[{"text":w.word,"start":float(w.start),"end":float(w.end),"probability":float(w.probability)}
                   for s in segments for w in (s.words or [])]
            if not words: raise ValueError("No measured words")
            return words,device,failures
        except Exception as exc:
            failures.append({"device":device,"error":str(exc)})
    raise RuntimeError("ASR failed: "+json.dumps(failures))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--audio",required=True,type=Path);p.add_argument("--audio-sha",required=True)
    p.add_argument("--script",required=True,type=Path);p.add_argument("--script-sha",required=True)
    p.add_argument("--language",required=True,choices=["fr","en"])
    p.add_argument("--model",required=True,type=Path,help="Local faster-whisper model directory")
    p.add_argument("--accelerator",choices=["auto","cpu","gpu"],default="auto")
    p.add_argument("--anchors",type=Path);p.add_argument("--out",required=True,type=Path)
    a=p.parse_args()
    audio,script=artifact(a.audio),artifact(a.script)
    if audio["sha256"]!=a.audio_sha or script["sha256"]!=a.script_sha:
        raise ValueError("Source hash mismatch")
    model_path=a.model.resolve(strict=True)
    if not model_path.is_dir():raise ValueError("Model directory required")
    words,device,failures=transcribe(a.audio,a.language,model_path,a.accelerator)
    text=a.script.read_text(encoding="utf-8")
    result=align(text,words)
    result.update({"language":a.language,"audio":audio,"script":script,"device":device,
                   "model":str(model_path),"fallback":failures})
    if a.anchors:
        anchor_record=artifact(a.anchors)
        anchors=json.loads(a.anchors.read_text(encoding="utf-8"))
        result["plans"]=plan_cues(result,anchors)
        if artifact(a.anchors)!=anchor_record:raise ValueError("Anchors changed")
        result["anchors"]=anchor_record
    if artifact(a.audio)!=audio or artifact(a.script)!=script:raise ValueError("Inputs changed during alignment")
    a.out.parent.mkdir(parents=True,exist_ok=True)
    with a.out.open("x",encoding="utf-8") as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:result[k] for k in ("status","coverage","matched_words","device")}))
    return 0

if __name__=="__main__":
    raise SystemExit(main())

"""V3 encoding and assembly primitives, opt-in private QA; Linux persistent disk.
No changes to source media or approval flags.
"""
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
import fcntl, hashlib, json, os, shutil, subprocess, tempfile

def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

@lru_cache(maxsize=1)
def encoder():
    mode=os.getenv("VELVET_ACCELERATOR","cpu")
    if mode not in ("cpu","auto","gpu"):
        raise ValueError("Unknown accelerator")
    if mode!="cpu":
        # Listing an encoder is not evidence of an available GPU. Actually encode.
        try:
            test=subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",
                "color=s=1920x1080:r=25:d=0.12","-pix_fmt","yuv420p",
                "-c:v","h264_nvenc","-preset","p4","-t","0.12","-f","null","-"],
                capture_output=True,timeout=20)
            if test.returncode==0:
                return "h264_nvenc"
        except (OSError,subprocess.TimeoutExpired):
            pass
        if mode=="gpu":
            raise RuntimeError("GPU requested but NVENC smoke test failed")
    return "libx264"

def video_args():
    if encoder()=="h264_nvenc":
        return ["-c:v","h264_nvenc","-preset","p4","-rc","vbr","-cq","23","-b:v","0"]
    return ["-c:v","libx264","-preset","veryfast","-crf","24","-threads","2"]

@lru_cache(maxsize=1)
def environment_key():
    return {"module_sha":sha(__file__),
            "ffmpeg":subprocess.check_output(["ffmpeg","-version"],text=True),
            "encoder":encoder()}

@contextmanager
def cache_lock(cache,key):
    cache.mkdir(parents=True,exist_ok=True)
    with (cache/(key+".lock")).open("a") as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        yield

def valid_cache(path):
    try:
        return path.is_file() and path.stat().st_size>0 and sha(path)==path.with_suffix(".sha256").read_text().strip()
    except OSError:
        return False

def publish_cache(src,dst):
    # Lock must be held by caller; partial files are never cache hits.
    fd,tmp=tempfile.mkstemp(dir=dst.parent,suffix=".mp4.tmp")
    os.close(fd)
    tmp=Path(tmp)
    marker=tmp.with_suffix(".sha256.tmp")
    try:
        shutil.copyfile(src,tmp)
        marker.write_text(sha(tmp))
        os.replace(tmp,dst)
        os.replace(marker,dst.with_suffix(".sha256"))
    finally:
        tmp.unlink(missing_ok=True)
        marker.unlink(missing_ok=True)

def assemble(items,clips,out,run,probe):
    """Single stream-copy concat for hard cuts; one encode per contiguous fade group.
    Never encode a growing prefix of the movie. Fail on incompatible time or streams.
    """
    if not clips or len(items)!=len(clips):
        raise ValueError("Plan/clip mismatch")
    durations=[float(i["duration"]) for i in items]
    fades=[]
    for i, item in enumerate(items):
        trans=item.get("transition_out") or {}
        fade=float(trans.get("seconds",0))
        if fade:
            if i==len(items)-1 or trans.get("type")!="crossfade" or fade>=min(durations[i],durations[i+1])-.1:
                raise ValueError("Invalid fade")
        fades.append(fade)
    for i in range(1,len(items)-1):
        if fades[i-1]+fades[i]>=durations[i]-.04:
            raise ValueError("Overlapping fades in a middle plan")
    expected=sum(durations)-sum(fades)
    stats={"stream_copy_groups":0,"fade_groups_encoded":0,"fade_input_seconds":0.0}
    out=Path(out)
    with tempfile.TemporaryDirectory(prefix="vpv3join_",dir=out.parent) as td:
        td=Path(td); groups=[]; i=0
        while i<len(clips):
            j=i
            while j<len(clips)-1 and fades[j]>0:
                j+=1
            if j==i:
                groups.append((Path(clips[i]).resolve(),durations[i]));i+=1;continue
            if j-i+1>24:
                raise ValueError("Fade group exceeds tested input limit (24)")
            args=["ffmpeg","-hide_banner","-loglevel","error","-y","-filter_complex_threads","1"]
            graph=[]
            for k in range(i,j+1):
                n=k-i;args+=["-i",str(Path(clips[k]).resolve())]
                d=durations[k]
                graph += [f"[{n}:v]format=yuv420p,setsar=1,trim=duration={d},setpts=PTS-STARTPTS,fps=25[v{n}]",
                          f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=duration={d},asetpts=N/SR/TB[a{n}]"]
            v,a="v0","a0";total=durations[i]
            for k in range(i+1,j+1):
                n=k-i;f=fades[k-1];offset=total-f
                graph += [f"[{v}][v{n}]xfade=transition=fade:duration={f}:offset={offset},format=yuv420p,fps=25[vx{n}]",
                          f"[{a}][a{n}]acrossfade=d={f}:c1=tri:c2=tri[ax{n}]"]
                v,a=f"vx{n}",f"ax{n}";total+=durations[k]-f
            dest=td/f"fade-{i:04}.mp4"
            run(args+["-filter_complex",";".join(graph),"-map",f"[{v}]","-map",f"[{a}]",
                      *video_args(),"-pix_fmt","yuv420p","-r","25","-c:a","aac","-b:a","160k",
                      "-ar","48000","-ac","2","-t",str(total),"-movflags","+faststart",dest])
            groups.append((dest,total))
            stats["fade_groups_encoded"]+=1
            stats["fade_input_seconds"]+=sum(durations[i:j+1])
            i=j+1
        if len(groups)==1:
            shutil.copyfile(groups[0][0],out)
        else:
            # Stage names locally to avoid concat quoting/path problems.
            playlist=td/"concat.txt"; lines=[]
            for k,(p,d) in enumerate(groups):
                name=f"part-{k:04}.mp4"
                os.symlink(p,td/name)
                lines += ["file '"+name+"'",f"duration {d:.9f}"]
            playlist.write_text("\n".join(lines)+"\n")
            run(["ffmpeg","-hide_banner","-loglevel","error","-y","-f","concat","-safe","0",
                 "-i",playlist,"-c","copy","-movflags","+faststart",out])
            stats["stream_copy_groups"]=len(groups)
    actual=float(probe(out)["format"]["duration"])
    if abs(actual-expected)>.25:
        raise RuntimeError(f"Combined duration mismatch: {actual} vs {expected}")
    return stats

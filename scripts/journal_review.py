"""Render Journal Reading reviews locally and bind approval to the reviewed MP4."""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import wave

import journal_mechanism as mechanism
from journal_long import SiteCard
from journal_short import TZ, key, read_job, render

ROOT = Path("journal-reading")
EXCLUDED = "10.1212/wnl.0000000000218888"
PLATFORMS = ("YouTube", "Instagram Reels", "Facebook", "Threads", "X")

ELEVENLABS_API = "https://api.elevenlabs.io/v1"
ELEVENLABS_MODEL = "eleven_v3"
ELEVENLABS_BUFFER = 200
DEFAULT_PRON_PATH = Path(r"D:\secondbrain\Skills\_shared\tts_pronunciation_zh.json")
EDGE_VOICE = "zh-TW-YunJheNeural"


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def get_env(name, *, check_registry=True):
    value = os.environ.get(name, "").strip()
    if value:
        return value
    if check_registry and os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Environment") as reg:
                reg_val, _ = winreg.QueryValueEx(reg, name)
                if isinstance(reg_val, str) and reg_val.strip():
                    return reg_val.strip()
        except OSError:
            pass
    return ""


def apply_pronunciation(text, engine, pron_path=None):
    path = pron_path or Path(get_env("JOURNAL_TTS_PRON_PATH") or DEFAULT_PRON_PATH)
    if not path.is_file():
        return text
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        entries = [
            e
            for e in doc.get("entries", [])
            if e.get("kind") == "sub"
            and ("all" in e.get("engines", []) or engine in e.get("engines", []))
            and e.get("src")
        ]
    except (OSError, ValueError, TypeError):
        return text
    subs = {e["src"]: e["say"] for e in entries}
    if not subs:
        return text
    pattern = re.compile("|".join(re.escape(s) for s in sorted(subs, key=len, reverse=True)))
    return pattern.sub(lambda m: subs[m.group(0)], text)


def voice_cache_key(engine, voice_id, model, speed, spoken_text):
    payload = {
        "engine": engine,
        "voice": voice_id,
        "model": model,
        "speed": f"{float(speed):.3f}",
        "say": spoken_text,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def _valid_cached_wav(path):
    if not path.is_file() or path.stat().st_size <= 1000:
        return False
    try:
        with wave.open(str(path)) as w:
            return (w.getnframes() / w.getframerate()) >= 0.4
    except (wave.Error, EOFError, ZeroDivisionError, OSError):
        return False


def _spoken_for_engine(text, engine):
    spoken = apply_pronunciation(text, engine)
    if engine == "edge-tts":
        return " ".join(spoken.splitlines()).strip()
    return spoken


def _api_json(url, key_value):
    req = urllib.request.Request(url, headers={"xi-api-key": key_value}, method="GET")
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _resolve_elevenlabs_voice(key_value, *, check_registry=True):
    preferred = get_env("ELEVENLABS_VOICE_NAME", check_registry=check_registry) or "大豪2"
    explicit_id = get_env("ELEVENLABS_VOICE_ID", check_registry=check_registry)
    if explicit_id:
        return explicit_id, preferred
    voices = _api_json(f"{ELEVENLABS_API}/voices", key_value).get("voices", [])
    for candidate in (preferred, "大豪2", "大豪"):
        match = next((v for v in voices if v.get("name") == candidate), None)
        if match and match.get("voice_id"):
            return match["voice_id"], match["name"]
    raise ValueError(f"ElevenLabs voice '{preferred}' not found")


def select_voice_engine(texts, *, fallback="edge-tts", cache_dir=None, check_registry=True):
    """Prefer ElevenLabs 大豪2 (eleven_v3); fall back to Edge-TTS (long-form) or SAPI (short preview)."""
    api_key = get_env("ELEVENLABS_API_KEY", check_registry=check_registry)
    if not api_key:
        if fallback == "sapi":
            print("[voice] ELEVENLABS_API_KEY missing; falling back to local SAPI (Microsoft Hanhan)")
            return ("sapi", "Microsoft Hanhan", "sapi:Microsoft Hanhan", None, "sapi", 1.0)
        print("[voice] ELEVENLABS_API_KEY missing; falling back to Edge-TTS (zh-TW-YunJheNeural)")
        return ("edge-tts", EDGE_VOICE, f"edge-tts:{EDGE_VOICE}", None, "edge-tts", 1.0)
    try:
        sub = _api_json(f"{ELEVENLABS_API}/user/subscription", api_key)
        if sub.get("status") != "active":
            raise ValueError(f"subscription status is {sub.get('status')}")
        if sub.get("can_extend_character_limit") is not False or sub.get("max_credit_limit_extension") != 0:
            raise ValueError("overage credit extension is not disabled")
        remaining = int(sub["character_limit"]) - int(sub["character_count"])
        voice_id, voice_name = _resolve_elevenlabs_voice(api_key, check_registry=check_registry)
        speed = float(get_env("ELEVENLABS_SPEED", check_registry=check_registry) or "1.1")
        needed = 0
        for t in texts:
            spoken = _spoken_for_engine(t, "elevenlabs")
            if cache_dir is not None:
                cpath = cache_dir / f"{voice_cache_key('elevenlabs', voice_id, ELEVENLABS_MODEL, speed, spoken)}.wav"
                if _valid_cached_wav(cpath):
                    continue
            needed += len(spoken)
        if needed > 0 and remaining < needed + ELEVENLABS_BUFFER:
            raise ValueError(f"remaining credits {remaining} < required {needed} + {ELEVENLABS_BUFFER} buffer")
        print(f"[voice] ElevenLabs {voice_name} ({ELEVENLABS_MODEL}), uncached ~{needed}, remaining {remaining}")
        return ("elevenlabs", voice_id, f"elevenlabs:{voice_name} ({ELEVENLABS_MODEL})", api_key, ELEVENLABS_MODEL, speed)
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, KeyError, ValueError, TypeError) as exc:
        if fallback == "sapi":
            print(f"[voice] ElevenLabs unavailable ({exc}); falling back to local SAPI (Microsoft Hanhan)")
            return ("sapi", "Microsoft Hanhan", "sapi:Microsoft Hanhan", None, "sapi", 1.0)
        print(f"[voice] ElevenLabs unavailable ({exc}); falling back to Edge-TTS ({EDGE_VOICE})")
        return ("edge-tts", EDGE_VOICE, f"edge-tts:{EDGE_VOICE}", None, "edge-tts", 1.0)


def _mp3_to_wav(mp3_path, wav_path):
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-i",
            str(mp3_path),
            "-ac",
            "1",
            "-ar",
            "44100",
            "-c:a",
            "pcm_s16le",
            str(wav_path),
        ],
        check=True,
    )


def _synthesize_elevenlabs(spoken, wav_path, voice_id, api_key, model, speed):
    payload = {
        "text": spoken,
        "model_id": model,
        "voice_settings": {
            "stability": 0.5,
            "similarity_boost": 0.75,
            "style": 0.0,
            "use_speaker_boost": True,
            "speed": speed,
        },
    }
    req = urllib.request.Request(
        f"{ELEVENLABS_API}/text-to-speech/{voice_id}?output_format=mp3_44100_128",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "xi-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        audio = resp.read()
    mp3_path = wav_path.with_suffix(".mp3")
    mp3_path.write_bytes(audio)
    try:
        _mp3_to_wav(mp3_path, wav_path)
    finally:
        mp3_path.unlink(missing_ok=True)


def _edge_python():
    if os.name == "nt":
        uv_py = Path(os.environ.get("APPDATA", "")) / "uv" / "tools" / "edge-tts" / "Scripts" / "python.exe"
        if uv_py.is_file():
            return str(uv_py)
    return sys.executable


def _synthesize_edge(spoken, wav_path):
    mp3_path = wav_path.with_suffix(".mp3")
    subprocess.run(
        [
            _edge_python(),
            "-m",
            "edge_tts",
            "--voice",
            EDGE_VOICE,
            "--text",
            spoken,
            "--write-media",
            str(mp3_path),
        ],
        check=True,
        timeout=60,
    )
    try:
        _mp3_to_wav(mp3_path, wav_path)
    finally:
        mp3_path.unlink(missing_ok=True)


def _synthesize_sapi(text, wav_path):
    source = wav_path.with_suffix(".txt")
    source.write_text(text, encoding="utf-8")
    try:
        subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-File",
                str(Path(__file__).with_name("journal_voice.ps1")),
                str(source),
                str(wav_path),
            ],
            check=True,
            timeout=90,
        )
    finally:
        source.unlink(missing_ok=True)


def _render_with_voice(folder, job, mp4, engine_info, *, cache_dir=None, pilot=False):
    engine, voice_id, _, api_key, model, speed = engine_info
    stats = {"cache_hits": 0, "cache_misses": 0}
    if cache_dir is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)

    def synth(text, wav_path):
        spoken = _spoken_for_engine(text, engine)
        cache_path = None
        if cache_dir is not None:
            ckey = voice_cache_key(engine, voice_id, model, speed, spoken)
            cache_path = cache_dir / f"{ckey}.wav"
            if _valid_cached_wav(cache_path):
                shutil.copyfile(cache_path, wav_path)
                stats["cache_hits"] += 1
                return
        stats["cache_misses"] += 1
        if engine == "elevenlabs":
            _synthesize_elevenlabs(spoken, wav_path, voice_id, api_key, model, speed)
        elif engine == "sapi":
            _synthesize_sapi(spoken, wav_path)
        else:
            _synthesize_edge(spoken, wav_path)
        if cache_path is not None and _valid_cached_wav(wav_path):
            tmp_cache = cache_path.with_suffix(".tmp.wav")
            shutil.copyfile(wav_path, tmp_cache)
            tmp_cache.replace(cache_path)

    qa = None
    if folder == "jobs":
        render(job, mp4, synthesize=synth)
    else:
        qa = mechanism.render(job, mp4, synth, review=pilot, pilot=pilot)
        if not qa["decoded"] or not qa["narrated"]:
            raise ValueError("long-form preview failed media QA")
    return stats, qa


def eligible(doi, job_key, site, *, root=ROOT):
    if doi.lower() == EXCLUDED or (root / "receipts" / f"{job_key}.json").exists():
        return False
    card = SiteCard(doi.lower())
    card.feed(site)
    return card.matches == 1 and not card.has_video


def pending_jobs(root=ROOT, site_path=Path("index.html")):
    today = dt.datetime.now(TZ).date()
    site = site_path.read_text(encoding="utf-8")
    for folder in ("jobs", "long-jobs"):
        for path in sorted((root / folder).glob("*.json")):
            try:
                job = json.loads(path.read_text(encoding="utf-8"))
                age = (today - dt.date.fromisoformat(job["date"])).days
                doi = job["doi"].lower()
                if not 0 <= age < 7 or path.stem != key(doi):
                    continue
                if not eligible(doi, path.stem, site, root=root):
                    continue
                other = "long-jobs" if folder == "jobs" else "jobs"
                if (root / other / path.name).exists():
                    raise ValueError("short and long queue collision")
                if folder == "jobs":
                    job = read_job(path)
                else:
                    mechanism.checked(job)
            except (KeyError, ValueError, TypeError, AttributeError) as error:
                print(f"{path.name}: skipped invalid review job ({error})")
                continue
            yield folder, path, job


def write_manifest(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def review(folder, path, job, private_dir):
    # New input or changed renderer gets a new immutable review directory.
    recipe = hashlib.sha256(path.read_bytes() + folder.encode("ascii"))
    for filename in ("journal_review.py", "journal_short.py", "journal_mechanism.py"):
        recipe.update(Path(__file__).with_name(filename).read_bytes())
    version = private_dir / path.stem / recipe.hexdigest()[:20]
    manifest = version / "review.json"
    if manifest.exists():
        return manifest, False
    version.parent.mkdir(parents=True, exist_ok=True)
    cache_dir = private_dir / "_voice_cache"
    fallback = "sapi" if folder == "jobs" else "edge-tts"
    texts = job["cards"] if folder == "jobs" else [c["text"] for s in job["scenes"] for c in s["cues"]]
    engine_info = select_voice_engine(texts, fallback=fallback, cache_dir=cache_dir)
    with tempfile.TemporaryDirectory(prefix="render-", dir=version.parent) as temporary:
        work = Path(temporary)
        mp4 = work / "preview.mp4"
        try:
            stats, _ = _render_with_voice(folder, job, mp4, engine_info, cache_dir=cache_dir, pilot=False)
        except Exception as exc:
            if engine_info[0] != "elevenlabs":
                raise
            mp4.unlink(missing_ok=True)
            if fallback == "sapi":
                print(f"[voice] ElevenLabs synthesis failed ({exc}); re-rendering whole video with SAPI (Microsoft Hanhan)")
                engine_info = ("sapi", "Microsoft Hanhan", "sapi:Microsoft Hanhan", None, "sapi", 1.0)
            else:
                print(f"[voice] ElevenLabs synthesis failed ({exc}); re-rendering whole video with Edge-TTS ({EDGE_VOICE})")
                engine_info = ("edge-tts", EDGE_VOICE, f"edge-tts:{EDGE_VOICE}", None, "edge-tts", 1.0)
            stats, _ = _render_with_voice(folder, job, mp4, engine_info, cache_dir=cache_dir, pilot=False)
        write_manifest(work / "review.json", {
            "doi": job["doi"],
            "title": job["title"],
            "kind": "short" if folder == "jobs" else "long",
            "voice": engine_info[2],
            "cache_hits": stats["cache_hits"],
            "cache_misses": stats["cache_misses"],
            "source_job_sha256": digest(path),
            "sha256": digest(mp4),
            "status": "awaiting_chen_confirmation",
            "platforms": {platform: None for platform in PLATFORMS},
        })
        # The scheduled task does not overlap. An exclusive directory rename
        # keeps a concurrent manual invocation from replacing a finished review.
        try:
            work.rename(version)
        except OSError:
            if not manifest.exists():
                raise
    return manifest, True


def review_pilot(path, job, private_dir, *, cache_dir=None):
    """Render a 60-90s representative pilot (opening + main chart + limitation) sharing sentence cache."""
    pilot_job = mechanism.select_pilot_job(job, review=True)
    recipe = hashlib.sha256(path.read_bytes() + b"pilot")
    for filename in ("journal_review.py", "journal_short.py", "journal_mechanism.py"):
        recipe.update(Path(__file__).with_name(filename).read_bytes())
    stem = key(job["doi"].lower())
    version = private_dir / stem / f"pilot-{recipe.hexdigest()[:16]}"
    manifest = version / "pilot_review.json"
    if manifest.exists():
        return manifest, False
    version.parent.mkdir(parents=True, exist_ok=True)
    cdir = cache_dir if cache_dir is not None else (private_dir / "_voice_cache")
    texts = [c["text"] for s in pilot_job["scenes"] for c in s["cues"]]
    engine_info = select_voice_engine(texts, cache_dir=cdir)
    with tempfile.TemporaryDirectory(prefix="pilot-", dir=version.parent) as temporary:
        work = Path(temporary)
        mp4 = work / "pilot.mp4"
        try:
            stats, qa = _render_with_voice("long-jobs", pilot_job, mp4, engine_info, cache_dir=cdir, pilot=True)
        except Exception as exc:
            if engine_info[0] != "elevenlabs":
                raise
            print(f"[voice] ElevenLabs pilot synthesis failed ({exc}); re-rendering with Edge-TTS ({EDGE_VOICE})")
            mp4.unlink(missing_ok=True)
            engine_info = ("edge-tts", EDGE_VOICE, f"edge-tts:{EDGE_VOICE}", None, "edge-tts", 1.0)
            stats, qa = _render_with_voice("long-jobs", pilot_job, mp4, engine_info, cache_dir=cdir, pilot=True)
        write_manifest(work / "pilot_review.json", {
            "doi": job["doi"],
            "title": job["title"],
            "kind": "long",
            "mode": "pilot",
            "voice": engine_info[2],
            "duration": qa["duration"],
            "cues": qa["cues"],
            "cache_hits": stats["cache_hits"],
            "cache_misses": stats["cache_misses"],
            "source_job_sha256": digest(path),
            "sha256": digest(mp4),
            "status": "awaiting_chen_pilot_confirmation",
        })
        try:
            work.rename(version)
        except OSError:
            if not manifest.exists():
                raise
    return manifest, True


def confirm(manifest, expected_hash):
    state = json.loads(manifest.read_text(encoding="utf-8"))
    if expected_hash != state["sha256"] or expected_hash != digest(manifest.with_name("preview.mp4")):
        raise ValueError("confirmation does not match the saved preview")
    doi = state["doi"]
    if not eligible(doi, key(doi), Path("index.html").read_text(encoding="utf-8")):
        raise ValueError("already released or missing a unique paper-reading card")
    folder = "jobs" if state["kind"] == "short" else "long-jobs"
    source = ROOT / folder / f"{key(doi)}.json"
    if not source.is_file() or digest(source) != state["source_job_sha256"]:
        raise ValueError("source job changed; a new preview must be reviewed")
    if state["status"] == "awaiting_chen_confirmation":
        state.update(status="chen_confirmed", confirmed_at=dt.datetime.now(TZ).isoformat())
        write_manifest(manifest, state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    render_parser = commands.add_parser("render")
    render_parser.add_argument("directory", type=Path)
    pilot_parser = commands.add_parser("pilot")
    pilot_parser.add_argument("directory", type=Path)
    pilot_parser.add_argument("--job", type=Path, help="Optional long-form job JSON path")
    commands.add_parser("list")
    confirm_parser = commands.add_parser("confirm")
    confirm_parser.add_argument("manifest", type=Path)
    confirm_parser.add_argument("sha256")
    args = parser.parse_args()
    if args.action == "confirm":
        confirm(args.manifest, args.sha256)
        return
    if args.action == "pilot":
        if args.job:
            job = json.loads(args.job.read_text(encoding="utf-8"))
            manifest, _ = review_pilot(args.job, job, args.directory)
            print(manifest)
            return
        for folder, path, job in pending_jobs():
            if folder == "long-jobs":
                manifest, created = review_pilot(path, job, args.directory)
                if created:
                    print(manifest)
        return
    for folder, path, job in pending_jobs():
        if args.action == "list":
            print(f"{folder}/{path.name}: eligible for private desktop review")
        else:
            manifest, created = review(folder, path, job, args.directory)
            if created:
                print(manifest)


if __name__ == "__main__":
    main()

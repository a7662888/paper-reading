"""Render Journal Reading reviews locally and bind approval to the reviewed MP4."""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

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


def select_voice_engine(texts, *, check_registry=True):
    """Prefer ElevenLabs 大豪2 (eleven_v3); fall back cleanly to Edge-TTS."""
    api_key = get_env("ELEVENLABS_API_KEY", check_registry=check_registry)
    if not api_key:
        print("[voice] ELEVENLABS_API_KEY missing; falling back to Edge-TTS (zh-TW-YunJheNeural)")
        return ("edge-tts", EDGE_VOICE, f"edge-tts:{EDGE_VOICE}", None)
    try:
        sub = _api_json(f"{ELEVENLABS_API}/user/subscription", api_key)
        if sub.get("status") != "active":
            raise ValueError(f"subscription status is {sub.get('status')}")
        if sub.get("can_extend_character_limit") is not False or sub.get("max_credit_limit_extension") != 0:
            raise ValueError("overage credit extension is not disabled")
        remaining = int(sub["character_limit"]) - int(sub["character_count"])
        needed = sum(len(apply_pronunciation(t, "elevenlabs")) for t in texts)
        if remaining < needed + ELEVENLABS_BUFFER:
            raise ValueError(f"remaining credits {remaining} < required {needed} + {ELEVENLABS_BUFFER} buffer")
        voice_id, voice_name = _resolve_elevenlabs_voice(api_key, check_registry=check_registry)
        print(f"[voice] ElevenLabs {voice_name} ({ELEVENLABS_MODEL}), need ~{needed}, remaining {remaining}")
        return ("elevenlabs", voice_id, f"elevenlabs:{voice_name} ({ELEVENLABS_MODEL})", api_key)
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, KeyError, ValueError, TypeError) as exc:
        print(f"[voice] ElevenLabs unavailable ({exc}); falling back to Edge-TTS ({EDGE_VOICE})")
        return ("edge-tts", EDGE_VOICE, f"edge-tts:{EDGE_VOICE}", None)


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


def _synthesize_elevenlabs(text, wav_path, voice_id, api_key):
    say = apply_pronunciation(text, "elevenlabs")
    speed = float(get_env("ELEVENLABS_SPEED") or "1.1")
    payload = {
        "text": say,
        "model_id": ELEVENLABS_MODEL,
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


def _synthesize_edge(text, wav_path):
    say = " ".join(apply_pronunciation(text, "edge").splitlines()).strip()
    mp3_path = wav_path.with_suffix(".mp3")
    subprocess.run(
        [
            _edge_python(),
            "-m",
            "edge_tts",
            "--voice",
            EDGE_VOICE,
            "--text",
            say,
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


def _render_with_voice(folder, job, mp4, engine_info):
    engine, voice_id, _, api_key = engine_info

    def synth(text, wav_path):
        if engine == "elevenlabs":
            _synthesize_elevenlabs(text, wav_path, voice_id, api_key)
        else:
            _synthesize_edge(text, wav_path)

    if folder == "jobs":
        render(job, mp4, synthesize=synth)
    else:
        qa = mechanism.render(job, mp4, synth)
        if not qa["decoded"] or not qa["narrated"]:
            raise ValueError("long-form preview failed media QA")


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
    texts = job["cards"] if folder == "jobs" else [c["text"] for s in job["scenes"] for c in s["cues"]]
    engine_info = select_voice_engine(texts)
    with tempfile.TemporaryDirectory(prefix="render-", dir=version.parent) as temporary:
        work = Path(temporary)
        mp4 = work / "preview.mp4"
        try:
            _render_with_voice(folder, job, mp4, engine_info)
        except Exception as exc:
            if engine_info[0] != "elevenlabs":
                raise
            print(f"[voice] ElevenLabs synthesis failed ({exc}); re-rendering whole video with Edge-TTS ({EDGE_VOICE})")
            mp4.unlink(missing_ok=True)
            engine_info = ("edge-tts", EDGE_VOICE, f"edge-tts:{EDGE_VOICE}", None)
            _render_with_voice(folder, job, mp4, engine_info)
        write_manifest(work / "review.json", {
            "doi": job["doi"],
            "title": job["title"],
            "kind": "short" if folder == "jobs" else "long",
            "voice": engine_info[2],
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
    commands.add_parser("list")
    confirm_parser = commands.add_parser("confirm")
    confirm_parser.add_argument("manifest", type=Path)
    confirm_parser.add_argument("sha256")
    args = parser.parse_args()
    if args.action == "confirm":
        confirm(args.manifest, args.sha256)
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

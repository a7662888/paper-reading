"""Render Journal Reading reviews locally and bind approval to the reviewed MP4."""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request

import journal_mechanism as mechanism
from journal_long import SiteCard
from journal_short import TZ, key, read_job, render

ROOT = Path("journal-reading")
EXCLUDED = "10.1212/wnl.0000000000218888"
PLATFORMS = ("YouTube", "Instagram Reels", "Facebook", "Threads", "X")

ELEVENLABS_API = "https://api.elevenlabs.io/v1"
ELEVENLABS_MODEL = "eleven_v3"
SHARED_SCRIPTS = Path(r"D:\secondbrain\Skills\_shared\scripts")
LOCAL_VOICE = "本機台灣國語（Microsoft Hanhan）"


class VoiceUnavailable(RuntimeError):
    """The cloud voice failed before a usable preview could be rendered."""


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def synthesize_local(text, path):
    source = path.with_suffix(".txt")
    source.write_text(text, encoding="utf-8")
    subprocess.run([
        "powershell.exe", "-NoProfile", "-NonInteractive", "-File",
        str(Path(__file__).with_name("journal_voice.ps1")), str(source), str(path),
    ], check=True, timeout=90)


def select_narrator(texts):
    """Return a narrator only after checking the full video's included budget."""
    try:
        sys.path.insert(0, str(SHARED_SCRIPTS))
        try:
            import tts_pron
            import video_budget
        finally:
            sys.path.pop(0)
        credential = video_budget.get_env("ELEVENLABS_API_KEY")
        pronunciation = tts_pron.load()
        spoken = {text: tts_pron.apply_text(text, "elevenlabs", pronunciation)[0] for text in texts}
        cost = video_budget.voice_points(
            [len(spoken[text]) for text in texts], ELEVENLABS_MODEL, credential
        )
        remaining = video_budget.require_voice(cost, credential)
    except (ImportError, OSError, KeyError, ValueError, TypeError, RuntimeError):
        print("[voice] ElevenLabs allowance unavailable or insufficient; using local Taiwan Mandarin.")
        return LOCAL_VOICE, synthesize_local

    print(f"[voice] ElevenLabs 大豪2 ({ELEVENLABS_MODEL}): budget {cost}, available {remaining}.")

    def narrate(text, path):
        _synthesize_elevenlabs(spoken[text], path, video_budget.DAHAO, credential)

    return "ElevenLabs 大豪2 (eleven_v3)", narrate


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
    payload = {
        "text": text,
        "model_id": ELEVENLABS_MODEL,
        "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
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
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=60) as resp:
            audio = resp.read()
    except (OSError, ValueError) as error:
        raise VoiceUnavailable("ElevenLabs request did not return usable audio") from error
    mp3_path = wav_path.with_suffix(".mp3")
    mp3_path.write_bytes(audio)
    try:
        _mp3_to_wav(mp3_path, wav_path)
    except subprocess.CalledProcessError as error:
        raise VoiceUnavailable("ElevenLabs audio could not be decoded") from error
    finally:
        mp3_path.unlink(missing_ok=True)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("unexpected redirect")


def _render_with_voice(folder, job, mp4, synthesize):
    if folder == "jobs":
        render(job, mp4, synthesize=synthesize)
    else:
        qa = mechanism.render(job, mp4, synthesize)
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
    # A narration policy change applies only to new sources. Keep any earlier
    # preview and its approval attached to the exact bytes already reviewed.
    source_hash = digest(path)
    kind = "short" if folder == "jobs" else "long"
    parent = private_dir / path.stem
    for existing in sorted(parent.glob("*/review.json")):
        saved = json.loads(existing.read_text(encoding="utf-8"))
        if (saved.get("doi"), saved.get("kind"), saved.get("source_job_sha256")) == (
            job["doi"], kind, source_hash
        ) and existing.with_name("preview.mp4").is_file():
            return existing, False

    version = parent / source_hash[:20]
    manifest = version / "review.json"
    parent.mkdir(parents=True, exist_ok=True)
    texts = job["cards"] if folder == "jobs" else [c["text"] for s in job["scenes"] for c in s["cues"]]
    voice, synthesize = select_narrator(texts)
    with tempfile.TemporaryDirectory(prefix="render-", dir=version.parent) as temporary:
        work = Path(temporary)
        mp4 = work / "preview.mp4"
        try:
            _render_with_voice(folder, job, mp4, synthesize)
        except VoiceUnavailable:
            print("[voice] ElevenLabs failed; restarting the whole preview with local Taiwan Mandarin.")
            voice = LOCAL_VOICE
            _render_with_voice(folder, job, mp4, synthesize_local)
        write_manifest(work / "review.json", {
            "doi": job["doi"],
            "title": job["title"],
            "kind": kind,
            "voice": voice,
            "source_job_sha256": source_hash,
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

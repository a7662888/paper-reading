"""Render Journal Reading reviews locally and bind approval to the reviewed MP4."""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

import journal_mechanism as mechanism
from journal_long import SiteCard
from journal_short import TZ, key, read_job, render

ROOT = Path("journal-reading")
EXCLUDED = "10.1212/wnl.0000000000218888"
PLATFORMS = ("YouTube", "Instagram Reels", "Facebook", "Threads", "X")


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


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


def synthesize(text, path):
    # UTF-8 input is passed as a file, without interpolating text into PowerShell.
    source = path.with_suffix(".txt")
    source.write_text(text, encoding="utf-8")
    subprocess.run([
        "powershell.exe", "-NoProfile", "-NonInteractive", "-File",
        str(Path(__file__).with_name("journal_voice.ps1")), str(source), str(path),
    ], check=True, timeout=90)


def write_manifest(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def review(folder, path, job, private_dir):
    # New input or changed renderer gets a new immutable review directory.
    recipe = hashlib.sha256(path.read_bytes() + folder.encode("ascii"))
    for filename in ("journal_review.py", "journal_short.py", "journal_mechanism.py", "journal_voice.ps1"):
        recipe.update(Path(__file__).with_name(filename).read_bytes())
    version = private_dir / path.stem / recipe.hexdigest()[:20]
    manifest = version / "review.json"
    if manifest.exists():
        return manifest, False
    version.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="render-", dir=version.parent) as temporary:
        work = Path(temporary)
        mp4 = work / "preview.mp4"
        if folder == "jobs":
            render(job, mp4, synthesize=synthesize)
        else:
            qa = mechanism.render(job, mp4, synthesize)
            if not qa["decoded"] or not qa["narrated"]:
                raise ValueError("long-form preview failed media QA")
        write_manifest(work / "review.json", {
            "doi": job["doi"],
            "title": job["title"],
            "kind": "short" if folder == "jobs" else "long",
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

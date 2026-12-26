"""Compile study-abroad dialogues and synthesize audio locally. --check needs only Python."""
import argparse
import csv
import hashlib
import json
from multiprocessing import get_context
import os
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
VOICES = {"": ("af_heart", "am_michael"), "UK": ("bf_emma", "bm_george")}
RATE = 0.95
FIELDS = "id area section section_title role prompt translation japanese english note situation variant alternative".split()


def spoken(text):
    return (text.replace(" ID", " I D").replace("302", "three oh two")
            .replace("PIN", "pin").replace("SIM", "sim")
            .replace("“", "").replace("”", ""))


def audio_path(key, voice, speech):
    digest = hashlib.sha256(f"kokoro-v1.0\n{voice}\n{RATE}\n{spoken(speech)}".encode()).hexdigest()[:12]
    return f"audio/{key}-{digest}.mp3"


def catalog(source=ROOT / "Sentences"):
    sections, seen, phrases = {}, set(), set()
    for path in sorted(source.glob("*.csv")):
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames != FIELDS:
                raise ValueError(f"{path.name}: expected {FIELDS}")
            for line, row in enumerate(reader, 2):
                loc = f"{path.name}:{line}"
                if None in row or not all(v and v.strip() for v in row.values()):
                    raise ValueError(f"{loc}: missing or extra field")
                row = {k: v.strip() for k, v in row.items()}
                key, title, area = row.pop("section"), row.pop("section_title"), row.pop("area")
                item_id = row["id"]
                if not re.fullmatch(r"S[0-9]{3}", item_id) or item_id in seen:
                    raise ValueError(f"{loc}: invalid or duplicate ID")
                seen.add(item_id)
                normalized = re.sub(r"[^a-z0-9]", "", row["english"].lower())
                if not normalized or normalized in phrases:
                    raise ValueError(f"{loc}: invalid or duplicate expression")
                phrases.add(normalized)
                group = sections.setdefault(key, dict(id=key, title=title, area=area, sentences=[]))
                if group["title"] != title or group["area"] != area:
                    raise ValueError(f"{loc}: conflicting section metadata")
                for suffix, (voice, partner) in VOICES.items():
                    row["audio" + suffix] = audio_path(item_id, voice, row["english"])
                    row["promptAudio" + suffix] = audio_path(item_id + "-q", partner, row["prompt"])
                    row["altAudio" + suffix] = audio_path(item_id + "-alt", voice, row["alternative"])
                group["sentences"].append(row)
    if not seen:
        raise ValueError("No study materials found")
    scripts = json.loads((source.parent / "Conversations.json").read_text(encoding="utf-8"))
    if scripts.keys() != sections.keys():
        raise ValueError("Provide a conversation for each section")
    for key, scene in scripts.items():
        sections[key]["scene"] = scene
        ids = [turn["id"] for turn in scene["turns"]]
        if len(ids) < 3 or len(set(ids)) != len(ids) or set(ids) - seen:
            raise ValueError(f"Invalid conversation: {key}")
        for turn in scene["turns"]:
            if "prompt" in turn:
                if not turn.get("translation") or not turn["prompt"].strip():
                    raise ValueError(f"Missing prompt or translation in {key}")
                for suffix, (_, partner) in VOICES.items():
                    turn["promptAudio" + suffix] = audio_path("D" + key + "-" + turn["id"], partner, turn["prompt"])
        for suffix, (_, partner) in VOICES.items():
            scene["audio" + suffix] = audio_path("D" + key + "-end", partner, scene["closing"])
    return dict(voices={"us": VOICES[""], "uk": VOICES["UK"]}, rate=RATE,
                sections=[sections[key] for key in sorted(sections)])


def clips(data):
    for section in data["sections"]:
        scene = section["scene"]
        for suffix, (_, partner) in VOICES.items():
            yield ROOT / scene["audio" + suffix], partner, scene["closing"]
            for turn in scene["turns"]:
                if "prompt" in turn:
                    yield ROOT / turn["promptAudio" + suffix], partner, turn["prompt"]
        for item in section["sentences"]:
            for suffix, (voice, partner) in VOICES.items():
                yield ROOT / item["audio" + suffix], voice, item["english"]
                yield ROOT / item["promptAudio" + suffix], partner, item["prompt"]
                yield ROOT / item["altAudio" + suffix], voice, item["alternative"]


def load_synth():
    global synth
    import onnxruntime as ort
    from kokoro_onnx import Kokoro
    ort.disable_telemetry_events()
    base = Path(os.getenv("KOKORO_DIR", Path.home() / ".local/share/kokoro-onnx"))
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    session = ort.InferenceSession(str(base / "kokoro-v1.0.onnx"), options,
                                   providers=["CPUExecutionProvider"])
    synth = Kokoro.from_session(session, str(base / "voices-v1.0.bin"))


synth = None


def generate(job):
    if synth is None:
        load_synth()
    path, voice, text = job
    language = "en-us" if voice.startswith("a") else "en-gb"
    samples, rate = synth.create(spoken(text), voice=voice, lang=language, speed=RATE)
    if not len(samples) or not (0.01 < abs(samples).max() < 10):
        raise ValueError(f"Invalid audio: {path.name}")
    samples *= 0.84 / abs(samples).max()
    temporary = path.with_suffix(".part")
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "f32le",
                        "-ar", str(rate), "-ac", "1", "-i", "pipe:0", "-codec:a", "libmp3lame",
                        "-b:a", "64k", "-f", "mp3", str(temporary)],
                       input=samples.astype("<f4").tobytes(), check=True, timeout=60)
        if temporary.stat().st_size <= 1024:
            raise ValueError(f"Empty recording: {path.name}")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    check = args.check
    data = catalog()
    path = ROOT / "data.json"
    content = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if check and (not path.is_file() or path.read_text(encoding="utf-8") != content):
        raise SystemExit("Rebuild data.json")
    missing = [(p, v, t) for p, v, t in clips(data) if not p.is_file() or p.stat().st_size <= 1024]
    if check and missing:
        raise SystemExit(f"{len(missing)} missing clips, first: {missing[0][0]}")
    if missing:
        if not shutil.which("ffmpeg"):
            raise SystemExit("Generating audio requires ffmpeg.")
        (ROOT / "audio").mkdir(exist_ok=True)
        with get_context("spawn").Pool(min(max(1, args.jobs), len(missing))) as pool:
            for n, _ in enumerate(pool.imap_unordered(generate, missing, 4), 1):
                if n % 100 == 0:
                    print(f"Generated {n}/{len(missing)}", flush=True)
    if not check:
        tmp = path.with_suffix(".part")
        tmp.write_text(content, encoding="utf-8")
        tmp.replace(path)
    count = sum(len(s["sentences"]) for s in data["sections"])
    print(f"OK: {len(data['sections'])} sections, {count} entries and {sum(1 for _ in clips(data))} clips")


if __name__ == "__main__":
    main()

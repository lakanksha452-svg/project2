"""
Kaggle worker: transcribe authorized YouTube videos.
Input dataset: /kaggle/input/<dataset-slug>/
Output: /kaggle/working/transcripts/
"""

from __future__ import annotations

import csv
import glob
import json
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path
from urllib.parse import urlparse

# Resolve the mounted Kaggle dataset by its request filename so both
# standard (/kaggle/input/<slug>/) and nested (/kaggle/input/datasets/<user>/<slug>/)
# Kaggle mount layouts work seamlessly.
INPUT_CANDIDATES = sorted(Path("/kaggle/input").rglob("requests.csv"))
INPUT_DIR = INPUT_CANDIDATES[0].parent if INPUT_CANDIDATES else Path("/kaggle/input/youtube-transcription-requests")
REQUESTS_FILE = INPUT_DIR / "requests.csv"
CONFIG_FILE = INPUT_DIR / "transcription-config.json"
COOKIES_INPUT_FILE = INPUT_DIR / "cookies.txt"
TEMP_COOKIES_FILE = Path(tempfile.gettempdir()) / "yt_cookies.txt"
WORKING = Path("/kaggle/working")
AUDIO_DIR = WORKING / "audio"
OUTPUT_DIR = WORKING / "transcripts"

def install_dependencies():
    print("Installing yt-dlp, faster-whisper, and compatible PyAV (<19)...", flush=True)
    # faster-whisper<=1.2.1 passes metadata_errors="ignore" to av.open(), which PyAV 19 removed.
    subprocess.check_call([
        sys.executable, "-m", "pip", "install",
        "--no-input", "--timeout", "30", "--retries", "2",
        "yt-dlp", "faster-whisper", "av>=11,<19"
    ])
    print("Dependencies installed.", flush=True)

def valid_youtube_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in {
        "youtube.com", "www.youtube.com", "m.youtube.com",
        "youtu.be", "www.youtube-nocookie.com"
    }

def safe_name(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._-")
    return value[:100] or "youtube_video"

def srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    hours, ms = divmod(ms, 3_600_000)
    minutes, ms = divmod(ms, 60_000)
    secs, ms = divmod(ms, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{ms:03}"

def vtt_time(seconds: float) -> str:
    return srt_time(seconds).replace(",", ".")

def load_model(model_name: str):
    from faster_whisper import WhisperModel
    import ctranslate2

    print(f"Loading Whisper model '{model_name}'...", flush=True)
    try:
        if ctranslate2.get_cuda_device_count() > 0:
            print("CUDA device detected; trying GPU transcription.", flush=True)
            return WhisperModel(model_name, device="cuda", compute_type="float16")
    except Exception as exc:
        print(f"GPU initialization unavailable; switching to CPU: {exc}", flush=True)

    print("Using CPU transcription (int8).", flush=True)
    return WhisperModel(model_name, device="cpu", compute_type="int8")

def prepare_cookies_file() -> Path | None:
    """Copy mounted cookies.txt to a temp path so yt-dlp has a writable copy outside /kaggle/working."""
    if not COOKIES_INPUT_FILE.exists():
        return None
    shutil.copyfile(COOKIES_INPUT_FILE, TEMP_COOKIES_FILE)
    try:
        TEMP_COOKIES_FILE.chmod(0o600)
    except OSError:
        pass
    print("Loaded YouTube authentication cookies for yt-dlp.", flush=True)
    return TEMP_COOKIES_FILE


def transcribe_one(model, url: str, index: int, cookie_path: Path | None = None):
    import yt_dlp

    if not valid_youtube_url(url):
        raise ValueError("URL host is not an allowed YouTube domain.")

    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": str(AUDIO_DIR / f"video_{index}.%(ext)s"),
        "noplaylist": True,
        "quiet": False,
        "no_warnings": False,
        "restrictfilenames": True,
        "socket_timeout": 30,
        "retries": 3,
        "fragment_retries": 3,
        "extractor_retries": 2,
    }
    if cookie_path and cookie_path.exists():
        ydl_opts["cookiefile"] = str(cookie_path)

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        print(f"Fetching video metadata: {url}", flush=True)
        meta = ydl.extract_info(url, download=False) or {}
        duration = meta.get("duration")
        if duration and duration > 4 * 60 * 60:
            raise ValueError("Video exceeds the configured four-hour limit.")

        print("Downloading audio...", flush=True)
        info = ydl.extract_info(url, download=True) or {}
        title = info.get("title") or meta.get("title") or f"video_{index}"
        video_id = info.get("id") or meta.get("id") or f"video_{index}"
        duration = info.get("duration") or duration
        candidates = glob.glob(str(AUDIO_DIR / f"video_{index}.*"))
        if not candidates:
            requested = info.get("requested_downloads") or []
            candidates = [x.get("filepath") for x in requested if x.get("filepath")]
        if not candidates:
            raise FileNotFoundError("Downloaded audio file was not found.")
        audio_path = Path(candidates[0])

    print(f"Transcribing audio: {audio_path.name}", flush=True)
    segments_iter, info = model.transcribe(
        str(audio_path),
        beam_size=5,
        vad_filter=True
    )

    segments = []
    text_lines = []
    for number, seg in enumerate(segments_iter, start=1):
        text = seg.text.strip()
        if not text:
            continue
        item = {
            "id": number,
            "start": round(float(seg.start), 3),
            "end": round(float(seg.end), 3),
            "text": text
        }
        segments.append(item)
        text_lines.append(text)
        if number % 25 == 0:
            print(f"  ...transcribed {number} segments (at {item['end']}s)", flush=True)

    stem = safe_name(f"{title}_{video_id}")
    txt_path = OUTPUT_DIR / f"{stem}.txt"
    srt_path = OUTPUT_DIR / f"{stem}.srt"
    vtt_path = OUTPUT_DIR / f"{stem}.vtt"
    json_path = OUTPUT_DIR / f"{stem}.json"

    txt_path.write_text("\n".join(text_lines), encoding="utf-8")

    with srt_path.open("w", encoding="utf-8") as f:
        for i, seg in enumerate(segments, start=1):
            f.write(
                f"{i}\n{srt_time(seg['start'])} --> {srt_time(seg['end'])}\n"
                f"{seg['text']}\n\n"
            )

    with vtt_path.open("w", encoding="utf-8") as f:
        f.write("WEBVTT\n\n")
        for seg in segments:
            f.write(
                f"{vtt_time(seg['start'])} --> {vtt_time(seg['end'])}\n"
                f"{seg['text']}\n\n"
            )

    payload = {
        "source_url": url,
        "video_id": video_id,
        "title": title,
        "language": info.language,
        "language_probability": info.language_probability,
        "duration_seconds": duration,
        "model": MODEL_NAME,
        "segments": segments,
        "transcript": "\n".join(text_lines)
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    audio_path.unlink(missing_ok=True)

    return {
        "url": url,
        "title": title,
        "video_id": video_id,
        "language": info.language,
        "status": "complete",
        "files": [txt_path.name, srt_path.name, vtt_path.name, json_path.name]
    }

def main():
    install_dependencies()

    print(f"Using input directory: {INPUT_DIR}", flush=True)
    if not REQUESTS_FILE.exists():
        raise FileNotFoundError(f"Missing input file: {REQUESTS_FILE}")

    config = json.loads(CONFIG_FILE.read_text(encoding="utf-8")) if CONFIG_FILE.exists() else {}
    global MODEL_NAME
    MODEL_NAME = config.get("model", "small")

    with REQUESTS_FILE.open(newline="", encoding="utf-8") as f:
        urls = [row["url"].strip() for row in csv.DictReader(f) if row.get("url", "").strip()]

    if not urls:
        raise ValueError("No URLs found in requests.csv.")
    if len(urls) > 20:
        raise ValueError("Maximum 20 URLs per run.")

    model = load_model(MODEL_NAME)
    cookie_path = prepare_cookies_file()
    results = []

    try:
        for index, url in enumerate(urls, start=1):
            print(f"\n[{index}/{len(urls)}] Processing: {url}", flush=True)
            try:
                result = transcribe_one(model, url, index, cookie_path)
                results.append(result)
                print(f"Completed: {result['title']}", flush=True)
            except Exception as exc:
                print(f"Failed: {url}\n{exc}", flush=True)
                results.append({
                    "url": url,
                    "status": "failed",
                    "error": str(exc)
                })
                traceback.print_exc()
    finally:
        TEMP_COOKIES_FILE.unlink(missing_ok=True)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "summary.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    failed = sum(1 for item in results if item["status"] != "complete")
    print(f"\nFinished: {len(results) - failed} successful, {failed} failed.")
    if failed == len(results):
        raise RuntimeError("All video transcriptions failed.")

if __name__ == "__main__":
    main()

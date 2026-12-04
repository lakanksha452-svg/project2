
"""
Kaggle worker: transcribe authorized YouTube videos.

Input: /kaggle/input/<dataset-slug>/
Output: /kaggle/working/transcripts/
"""

from __future__ import annotations

import csv
import json
import re
import shutil
import subprocess
import sys
import tempfile
import traceback

from pathlib import Path
from urllib.parse import urlparse


# ==========================================================
# 1. PATH CONFIGURATION
# ==========================================================

INPUT_CANDIDATES = sorted(
    Path("/kaggle/input").rglob("requests.csv")
)

INPUT_DIR = (
    INPUT_CANDIDATES[0].parent
    if INPUT_CANDIDATES
    else Path("/kaggle/input/youtube-transcription-requests")
)

REQUESTS_FILE = INPUT_DIR / "requests.csv"
CONFIG_FILE = INPUT_DIR / "transcription-config.json"
COOKIES_INPUT_FILE = INPUT_DIR / "cookies.txt"
# Direct audio input configuration
AUDIO_INPUT_DIR = INPUT_DIR / "audio"

SUPPORTED_AUDIO_FORMATS = {
    ".mp3",
    ".wav",
    ".m4a",
    ".flac",
    ".ogg",
    ".webm"
}

TEMP_COOKIES_FILE = (
    Path(tempfile.gettempdir()) / "yt_cookies.txt"
)

WORKING = Path("/kaggle/working")
AUDIO_DIR = WORKING / "audio"
OUTPUT_DIR = WORKING / "transcripts"

MODEL_NAME = "small"


# ==========================================================
# 2. INSTALL DEPENDENCIES
# ==========================================================

def install_dependencies():

    print("Installing required dependencies...", flush=True)

    subprocess.check_call([
        sys.executable,
        "-m",
        "pip",
        "install",
        "--no-input",
        "--timeout", "60",
        "--retries", "3",
        "yt-dlp[default]",
        "faster-whisper",
        "av>=11,<19"
    ])

    print("Dependencies installed successfully.", flush=True)

    # Check available JavaScript runtimes

    for runtime in ["deno", "node"]:

        runtime_path = shutil.which(runtime)

        if runtime_path:

            print(
                f"JavaScript runtime found: {runtime_path}",
                flush=True
            )

            subprocess.run(
                [runtime_path, "--version"],
                check=False
            )

        else:

            print(
                f"JavaScript runtime not found: {runtime}",
                flush=True
            )


# ==========================================================
# 3. JAVASCRIPT RUNTIME CONFIGURATION
# ==========================================================

def get_js_runtimes():

    deno_path = shutil.which("deno")
    node_path = shutil.which("node")

    if deno_path:

        print("Using Deno JavaScript runtime.", flush=True)

        return {
            "deno": {
                "path": deno_path
            }
        }

    if node_path:

        print("Using Node.js JavaScript runtime.", flush=True)

        return {
            "node": {
                "path": node_path
            }
        }

    print(
        "WARNING: No JavaScript runtime was found.",
        flush=True
    )

    return {}


# ==========================================================
# 4. VALIDATE YOUTUBE URL
# ==========================================================

def valid_youtube_url(url: str) -> bool:

    parsed = urlparse(url)

    host = (parsed.hostname or "").lower()

    return (
        parsed.scheme in {"http", "https"}
        and host in {
            "youtube.com",
            "www.youtube.com",
            "m.youtube.com",
            "youtu.be",
            "www.youtube-nocookie.com"
        }
    )


# ==========================================================
# 5. SAFE FILE NAME
# ==========================================================

def safe_name(value: str) -> str:

    value = re.sub(
        r"[^A-Za-z0-9._-]+",
        "_",
        value
    ).strip("._-")

    return value[:100] or "youtube_video"

def valid_audio_file(audio_path: Path) -> bool:

    return (
        audio_path.is_file()
        and audio_path.suffix.lower() in SUPPORTED_AUDIO_FORMATS
        and audio_path.stat().st_size > 0
    )
# ==========================================================
# 6. TIMESTAMP CONVERSION
# ==========================================================

def srt_time(seconds: float) -> str:

    ms = int(round(seconds * 1000))

    hours, ms = divmod(ms, 3_600_000)

    minutes, ms = divmod(ms, 60_000)

    secs, ms = divmod(ms, 1000)

    return (
        f"{hours:02}:{minutes:02}:"
        f"{secs:02},{ms:03}"
    )


def vtt_time(seconds: float) -> str:

    return srt_time(seconds).replace(",", ".")


# ==========================================================
# 7. LOAD WHISPER MODEL
# ==========================================================

def load_model(model_name: str):

    from faster_whisper import WhisperModel
    import ctranslate2

    print(
        f"Loading Whisper model: {model_name}",
        flush=True
    )

    try:

        if ctranslate2.get_cuda_device_count() > 0:

            print(
                "CUDA detected. Using GPU transcription.",
                flush=True
            )

            return WhisperModel(
                model_name,
                device="cuda",
                compute_type="float16"
            )

    except Exception as exc:

        print(
            f"GPU unavailable: {exc}",
            flush=True
        )

        print(
            "Switching to CPU.",
            flush=True
        )

    print(
        "Using CPU transcription with int8.",
        flush=True
    )

    return WhisperModel(
        model_name,
        device="cpu",
        compute_type="int8"
    )


# ==========================================================
# 8. OPTIONAL AUTHENTICATION FILE
# ==========================================================

def prepare_cookies_file() -> Path | None:

    if not COOKIES_INPUT_FILE.exists():

        print(
            "No cookies.txt found. "
            "Continuing without authentication.",
            flush=True
        )

        return None

    shutil.copyfile(
        COOKIES_INPUT_FILE,
        TEMP_COOKIES_FILE
    )

    try:

        TEMP_COOKIES_FILE.chmod(0o600)

    except OSError:

        pass

    print(
        "Optional authentication file loaded.",
        flush=True
    )

    return TEMP_COOKIES_FILE


def youtube_download_error_message(
    exc: Exception,
    cookie_path: Path | None
) -> str | None:

    message = str(exc)
    lowered = message.lower()

    if "private video" in lowered:

        if cookie_path:

            return (
                "YouTube denied access to this private video. "
                "Confirm the cookies belong to an account that has "
                "permission to view it and are in Netscape cookies.txt format."
            )

        return (
            "This is a private YouTube video. Add a valid cookies.txt "
            "from an account that has permission to view it as the "
            "YT_COOKIES_B64 GitHub Actions secret."
        )

    if "confirm" in lowered and "bot" in lowered:

        return (
            "YouTube rejected the request with a bot verification "
            "challenge. Use an authorized audio source if the request "
            "remains blocked."
        )

    return None


# ==========================================================
# 9. TRANSCRIBE ONE VIDEO
# ==========================================================


def transcribe_one(
    model,
    url: str,
    index: int,
    cookie_path: Path | None = None,
    local_audio_path: Path | None = None
):

    import yt_dlp

    if local_audio_path is None:
        if not valid_youtube_url(url):
            raise ValueError(
                "URL is not a supported YouTube URL."
            )
    else:
        if not valid_audio_file(local_audio_path):
            raise ValueError(
                "Invalid or unsupported audio file."
            )

    AUDIO_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    # Remove incomplete files from previous attempts.

    if local_audio_path is None:
        for old_file in AUDIO_DIR.glob(f"video_{index}.*"):
            if old_file.is_file():
                old_file.unlink(missing_ok=True)

    # ------------------------------------------------------
    # yt-dlp configuration
    # ------------------------------------------------------

    ydl_opts = {

        "format": "bestaudio/best",

        "outtmpl": str(
            AUDIO_DIR / f"video_{index}.%(ext)s"
        ),

        "noplaylist": True,

        "quiet": False,

        "no_warnings": False,

        "restrictfilenames": True,

        "socket_timeout": 30,

        "retries": 3,

        "fragment_retries": 3,

        "extractor_retries": 2

    }

    # Configure available JavaScript runtime.

    js_runtimes = get_js_runtimes()

    if js_runtimes:

        ydl_opts["js_runtimes"] = js_runtimes

    # Optional authentication support.

    if cookie_path and cookie_path.exists():

        ydl_opts["cookiefile"] = str(cookie_path)

    audio_path = None

    try:

        # --------------------------------------------------
        # Fetch video metadata and download audio
        # --------------------------------------------------

        if local_audio_path is not None:
            audio_path = local_audio_path
            title = audio_path.stem
            video_id = f"audio_{index}"
            probe = subprocess.run(
                [
                    "ffprobe",
                    "-v", "error",
                    "-select_streams", "a:0",
                    "-show_entries", "stream=codec_type:format=duration",
                    "-of", "json",
                    str(audio_path)
                ],
                capture_output=True,
                text=True,
                check=True,
                timeout=60
            )

            metadata = json.loads(probe.stdout)

            if not metadata.get("streams"):
                raise ValueError("No audio stream found.")

            duration = float(metadata["format"]["duration"])

            if not 0 < duration <= 4 * 60 * 60:
                raise ValueError(
                    "Invalid duration or audio exceeds the four-hour limit."
                )

            print(
                f"Audio duration: {duration:.2f} seconds",
                flush=True
            )

            print(
                "Using direct audio file.",
                flush=True
            )
        else:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:

                print(
                    f"Fetching video metadata: {url}",
                    flush=True
                )

                try:

                    meta = ydl.extract_info(
                        url,
                        download=False
                    ) or {}

                except yt_dlp.utils.DownloadError as exc:

                    friendly_message = youtube_download_error_message(
                        exc,
                        cookie_path
                    )

                    if friendly_message:
                        raise RuntimeError(
                            friendly_message
                        ) from exc

                    raise

                duration = meta.get("duration")

                # Maximum supported duration: 4 hours.

                if duration and duration > 4 * 60 * 60:

                    raise ValueError(
                        "Video exceeds the four-hour limit."
                    )

                print(
                    "Downloading audio...",
                    flush=True
                )

                try:

                    video_info = ydl.extract_info(
                        url,
                        download=True
                    ) or {}

                except yt_dlp.utils.DownloadError as exc:

                    friendly_message = youtube_download_error_message(
                        exc,
                        cookie_path
                    )

                    if friendly_message:
                        raise RuntimeError(
                            friendly_message
                        ) from exc

                    raise

                title = (
                    video_info.get("title")
                    or meta.get("title")
                    or f"video_{index}"
                )

                video_id = (
                    video_info.get("id")
                    or meta.get("id")
                    or f"video_{index}"
                )

                duration = (
                    video_info.get("duration")
                    or duration
                )

                # Find the downloaded audio file.

                candidates = []

                for item in video_info.get(
                    "requested_downloads", []
                ) or []:

                    filepath = item.get("filepath")

                    if filepath:

                        candidate = Path(filepath)

                        if candidate.is_file():

                            candidates.append(candidate)

                if not candidates:

                    candidates = [

                        path

                        for path in AUDIO_DIR.glob(
                            f"video_{index}.*"
                        )

                        if path.is_file()

                        and path.suffix not in {
                            ".part",
                            ".ytdl",
                            ".tmp"
                        }

                    ]

                if not candidates:

                    raise FileNotFoundError(
                        "Downloaded audio file was not found."
                    )

                audio_path = candidates[0]

                if audio_path.stat().st_size == 0:

                    raise ValueError(
                        "Downloaded audio file is empty."
                    )

        print(
            f"Audio ready: {audio_path.name}",
            flush=True
        )

        # --------------------------------------------------
        # Whisper transcription
        # --------------------------------------------------

        print(
            f"Transcribing: {audio_path.name}",
            flush=True
        )

        segments_iter, transcription_info = model.transcribe(

            str(audio_path),

            beam_size=5,

            vad_filter=True

        )

        segments = []

        text_lines = []

        for number, seg in enumerate(
            segments_iter,
            start=1
        ):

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

                print(
                    f"Transcribed {number} segments "
                    f"at {item['end']} seconds.",
                    flush=True
                )

        # --------------------------------------------------
        # Output file paths
        # --------------------------------------------------

        stem = safe_name(
            f"{title}_{video_id}"
        )

        txt_path = OUTPUT_DIR / f"{stem}.txt"

        srt_path = OUTPUT_DIR / f"{stem}.srt"

        vtt_path = OUTPUT_DIR / f"{stem}.vtt"

        json_path = OUTPUT_DIR / f"{stem}.json"

        # --------------------------------------------------
        # Generate TXT output
        # --------------------------------------------------

        txt_path.write_text(

            "\n".join(text_lines),

            encoding="utf-8"

        )

        # --------------------------------------------------
        # Generate SRT subtitles
        # --------------------------------------------------

        with srt_path.open(
            "w",
            encoding="utf-8"
        ) as f:

            for i, seg in enumerate(
                segments,
                start=1
            ):

                f.write(

                    f"{i}\n"

                    f"{srt_time(seg['start'])} --> "

                    f"{srt_time(seg['end'])}\n"

                    f"{seg['text']}\n\n"

                )

        # --------------------------------------------------
        # Generate VTT subtitles
        # --------------------------------------------------

        with vtt_path.open(
            "w",
            encoding="utf-8"
        ) as f:

            f.write("WEBVTT\n\n")

            for seg in segments:

                f.write(

                    f"{vtt_time(seg['start'])} --> "

                    f"{vtt_time(seg['end'])}\n"

                    f"{seg['text']}\n\n"

                )

        # --------------------------------------------------
        # Generate JSON output
        # --------------------------------------------------

        payload = {

            "source_url": url,

            "video_id": video_id,

            "title": title,

            "language": transcription_info.language,

            "language_probability": (
                transcription_info.language_probability
            ),

            "duration_seconds": duration,

            "model": MODEL_NAME,

            "segments": segments,

            "transcript": "\n".join(text_lines)

        }

        json_path.write_text(

            json.dumps(
                payload,
                ensure_ascii=False,
                indent=2
            ),

            encoding="utf-8"

        )

        print(
            "All transcript files generated.",
            flush=True
        )

        return {

            "url": url,

            "title": title,

            "video_id": video_id,

            "language": transcription_info.language,

            "status": "complete",

            "files": [

                txt_path.name,

                srt_path.name,

                vtt_path.name,

                json_path.name

            ]

        }

    finally:

        # Remove downloaded audio and partial files.

        if local_audio_path is None:
            for path in AUDIO_DIR.glob(f"video_{index}.*"):
                if path.is_file():
                    path.unlink(missing_ok=True)


# ==========================================================
# 10. MAIN FUNCTION
# ==========================================================


def main():

    global MODEL_NAME

    print("Starting transcription worker...", flush=True)

    install_dependencies()

    print(f"Using input directory: {INPUT_DIR}", flush=True)

    # Read configuration
    config = (
        json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        if CONFIG_FILE.exists()
        else {}
    )

    MODEL_NAME = config.get("model", "small")

    allowed_models = {
        "base", "small", "medium", "large-v3"
    }

    if MODEL_NAME not in allowed_models:
        raise ValueError(
            f"Unsupported Whisper model: {MODEL_NAME}"
        )

    # Read YouTube URLs
    urls = []

    if REQUESTS_FILE.exists():
        with REQUESTS_FILE.open(
            newline="",
            encoding="utf-8"
        ) as f:
            urls = [
                row["url"].strip()
                for row in csv.DictReader(f)
                if row.get("url", "").strip()
            ]

    # Detect direct audio files
    audio_files = []

    if AUDIO_INPUT_DIR.exists():
        audio_files = sorted(
            path
            for path in AUDIO_INPUT_DIR.iterdir()
            if valid_audio_file(path)
        )

    # Validate total inputs
    total = len(urls) + len(audio_files)

    if total == 0:
        raise ValueError(
            "No YouTube URLs or supported audio files found."
        )

    if total > 20:
        raise ValueError(
            "Maximum 20 inputs are allowed per run."
        )

    print(f"YouTube URLs: {len(urls)}")
    print(f"Direct audio files: {len(audio_files)}")
    print(f"Total inputs: {total}")
    print(f"Selected model: {MODEL_NAME}")

    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    model = load_model(MODEL_NAME)

    results = []

    # Combine both input types
    jobs = [
        (url, None) for url in urls
    ] + [
        ("", audio) for audio in audio_files
    ]

    try:

        cookie_path = (
            prepare_cookies_file()
            if urls
            else None
        )

        for index, (url, audio) in enumerate(
            jobs, start=1
        ):

            source = audio.name if audio else url

            print(
                f"[{index}/{total}] Processing: {source}",
                flush=True
            )

            try:

                result = transcribe_one(
                    model=model,
                    url=url,
                    index=index,
                    cookie_path=cookie_path if audio is None else None,
                    local_audio_path=audio
                )

                result["input_type"] = (
                    "audio" if audio else "youtube"
                )

                results.append(result)

                print(
                    f"Completed: {result['title']}",
                    flush=True
                )

            except Exception as exc:

                results.append({
                    "url": url,
                    "source": source,
                    "status": "failed",
                    "error": str(exc)
                })

                traceback.print_exc()

    finally:

        TEMP_COOKIES_FILE.unlink(missing_ok=True)

    # Generate summary
    summary_path = OUTPUT_DIR / "summary.json"

    summary_path.write_text(
        json.dumps(
            results,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    failed = sum(
        1 for item in results
        if item["status"] != "complete"
    )

    successful = len(results) - failed

    print("=" * 50)
    print("TRANSCRIPTION SUMMARY")
    print("=" * 50)
    print(f"Total inputs: {total}")
    print(f"Successful: {successful}")
    print(f"Failed: {failed}")
    print(f"Output directory: {OUTPUT_DIR}")
    print("=" * 50)

    if failed == len(results):
        raise RuntimeError(
            "All transcriptions failed. Check summary.json."
        )


if __name__ == "__main__":

    main()

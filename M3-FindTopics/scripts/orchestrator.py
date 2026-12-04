from __future__ import annotations

import base64
import binascii
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "_work"
DATASET_DIR = WORK / "request_dataset"
ARTIFACTS = ROOT / "artifacts"
KAGGLE_DIR = ROOT / "kaggle"

def run(
    command: list[str],
    *,
    check: bool = True,
    capture: bool = False,
    env: dict[str, str] | None = None,
    timeout: int = 300,
) -> subprocess.CompletedProcess[str]:
    """Run a CLI command with a timeout and optional output capture."""
    print("+", " ".join(command), flush=True)
    try:
        result = subprocess.run(
            command,
            text=True,
            env=env,
            timeout=timeout,
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.STDOUT if capture else None,
        )
    except subprocess.TimeoutExpired as exc:
        output = exc.output if isinstance(exc.output, str) else ""
        if check:
            raise RuntimeError(f"Command timed out after {timeout}s: {' '.join(command)}") from exc
        return subprocess.CompletedProcess(command, returncode=124, stdout=output)

    if capture and result.stdout:
        print(result.stdout, flush=True)
    if check and result.returncode != 0:
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(command)}")
    return result

def clean_slug(value: str, default: str) -> str:
    value = (value or default).strip().lower()
    value = re.sub(r"[^a-z0-9-]+", "-", value).strip("-")
    return value or default


def resolve_accelerator(raw_value: str) -> str:
    """Normalize KAGGLE_ACCELERATOR env var to 'cpu' or 'gpu'."""
    value = (raw_value or "cpu").strip().lower()
    if value in {"cpu", "none", "false", "0"}:
        return "cpu"
    if value in {"gpu", "t4", "nvidiateslat4", "true", "1"}:
        return "gpu"
    raise SystemExit(
        f"Unsupported KAGGLE_ACCELERATOR: {raw_value!r}. Use 'cpu' or 'gpu'."
    )


def resolve_cookies_text(yt_cookies_b64: str, yt_cookies: str) -> str | None:
    """Resolve optional Netscape cookies.txt content from YT_COOKIES_B64 or YT_COOKIES."""
    if yt_cookies_b64:
        compact = re.sub(r"\s+", "", yt_cookies_b64)
        try:
            text = base64.b64decode(compact, validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError) as exc:
            raise SystemExit(
                "Invalid YT_COOKIES_B64 secret: expected valid base64-encoded UTF-8 cookies.txt."
            ) from exc
    elif yt_cookies:
        text = yt_cookies
    else:
        return None

    normalized = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return None
    return f"{normalized}\n"


def build_kaggle_env(username: str, key: str, token: str) -> dict[str, str]:
    """Build subprocess env and auto-promote KGAT_ tokens placed in KAGGLE_KEY."""
    # Modern Kaggle access tokens start with KGAT_ and require KAGGLE_API_TOKEN,
    # not legacy KAGGLE_KEY / ~/.kaggle/kaggle.json Basic Auth.
    if key.startswith("KGAT_"):
        if not token:
            token = key
        key = ""

    env = os.environ.copy()
    env["KAGGLE_USERNAME"] = username
    os.environ["KAGGLE_USERNAME"] = username
    if token:
        env["KAGGLE_API_TOKEN"] = token
        os.environ["KAGGLE_API_TOKEN"] = token
    else:
        env.pop("KAGGLE_API_TOKEN", None)
        os.environ.pop("KAGGLE_API_TOKEN", None)
    if key:
        env["KAGGLE_KEY"] = key
        os.environ["KAGGLE_KEY"] = key
        kaggle_dir = Path.home() / ".kaggle"
        kaggle_dir.mkdir(parents=True, exist_ok=True)
        kaggle_json = kaggle_dir / "kaggle.json"
        kaggle_json.write_text(
            json.dumps({"username": username, "key": key}),
            encoding="utf-8",
        )
        try:
            os.chmod(kaggle_json, 0o600)
        except OSError:
            pass
    else:
        env.pop("KAGGLE_KEY", None)
        os.environ.pop("KAGGLE_KEY", None)
    return env


def dump_kaggle_output(kernel_ref: str, env: dict[str, str]) -> None:
    """Fetch Kaggle kernel logs and output files for debugging."""
    run(["kaggle", "kernels", "logs", kernel_ref], check=False, capture=True, env=env, timeout=120)
    output_dir = ARTIFACTS / "kaggle-output"
    output_dir.mkdir(parents=True, exist_ok=True)
    run(
        ["kaggle", "kernels", "output", kernel_ref, "-p", str(output_dir)],
        check=False,
        capture=True,
        env=env,
        timeout=180,
    )

def main():
    global WORK, DATASET_DIR, ARTIFACTS

    if os.environ.get("AUDIO_INPUT_PATH", "").strip():
        WORK = ROOT / "private_test" / "orchestrator_work"
        DATASET_DIR = WORK / "request_dataset"
        ARTIFACTS = ROOT / "private_test" / "orchestrator_output"

    username = os.environ.get("KAGGLE_USERNAME", "").strip()
    key = os.environ.get("KAGGLE_KEY", "").strip()
    token = os.environ.get("KAGGLE_API_TOKEN", "").strip()

    prepare_only = (
        os.environ.get("PREPARE_ONLY", "0") == "1"
    )

    if not prepare_only and (
        not username or (not key and not token)
    ):
        raise SystemExit(
            "Missing Kaggle credentials. Add KAGGLE_USERNAME and KAGGLE_KEY "
            "(or KAGGLE_API_TOKEN) to GitHub repository Actions secrets."
        )

    raw_urls = os.environ.get("YOUTUBE_URLS", "")
    urls = [line.strip() for line in raw_urls.splitlines() if line.strip()]
    raw_audio = os.environ.get(
        "AUDIO_INPUT_PATH", ""
    ).strip()

    audio_files = []

    supported_formats = {
        ".mp3", ".wav", ".m4a",
        ".flac", ".ogg", ".webm"
    }

    if raw_audio:

        audio_path = Path(raw_audio).resolve()

        if audio_path.is_file():
            audio_files = [audio_path]

        elif audio_path.is_dir():
            audio_files = sorted(
                p for p in audio_path.iterdir()
                if p.is_file()
                and p.suffix.lower() in supported_formats
            )

        else:
            raise SystemExit("Audio input path not found.")

        if not audio_files:
            raise SystemExit("No audio files found.")

        for audio in audio_files:
            if (
                audio.suffix.lower() not in supported_formats
                or audio.stat().st_size == 0
            ):
                raise SystemExit("Invalid audio input file.")

    if urls and audio_files:
        raise SystemExit(
            "Use either YouTube URLs or direct audio files."
        )

    total = len(urls) + len(audio_files)

    if total == 0:
        raise SystemExit("No input supplied.")

    if total > 20:
        raise SystemExit("Maximum 20 inputs allowed.")

    audio_mode = bool(audio_files)

    print(f"YouTube URLs: {len(urls)}")
    print(f"Direct audio files: {len(audio_files)}")

    model = os.environ.get("WHISPER_MODEL", "small").strip()
    allowed_models = {"base", "small", "medium", "large-v3"}
    if model not in allowed_models:
        raise SystemExit(f"Unsupported model: {model}")

    accelerator = resolve_accelerator(os.environ.get("KAGGLE_ACCELERATOR", "cpu"))
    use_gpu = accelerator == "gpu"

    # Basic host validation. The Kaggle worker performs the same check.
    from urllib.parse import urlparse
    for url in urls:
        host = (urlparse(url).hostname or "").lower()
        if host not in {"youtube.com", "www.youtube.com", "m.youtube.com",
                        "youtu.be", "www.youtube-nocookie.com"}:
            raise SystemExit(f"Not a supported YouTube URL: {url}")

    dataset_slug = clean_slug(
        os.environ.get("KAGGLE_DATASET_SLUG", "youtube-transcription-requests"),
        "youtube-transcription-requests"
    )
    kernel_slug = clean_slug(
        os.environ.get("KAGGLE_KERNEL_SLUG", "youtube-transcriber"),
        "youtube-transcriber"
    )
    if audio_mode:
        dataset_slug = "private-audio-transcription-requests"
        kernel_slug = "private-audio-transcriber"

        if not prepare_only:
            raise SystemExit(
                "Cloud audio upload is disabled pending privacy verification."
            )

    if prepare_only and not username:
        username = "local-test"

    dataset_ref = f"{username}/{dataset_slug}"
    kernel_ref = f"{username}/{kernel_slug}"

    # Protect source audio from directory cleanup.
    if audio_mode:
        cleanup_dirs = [
            WORK.resolve(),
            ARTIFACTS.resolve()
        ]

        for audio in audio_files:
            source = audio.resolve()

            for directory in cleanup_dirs:
                if source.is_relative_to(directory):
                    raise SystemExit(
                        "Audio input cannot be inside "
                        "a temporary working or output directory."
                    )

    shutil.rmtree(WORK, ignore_errors=True)
    shutil.rmtree(ARTIFACTS, ignore_errors=True)
    DATASET_DIR.mkdir(parents=True, exist_ok=True)
    ARTIFACTS.mkdir(parents=True, exist_ok=True)

    with (DATASET_DIR / "requests.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["url"])
        writer.writeheader()
        for url in urls:
            writer.writerow({"url": url})

    (DATASET_DIR / "transcription-config.json").write_text(
        json.dumps({"model": model, "language": "auto"}, indent=2),
        encoding="utf-8"
    )

    if audio_mode:

        audio_dir = DATASET_DIR / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)

        for index, audio in enumerate(audio_files, start=1):

            target = audio_dir / (
                f"audio_{index}{audio.suffix.lower()}"
            )

            shutil.copy2(audio, target)

        print("Audio dataset prepared successfully.")

    cookies_text = None

    if not audio_mode and not prepare_only:
        cookies_text = resolve_cookies_text(
            os.environ.get("YT_COOKIES_B64", "").strip(),
            os.environ.get("YT_COOKIES", "").strip(),
        )
    cookies_file = DATASET_DIR / "cookies.txt"
    if cookies_text:
        cookies_file.write_text(cookies_text, encoding="utf-8")
        print("Included YouTube cookies.txt in private Kaggle request dataset.", flush=True)

    dataset_metadata = {
        "title": "YouTube Transcription Requests",
        "id": dataset_ref,
        "licenses": [{"name": "other"}],
        "keywords": ["transcription", "requests"],
        "is_private": True
    }
    (DATASET_DIR / "dataset-metadata.json").write_text(
        json.dumps(dataset_metadata, indent=2), encoding="utf-8"
    )

    # Kaggle CLI 2.x supports KAGGLE_API_TOKEN (KGAT_...) and legacy KAGGLE_USERNAME + KAGGLE_KEY.
    if prepare_only:

        print("Local dataset preparation completed.")
        print(f"Dataset directory: {DATASET_DIR}")
        print("No files uploaded to Kaggle.")

        return

    env = build_kaggle_env(username, key, token)
    run(["kaggle", "--version"], env=env, timeout=60)

    try:
        # Determine whether the private request dataset already exists.
        search = run(
            ["kaggle", "datasets", "list", "-m", "-s", dataset_slug, "--csv"],
            check=False,
            capture=True,
            env=env,
            timeout=120,
        )
        exists = False
        if search.returncode == 0 and search.stdout:
            for row in csv.DictReader(search.stdout.splitlines()):
                ref = row.get("ref") or row.get("Ref") or ""
                if ref.lower() == dataset_ref.lower():
                    exists = True
                    break

        if exists:
            run(
                [
                    "kaggle", "datasets", "version", "-p", str(DATASET_DIR),
                    "-m", f"Requests for GitHub run {os.environ.get('GITHUB_RUN_ID', 'manual')}",
                    "--dir-mode", "zip",
                ],
                env=env,
                timeout=300,
            )
        else:
            create = run(
                ["kaggle", "datasets", "create", "-p", str(DATASET_DIR), "--dir-mode", "zip"],
                check=False,
                capture=True,
                env=env,
                timeout=300,
            )
            if create.returncode != 0:
                # A concurrent/previous creation may have completed between list and create.
                run(
                    [
                        "kaggle", "datasets", "version", "-p", str(DATASET_DIR),
                        "-m", "Update transcription request list",
                        "--dir-mode", "zip",
                    ],
                    env=env,
                    timeout=300,
                )
    finally:
        cookies_file.unlink(missing_ok=True)

    # Give Kaggle backend a few seconds to index the new dataset version before pushing kernel.
    print("Waiting 10s for Kaggle dataset indexing...", flush=True)
    time.sleep(10)

    # Write kernel metadata with the user's actual Kaggle username and dataset reference.
    metadata = {
        "id": kernel_ref,
        "title": "YouTube Transcriber",
        "code_file": "kernel.py",
        "language": "python",
        "kernel_type": "script",
        "is_private": True,
        "enable_gpu": use_gpu,
        "enable_internet": True,
        "dataset_sources": [dataset_ref],
        "competition_sources": [],
        "kernel_sources": [],
        "model_sources": [],
    }
    if use_gpu:
        metadata["machine_shape"] = "NvidiaTeslaT4"

    (KAGGLE_DIR / "kernel-metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )

    # Push and run. When GPU is selected, Kaggle controls actual T4 availability.
    push_cmd = [
        "kaggle", "kernels", "push", "-p", str(KAGGLE_DIR),
        "--timeout", "3600",
    ]
    if use_gpu:
        push_cmd.extend(["--accelerator", "NvidiaTeslaT4"])
    print(f"Pushing Kaggle kernel (accelerator={accelerator})...", flush=True)
    run(push_cmd, env=env, timeout=300)

    queue_deadline = time.time() + 20 * 60
    deadline = time.time() + 75 * 60
    consecutive_errors = 0
    final_status = ""

    while time.time() < deadline:
        status = run(
            ["kaggle", "kernels", "status", kernel_ref],
            check=False,
            capture=True,
            env=env,
            timeout=60,
        )
        output = (status.stdout or "").strip()
        upper = output.upper()
        print(f"Current Kaggle status: {output}", flush=True)

        if status.returncode != 0:
            consecutive_errors += 1
            if consecutive_errors >= 5:
                raise RuntimeError(f"kaggle kernels status failed 5 times: {output}")
        else:
            consecutive_errors = 0

        if "COMPLETE" in upper:
            final_status = "complete"
            break
        if any(word in upper for word in ("ERROR", "CANCEL", "FAILED")):
            final_status = "failed"
            break
        if "QUEUED" in upper and time.time() > queue_deadline:
            dump_kaggle_output(kernel_ref, env)
            raise RuntimeError(
                "Kaggle kernel remained QUEUED for >20 minutes. "
                "Check Kaggle Active Events for stuck sessions or quota, "
                "or re-run with accelerator='cpu'."
            )
        time.sleep(30)

    if not final_status:
        dump_kaggle_output(kernel_ref, env)
        raise RuntimeError("Timed out waiting for the Kaggle kernel (75 minutes).")

    if final_status == "failed":
        dump_kaggle_output(kernel_ref, env)
        raise RuntimeError("Kaggle kernel failed or was cancelled. Check uploaded logs/output artifact.")

    output_dir = ARTIFACTS / "kaggle-output"
    output_dir.mkdir(parents=True, exist_ok=True)
    run(["kaggle", "kernels", "output", kernel_ref, "-p", str(output_dir)], env=env, timeout=300)

    # Keep a compact run manifest with no credentials.
    (ARTIFACTS / "run-info.json").write_text(
        json.dumps({
            "kernel": kernel_ref,
            "dataset": dataset_ref,
            "model": model,
            "accelerator": accelerator,
            "url_count": len(urls),
            "audio_count": len(audio_files),
            "status": "complete"
        }, indent=2),
        encoding="utf-8"
    )
    print(f"Completed. Results downloaded to: {output_dir}", flush=True)

if __name__ == "__main__":
    main()

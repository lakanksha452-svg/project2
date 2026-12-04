
from pathlib import Path
import subprocess
import shutil
import json
import time
import uuid
import re

ROOT = Path(__file__).resolve().parents[1]

USERNAME = "akankshalokhande22"

RUN_ID = uuid.uuid4().hex[:10]

DATASET_SLUG = f"synthetic-audio-test-{RUN_ID}"
KERNEL_SLUG = f"synthetic-audio-auto-{RUN_ID}"

DATASET_REF = f"{USERNAME}/{DATASET_SLUG}"
KERNEL_REF = f"{USERNAME}/{KERNEL_SLUG}"

WORK = ROOT / "private_test" / "cloud_automation" / RUN_ID
DATASET_DIR = WORK / "dataset"
KERNEL_DIR = WORK / "kernel"
OUTPUT_DIR = WORK / "output"

TEST_TEXT = (
    "This is an automated synthetic audio test. "
    "The Faster Whisper transcription pipeline "
    "is running successfully on Kaggle. "
    "No private information is included."
)


def run(command, cwd=None, timeout=300):

    print("\nRunning:", " ".join(command), flush=True)

    result = subprocess.run(
        command,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout
    )

    print(result.stdout)

    if result.returncode != 0:
        print(result.stderr)
        raise RuntimeError("Command failed.")

    return result.stdout


def prepare_directories():

    DATASET_DIR.mkdir(parents=True)
    KERNEL_DIR.mkdir(parents=True)
    OUTPUT_DIR.mkdir(parents=True)

    print("Working directories created.")


def generate_audio():

    audio_dir = DATASET_DIR / "audio"
    audio_dir.mkdir()

    audio_path = audio_dir / "audio_1.wav"

    safe_path = str(audio_path).replace("'", "''")
    safe_text = TEST_TEXT.replace("'", "''")

    ps_script = f"""
    $ErrorActionPreference = 'Stop'
    Add-Type -AssemblyName System.Speech

    $speech = New-Object System.Speech.Synthesis.SpeechSynthesizer

    try {{
        $speech.SetOutputToWaveFile('{safe_path}')
        $speech.Speak('{safe_text}')
    }}
    finally {{
        $speech.Dispose()
    }}
    """

    run([
        "powershell.exe",
        "-NoProfile",
        "-Command",
        ps_script
    ])

    if not audio_path.is_file():
        raise RuntimeError("Synthetic audio not generated.")

    if audio_path.stat().st_size <= 44:
        raise RuntimeError("Synthetic audio is empty.")

    print("Synthetic audio generated successfully.")


def prepare_dataset():

    (DATASET_DIR / "requests.csv").write_text(
        "url\n",
        encoding="utf-8"
    )

    config = {
        "model": "base",
        "language": "auto"
    }

    (DATASET_DIR / "transcription-config.json").write_text(
        json.dumps(config, indent=2),
        encoding="utf-8"
    )

    metadata = {
        "title": f"Synthetic Audio Test {RUN_ID}",
        "id": DATASET_REF,
        "licenses": [{"name": "other"}],
        "is_private": True
    }

    (DATASET_DIR / "dataset-metadata.json").write_text(
        json.dumps(metadata, indent=2),
        encoding="utf-8"
    )

    print("Private dataset prepared.")


def upload_dataset():

    run(
        [
            "kaggle", "datasets", "create",
            "-p", ".",
            "--dir-mode", "zip"
        ],
        cwd=DATASET_DIR,
        timeout=600
    )

    print("Dataset upload submitted.")


def wait_for_dataset():

    for attempt in range(30):

        status = run([
            "kaggle", "datasets", "status",
            DATASET_REF
        ]).strip().lower()

        if status == "ready":
            print("Dataset is ready.")
            return

        if "error" in status or "failed" in status:
            raise RuntimeError("Dataset creation failed.")

        time.sleep(10)

    raise TimeoutError("Dataset readiness timeout.")


def prepare_kernel():

    shutil.copy2(
        ROOT / "kaggle" / "kernel.py",
        KERNEL_DIR / "kernel.py"
    )

    metadata = {
        "id": KERNEL_REF,
        "title": f"Synthetic Audio Auto {RUN_ID}",
        "code_file": "kernel.py",
        "language": "python",
        "kernel_type": "script",
        "is_private": True,
        "enable_gpu": False,
        "enable_internet": True,
        "dataset_sources": [DATASET_REF],
        "competition_sources": [],
        "kernel_sources": [],
        "model_sources": []
    }

    (KERNEL_DIR / "kernel-metadata.json").write_text(
        json.dumps(metadata, indent=2),
        encoding="utf-8"
    )

    print("Private CPU kernel prepared.")


def execute_kernel():

    run(
        [
            "kaggle", "kernels", "push",
            "-p", ".",
            "--timeout", "3600"
        ],
        cwd=KERNEL_DIR,
        timeout=300
    )

    print("Kernel execution submitted.")


def monitor_kernel():

    deadline = time.monotonic() + 4500
    errors = 0

    while time.monotonic() < deadline:

        try:
            output = run([
                "kaggle", "kernels", "status",
                KERNEL_REF
            ], timeout=60)

        except (RuntimeError, subprocess.TimeoutExpired):
            errors += 1

            if errors >= 5:
                raise RuntimeError(
                    "Status check failed five times."
                )

            time.sleep(30)
            continue

        errors = 0

        match = re.search(
            r"KernelWorkerStatus\.(\w+)",
            output,
            re.IGNORECASE
        )

        status = (
            match.group(1).upper()
            if match else output.strip().upper()
        )

        if status == "COMPLETE":
            print("Cloud transcription completed.")
            return

        if status in {
            "ERROR", "FAILED", "CANCELLED", "CANCELED"
        }:
            raise RuntimeError("Cloud execution failed.")

        time.sleep(30)

    raise TimeoutError("Kernel execution timeout.")


def download_results():

    for attempt in range(1, 4):

        try:
            run([
                "kaggle", "kernels", "output",
                KERNEL_REF,
                "-p", str(OUTPUT_DIR)
            ], timeout=300)

            return

        except (RuntimeError, subprocess.TimeoutExpired):

            print(f"Download attempt {attempt} failed.")

            if attempt == 3:
                raise

            time.sleep(15)


def validate_results():

    summary_path = OUTPUT_DIR / "transcripts" / "summary.json"

    if not summary_path.is_file():
        raise RuntimeError("Summary file missing.")

    summary = json.loads(
        summary_path.read_text(encoding="utf-8")
    )

    if len(summary) != 1:
        raise RuntimeError("Unexpected input count.")

    item = summary[0]

    if item.get("status") != "complete":
        raise RuntimeError("Transcription unsuccessful.")

    if item.get("input_type") != "audio":
        raise RuntimeError("Unexpected input type.")

    if item.get("url") != "":
        raise RuntimeError("Unexpected source URL.")

    expected_files = {
        "audio_1_audio_1.txt",
        "audio_1_audio_1.srt",
        "audio_1_audio_1.vtt",
        "audio_1_audio_1.json"
    }

    for filename in expected_files:

        path = summary_path.parent / filename

        if not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError(f"Missing output: {filename}")

    transcript = (
        summary_path.parent / "audio_1_audio_1.txt"
    ).read_text(encoding="utf-8")

    report = {
        "run_id": RUN_ID,
        "dataset": DATASET_REF,
        "kernel": KERNEL_REF,
        "input_type": "synthetic_audio",
        "model": "base",
        "accelerator": "cpu",
        "status": "complete",
        "generated_files": sorted(expected_files),
        "transcript": transcript
    }

    (WORK / "execution_report.json").write_text(
        json.dumps(report, indent=2),
        encoding="utf-8"
    )

    print("\nTRANSCRIPTION RESULT:\n")
    print(transcript)

    print("\nALL OUTPUT VALIDATIONS PASSED")


def main():

    print("SYNTHETIC CLOUD TRANSCRIPTION TEST")
    print("Dataset:", DATASET_REF)
    print("Kernel:", KERNEL_REF)

    prepare_directories()
    generate_audio()
    prepare_dataset()
    prepare_kernel()

    confirmation = input(
        "\nUpload generated synthetic audio to Kaggle? "
        "Type YES to continue: "
    )

    if confirmation != "YES":
        print("Local preparation completed. No upload.")
        return

    upload_dataset()
    wait_for_dataset()
    execute_kernel()
    monitor_kernel()
    download_results()
    validate_results()

    print("\nAUTOMATION COMPLETED SUCCESSFULLY")
    print("Results:", OUTPUT_DIR)
    print("Report:", WORK / "execution_report.json")


if __name__ == "__main__":
    main()

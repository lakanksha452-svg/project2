# AGENT.md — M3-FindTopics (YouTube Transcriber)

## Purpose
GitHub Actions workflow that accepts YouTube URLs → uploads a request dataset to Kaggle → runs a Whisper-based transcription kernel on a T4 GPU → downloads and publishes results as a GitHub Actions artifact.

## Stack
| Item | Value |
|---|---|
| Trigger | GitHub Actions `workflow_dispatch` |
| Orchestrator | Python 3.11 (`scripts/orchestrator.py`) |
| Worker | Kaggle Notebook kernel (`kaggle/kernel.py`) |
| Transcription | `faster-whisper` + `yt-dlp` (installed at runtime on Kaggle) |
| GPU | Nvidia Tesla T4 (requested; Kaggle controls availability) |
| Auth | Kaggle API (GitHub Actions secrets) |

## Project Layout
```
M3-FindTopics/
├── scripts/
│   └── orchestrator.py        # GitHub Actions runner; Kaggle API orchestration
├── kaggle/
│   ├── kernel.py              # Kaggle worker; download audio + transcribe
│   └── kernel-metadata.json   # Kaggle kernel config (auto-updated by orchestrator)
├── config/
│   └── settings.json          # Default config (model, limits, output formats)
├── requirements.txt           # kaggle>=1.7.4
└── .gitignore
```

## GitHub Secrets & Variables
| Name | Type | Required | Notes |
|---|---|---|---|
| `KAGGLE_USERNAME` | Secret | ✅ | Kaggle account username |
| `KAGGLE_KEY` | Secret | ✅* | API key (*or use `KAGGLE_API_TOKEN`) |
| `KAGGLE_API_TOKEN` | Secret | ✅* | Alternative to KEY |
| `KAGGLE_DATASET_SLUG` | Variable | ❌ | Default: `youtube-transcription-requests` |
| `KAGGLE_KERNEL_SLUG` | Variable | ❌ | Default: `youtube-transcriber` |

## Workflow Inputs (`workflow_dispatch`)
| Input | Type | Default | Notes |
|---|---|---|---|
| `youtube_urls` | string | — | One URL per line; max 20 |
| `model` | choice | `small` | `base` / `small` / `medium` / `large-v3` |

## End-to-End Flow
```
GitHub Actions trigger
  → orchestrator.py
      ├── Validate URLs & model
      ├── Write requests.csv + transcription-config.json
      ├── Upload/update private Kaggle dataset
      ├── Write kernel-metadata.json (injects username + dataset ref)
      ├── Push & run Kaggle kernel (T4 GPU, 1h timeout, 3h poll)
      └── Download kernel output → artifacts/kaggle-output/
  → Upload artifact: M3-Transcription-<run_id> (14 days)
```

## orchestrator.py Logic
1. Read `KAGGLE_USERNAME`, `KAGGLE_KEY`/`KAGGLE_API_TOKEN` from env
2. Parse + validate URLs (allowed hosts: `youtube.com`, `youtu.be`, `www.youtube.com`, `m.youtube.com`, `www.youtube-nocookie.com`)
3. Validate model against `{base, small, medium, large-v3}`
4. Build `_work/request_dataset/` with `requests.csv`, `transcription-config.json`, `dataset-metadata.json`
5. Create or version the Kaggle dataset
6. Write `kaggle/kernel-metadata.json` with actual `username/slug` refs
7. Push kernel: `kaggle kernels push --accelerator NvidiaTeslaT4 --timeout 3600`
8. Poll every 30s for up to 3h; break on `COMPLETE` / `ERROR` / `CANCELLED` / `FAILED`
9. Download output: `kaggle kernels output <ref> -p artifacts/kaggle-output/`
10. Write `artifacts/run-info.json` (no credentials)

## kernel.py Logic (runs on Kaggle)
1. `install_dependencies()` — pip install `yt-dlp`, `faster-whisper`
2. Load `requests.csv` from `/kaggle/input/<dataset-slug>/`
3. `load_model(name)` — try CUDA float16 → fallback CPU int8
4. For each URL:
   - `yt-dlp` download best audio → `/kaggle/working/audio/`
   - Reject if duration > 4h
   - `faster-whisper` transcribe with `beam_size=5`, `vad_filter=True`
   - Write `.txt`, `.srt`, `.vtt`, `.json` to `/kaggle/working/transcripts/`
5. Write `summary.json` with per-URL status
6. Exit non-zero if all URLs fail

## Output Artifact Contents
```
M3-Transcription-<run_id>/
├── kaggle-output/
│   └── transcripts/
│       ├── <title_videoid>.txt    # plain text
│       ├── <title_videoid>.srt    # SubRip subtitles
│       ├── <title_videoid>.vtt    # WebVTT subtitles
│       ├── <title_videoid>.json   # full segment data + metadata
│       └── summary.json           # per-URL status report
└── run-info.json                  # kernel/dataset refs, model, url_count
```

## config/settings.json (reference defaults)
```json
{
  "default_model": "small",
  "default_language": "auto",
  "gpu_requested": true,
  "max_video_count": 20,
  "max_video_duration_minutes": 240,
  "output_formats": ["txt","srt","vtt","json"]
}
```

## Constraints
- Max 20 URLs per run
- Max video duration: 4 hours
- GPU is requested, not guaranteed (CPU fallback active)
- Kaggle free-tier quotas apply; internet must be enabled on the account
- Only public YouTube videos or videos you own/have permission to transcribe
- Artifacts retained 14 days (GitHub default)
- Never commit `kaggle.json` or any API credentials

## Troubleshooting
| Symptom | Fix |
|---|---|
| Kaggle auth error | Verify `KAGGLE_USERNAME` + `KAGGLE_KEY` or `KAGGLE_API_TOKEN` in secrets |
| Kernel cannot access internet | Ensure `enable_internet: true` in metadata and account allows it |
| GPU unavailable | CPU fallback runs; expect longer duration |
| Slug already exists (different user) | Update `KAGGLE_DATASET_SLUG` / `KAGGLE_KERNEL_SLUG` repo variables |
| All transcriptions failed | Check kernel logs via `kaggle kernels logs <ref>` |

## Running Locally (dev/test only)
```powershell
python -m venv .venv && .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

$env:KAGGLE_USERNAME="your_username"
$env:KAGGLE_KEY="your_key"
$env:YOUTUBE_URLS="https://www.youtube.com/watch?v=EXAMPLE"
$env:WHISPER_MODEL="small"

python scripts/orchestrator.py
```

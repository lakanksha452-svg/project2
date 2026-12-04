# M3 – YouTube Video Transcription & Topic Extraction

## 1. Project Overview

M3 – FindTopics is a cloud-based Python automation module designed to convert YouTube video content into structured text transcripts.

The module combines GitHub Actions and Kaggle Notebooks to automate video transcription without requiring local GPU hardware or manually operating a cloud notebook.

The user submits one or multiple YouTube URLs through a GitHub Actions workflow. GitHub Actions orchestrates the execution, while Kaggle performs audio retrieval and speech-to-text processing using Faster-Whisper.

The generated transcripts are downloaded from Kaggle and published as GitHub Actions workflow artifacts.

### Primary Objectives

- Accept one or multiple YouTube video URLs.
- Automate the transcription workflow using GitHub Actions.
- Use Kaggle as the cloud-based Python execution environment.
- Utilize an available GPU for faster transcription.
- Automatically detect the spoken language.
- Generate timestamped transcripts.
- Support multiple transcription output formats.
- Store the generated results as downloadable GitHub Actions artifacts.
- Avoid maintaining a dedicated cloud server.

### Technology Stack

| Component | Technology | Responsibility |
|---|---|---|
| Programming Language | Python 3.11 | Automation and processing |
| Source Control | GitHub | Project source code |
| CI/CD Automation | GitHub Actions | Workflow orchestration |
| Cloud Execution | Kaggle Notebooks | Python execution |
| Cloud Authentication | Kaggle API | Kaggle communication |
| Audio Retrieval | yt-dlp | Retrieve permitted video audio |
| Speech Recognition | Faster-Whisper | Speech-to-text |
| Transcription Model | Whisper | Language recognition and transcription |
| Data Exchange | CSV / JSON | Input and configuration |
| Output Formats | TXT, SRT, VTT, JSON | Transcription results |

---

## 2. System Architecture

The system uses a distributed execution architecture.

GitHub Actions acts as the orchestration layer, while Kaggle acts as the processing layer.

### Architecture Diagram

```text
                  USER
                    |
                    |
              GitHub Repository
                    |
                    |
          GitHub Actions Workflow
          (.github/workflows/
             m3-transcribe.yml)
                    |
                    |
            Input Validation
                    |
                    |
             Python Orchestrator
             scripts/orchestrator.py
                    |
                    |
              Kaggle API
                    |
                    |
          Upload Request Dataset
          (Private Kaggle Dataset)
                    |
                    |
           Submit Kaggle Kernel
                    |
                    |
          Kaggle Notebook Execution
                 kernel.py
                    |
                    |
             Install Libraries
                    |
                    |
              yt-dlp
                    |
                    |
           Retrieve Audio Stream
                    |
                    |
            Faster-Whisper
                    |
                    |
             Transcription
                    |
                    |
          Generate Output Files
                    |
          ----------------------
          |       |      |      |
         TXT     SRT    VTT    JSON
          |       |      |      |
          ----------------------
                    |
                    |
             Kaggle Output
                    |
                    |
          GitHub Actions Downloads
                    |
                    |
           Upload Workflow Artifact
                    |
                    |
               USER
          Downloads Transcripts
```

### Architecture Responsibilities

**GitHub Repository**

Maintains the source code, configuration, Python scripts and workflow definition.

**GitHub Actions**

Starts the workflow, validates input, installs the Kaggle CLI, submits the Kaggle job, monitors execution and downloads results.

**Kaggle API**

Provides communication between GitHub Actions and Kaggle.

**Kaggle Notebook**

Executes the transcription workload using the configured Python environment.

**Faster-Whisper**

Processes the retrieved audio and generates speech transcription with timestamps.

**GitHub Actions Artifacts**

Provide downloadable output files after successful processing.

---

## 3. Repository Structure

The M3 module is maintained inside the main LXP repository.

```text
LXP/
|
|-- .github/
|   |
|   |-- workflows/
|       |
|       |-- m1-schedule-calendar.yml
|       |-- m3-transcribe.yml
|
|-- M1-ScheduleCalendar/
|
|-- M2-YT_Automation/
|
|-- M3-FindTopics/
    |
    |-- config/
    |   |
    |   |-- settings.json
    |
    |-- kaggle/
    |   |
    |   |-- kernel.py
    |   |-- kernel-metadata.json
    |
    |-- scripts/
    |   |
    |   |-- orchestrator.py
    |
    |-- requirements.txt
    |-- .gitignore
    |-- README.md
```

### File Responsibilities

| File | Description |
|---|---|
| `README.md` | Project documentation |
| `requirements.txt` | Python dependencies for GitHub orchestration |
| `config/settings.json` | Default processing configuration |
| `scripts/orchestrator.py` | Main GitHub-to-Kaggle orchestration script |
| `kaggle/kernel.py` | Kaggle transcription execution script |
| `kaggle/kernel-metadata.json` | Kaggle kernel configuration template |
| `.gitignore` | Excludes local and generated files |
| `m3-transcribe.yml` | GitHub Actions workflow definition |

**Important:** The GitHub Actions workflow is maintained at the LXP repository root. It is not located inside M3-FindTopics.

---

## 4. Execution Workflow

The entire processing lifecycle consists of the following stages.

### Stage 1 – User Input

The user opens:

GitHub Repository → Actions → M3 - YouTube Transcription

The user selects:

- YouTube video URLs
- Whisper transcription model

Multiple URLs can be entered, with one URL per line.

Example:

```text
https://www.youtube.com/watch?v=VIDEO_ID_1
https://www.youtube.com/watch?v=VIDEO_ID_2
https://www.youtube.com/watch?v=VIDEO_ID_3
```

Supported model selections:

| Model | Description |
|---|---|
| Base | Smaller transcription model |
| Small | Balanced processing option |
| Medium | Larger model with higher resource requirements |
| Large-v3 | Largest model in the current workflow selection |

The selected model is passed to the Python orchestrator through GitHub Actions environment variables.

### Stage 2 – GitHub Actions Trigger

The workflow file:

`.github/workflows/m3-transcribe.yml`

Uses:

```yaml
on:
  workflow_dispatch:
```

This enables manual workflow initiation from the GitHub Actions interface.

The workflow performs:

1. Repository checkout.
2. Python environment setup.
3. Dependency installation.
4. Project structure validation.
5. Kaggle credential loading.
6. Python orchestrator execution.
7. Artifact upload.

The workflow does not require the user to open Kaggle manually.

### Stage 3 – Python Orchestration

File:

`scripts/orchestrator.py`

This is the main controller of the project.

Its responsibilities include:

**1. Credential validation**

Reads the Kaggle credentials from environment variables:

```text
KAGGLE_USERNAME
KAGGLE_KEY
KAGGLE_API_TOKEN
```

The username and either the API key or API token are required.

**2. Input validation**

Reads YouTube URLs from:

```text
YOUTUBE_URLS
```

Checks:

- At least one URL is supplied.
- Maximum 20 URLs per execution.
- URLs belong to supported YouTube domains.
- The requested Whisper model is supported.

**3. Request dataset preparation**

Creates a temporary dataset containing:

```text
request_dataset/
|
|-- requests.csv
|-- transcription-config.json
|-- dataset-metadata.json
```

Example `requests.csv`:

```csv
url
https://www.youtube.com/watch?v=VIDEO_ID_1
https://www.youtube.com/watch?v=VIDEO_ID_2
```

Example `transcription-config.json`:

```json
{
    "model": "small",
    "language": "auto"
}
```

**4. Kaggle dataset management**

The orchestrator checks whether the configured private Kaggle dataset already exists.

- If it exists, the orchestrator uploads a new dataset version.
- Otherwise, it attempts to create the dataset.

**5. Kernel submission**

Updates Kaggle kernel metadata using the configured Kaggle username and dataset reference.

Submits the Python kernel using the Kaggle CLI.

**6. Execution monitoring**

Checks Kaggle kernel status periodically.

The current implementation:

- Polls every 30 seconds.
- Allows up to three hours for the job to finish.
- Detects successful completion.
- Detects failed or cancelled execution.
- Retrieves Kaggle execution logs when failure is detected.

**7. Output retrieval**

After successful execution, downloads Kaggle output into:

```text
artifacts/kaggle-output/
```

Also generates:

```text
artifacts/run-info.json
```

This file records the kernel, dataset, model, URL count and execution status.

---

## 5. Kaggle Processing Engine

File:

`kaggle/kernel.py`

This script runs inside the Kaggle execution environment.

It is responsible for audio retrieval, speech recognition and output generation.

### Step 1 – Install Dependencies

The Kaggle worker installs:

```bash
pip install yt-dlp faster-whisper
```

These dependencies are installed during notebook execution.

### Step 2 – Read Input Dataset

The worker searches the Kaggle input directories for:

```text
requests.csv
```

It reads the submitted URLs and transcription configuration.

### Step 3 – Retrieve Audio

Uses the Python library:

```python
import yt_dlp
```

The current implementation requests the best available audio stream.

Audio is temporarily stored inside:

```text
/kaggle/working/audio/
```

Only videos that can legitimately be accessed and processed should be submitted.

### Step 4 – Load Faster-Whisper

The worker initializes the configured Whisper model.

Example:

```python
from faster_whisper import WhisperModel

model = WhisperModel(
    "small",
    device="cuda",
    compute_type="float16"
)
```

The actual implementation checks CUDA availability before selecting the execution device.

GPU configuration:

```text
device = cuda
compute_type = float16
```

CPU fallback:

```text
device = cpu
compute_type = int8
```

**Note:** The current Kaggle kernel requests a Tesla T4 accelerator. CPU fallback occurs when CUDA is unavailable inside an executing kernel. It does not guarantee that Kaggle will start a kernel if the requested accelerator cannot be allocated.

### Step 5 – Speech Transcription

The worker processes the audio:

```python
segments, info = model.transcribe(
    audio_path,
    beam_size=5,
    vad_filter=True
)
```

The transcription engine produces:

- Recognized text.
- Segment start time.
- Segment end time.
- Detected language.
- Language probability.

Language detection is automatic.

The current implementation uses VAD filtering to help identify speech segments.

### Step 6 – Generate Transcription Files

The worker generates four output formats:

1. TXT
2. SRT
3. VTT
4. JSON

All generated files are stored in:

```text
/kaggle/working/transcripts/
```

---

## 6. Output File Formats

### A. TXT – Plain Text Transcript

Contains the recognized speech as continuous text.

Example:

```text
Cloud computing provides computing resources
over the internet.

Infrastructure as a Service provides virtual
machines, storage and networking.
```

Use cases:

- Reading video content.
- Searching for topics.
- Feeding transcripts into an LLM.
- Preparing learning notes.

### B. SRT – Subtitle Format

Contains transcription text with timestamps.

Example:

```text
1
00:00:01,000 --> 00:00:04,500
Cloud computing provides computing resources.

2
00:00:04,500 --> 00:00:08,000
These resources are available over the internet.
```

Use cases:

- Subtitle generation.
- Video editing.
- Synchronizing text with video playback.

### C. VTT – Web Video Text Tracks

A web-compatible subtitle format.

Example:

```text
WEBVTT

00:00:01.000 --> 00:00:04.500
Cloud computing provides computing resources.

00:00:04.500 --> 00:00:08.000
These resources are available over the internet.
```

Use cases:

- HTML video subtitles.
- Web-based video players.
- Online learning applications.

### D. JSON – Structured Transcript

Stores transcript information in a structured format.

Example:

```json
{
    "source_url": "https://www.youtube.com/watch?v=VIDEO_ID",
    "video_id": "VIDEO_ID",
    "title": "Introduction to Cloud Computing",
    "language": "en",
    "language_probability": 0.98,
    "duration_seconds": 600,
    "model": "small",
    "segments": [
        {
            "id": 1,
            "start": 1.0,
            "end": 4.5,
            "text": "Cloud computing provides computing resources."
        }
    ],
    "transcript": "Cloud computing provides computing resources."
}
```

Use cases:

- AI processing.
- Topic extraction.
- Search indexing.
- RAG pipelines.
- Structured content analysis.

The JSON example is illustrative; actual values are generated from the processed video.

---

## 7. Configuration Management

File:

`config/settings.json`

The current configuration file contains:

```json
{
    "default_model": "small",
    "default_language": "auto",
    "gpu_requested": true,
    "max_video_count": 20,
    "max_video_duration_minutes": 240,
    "output_formats": [
        "txt",
        "srt",
        "vtt",
        "json"
    ]
}
```

### Configuration Explanation

| Setting | Purpose |
|---|---|
| `default_model` | Default Whisper model |
| `default_language` | Automatic language detection |
| `gpu_requested` | Indicates GPU preference |
| `max_video_count` | Maximum number of URLs |
| `max_video_duration_minutes` | Intended maximum video duration |
| `output_formats` | Intended output formats |

**Implementation note:** The current Python scripts do not read every setting from this JSON file. Some settings are currently defined directly in the workflow or Python code.

For example, the orchestrator enforces the 20-URL limit, while the Kaggle worker enforces a four-hour video limit.

The actual transcription model is passed through the request configuration generated by the orchestrator.

---

## 8. GitHub Actions Integration

Workflow file:

`.github/workflows/m3-transcribe.yml`

The workflow is responsible for managing the complete execution lifecycle.

### Workflow Execution Steps

| Step | Responsibility |
|---|---|
| Checkout Repository | Retrieves project source code |
| Setup Python | Configures Python 3.11 |
| Install Dependencies | Installs Kaggle CLI |
| Validate Project Structure | Checks required M3 files |
| Run Kaggle Transcription | Starts the orchestrator |
| Upload Transcription Results | Publishes downloadable artifacts |

### Important Environment Variables

```text
YOUTUBE_URLS
WHISPER_MODEL

KAGGLE_USERNAME
KAGGLE_KEY
KAGGLE_API_TOKEN
YT_COOKIES_B64

KAGGLE_DATASET_SLUG
KAGGLE_KERNEL_SLUG

GITHUB_RUN_ID
```

### GitHub Secrets

Navigate to:

GitHub → Repository → Settings → Secrets and variables → Actions

Configure:

| Secret | Description |
|---|---|
| `KAGGLE_USERNAME` | Kaggle account username |
| `KAGGLE_KEY` | Kaggle API key |
| `KAGGLE_API_TOKEN` | Alternative Kaggle API authentication |
| `YT_COOKIES_B64` | Optional base64-encoded Netscape `cookies.txt` for videos the signed-in account can access |

Do not commit API credentials to GitHub.

The `KAGGLE_API_TOKEN` is optional when using `KAGGLE_KEY`.

### Processing Private Videos

The worker supports private videos only when the supplied YouTube account has
permission to view them. To enable it:

1. Sign in to YouTube with an account that can watch the video and export its
   cookies in Netscape `cookies.txt` format. Do not provide your Google
   password or an account token directly.
2. Base64-encode the file locally, for example:

   ```bash
   python -c "import base64; print(base64.b64encode(open('cookies.txt','rb').read()).decode())"
   ```

3. Add the result as the GitHub Actions secret `YT_COOKIES_B64`.
4. Run the workflow with the private video's URL as usual.

The cookies are highly sensitive session credentials. The current orchestrator
uploads `cookies.txt` as part of the private Kaggle request dataset; Kaggle
dataset versions may retain that file after a run. Use a dedicated account
with access only to the videos you need, keep the dataset private, and revoke
the session cookies when you are finished. Do not use this workflow if that
retention is unacceptable.

Cookies cannot grant access the account does not already have. This does not
bypass private-video permissions, DRM, membership restrictions, or other
YouTube access controls.

### GitHub Repository Variables

Optional configuration:

| Variable | Example |
|---|---|
| `KAGGLE_DATASET_SLUG` | `youtube-transcription-requests` |
| `KAGGLE_KERNEL_SLUG` | `youtube-transcriber` |

---

## 9. Execution Procedure

### One-Time Setup

1. Create or use an existing Kaggle account.
2. Generate Kaggle API credentials.
3. Create or use the GitHub repository.
4. Upload the M3-FindTopics module.
5. Place the workflow file inside:

```text
.github/workflows/m3-transcribe.yml
```

6. Configure Kaggle credentials in GitHub Actions Secrets.
7. Verify Kaggle Notebook GPU and internet access eligibility.

### Running the Project

1. Open the GitHub repository.
2. Select the Actions tab.
3. Select `M3 - YouTube Transcription`.
4. Click `Run workflow`.
5. Enter one or multiple YouTube URLs.
6. Select the Whisper model.
7. Start the workflow.

### Monitoring

Monitor the execution stages through GitHub Actions logs.

The orchestrator submits the Kaggle kernel and monitors its status.

Kaggle performs the actual transcription workload.

### Downloading Results

After successful completion:

1. Open the GitHub Actions workflow run.
2. Scroll to the Artifacts section.
3. Download the generated artifact.

Expected artifact name:

```text
M3-Transcription-GITHUB_RUN_ID
```

---

## 10. Output Directory Structure

After the GitHub Actions workflow retrieves the Kaggle output:

```text
M3-FindTopics/
|
|-- artifacts/
    |
    |-- run-info.json
    |
    |-- kaggle-output/
        |
        |-- transcripts/
            |
            |-- video1.txt
            |-- video1.srt
            |-- video1.vtt
            |-- video1.json
            |
            |-- video2.txt
            |-- video2.srt
            |-- video2.vtt
            |-- video2.json
            |
            |-- summary.json
```

The above represents the expected structure for a successful run with two videos.

The actual filenames are based on the video title and video ID.

---

## 11. Resource Requirements and Free-Tier Considerations

The architecture is designed to use free-tier services where available.

| Resource | Platform | Cost Consideration |
|---|---|---|
| Source Code Repository | GitHub | Free plan available |
| Workflow Automation | GitHub Actions | Monthly usage allowance |
| Python Execution | Kaggle | Free notebook usage subject to limits |
| GPU Processing | Kaggle | Limited availability and quotas |
| Speech Recognition | Faster-Whisper | Open-source software |
| Audio Retrieval | yt-dlp | Open-source software |

### Important Limitations

**GitHub Actions**

Private repositories have a monthly included execution allowance. Waiting for Kaggle jobs also consumes GitHub runner time.

**Kaggle GPU**

GPU access is subject to account eligibility, accelerator availability and usage quotas.

The current implementation requests a Tesla T4. Actual allocation is not guaranteed.

**Kaggle Internet**

Internet access must be enabled and permitted for the Kaggle kernel.

**Processing Duration**

The orchestrator waits for up to three hours for the Kaggle kernel.

The current worker rejects videos longer than four hours.

**Video Accessibility**

YouTube may restrict automated retrieval. The system does not bypass private-video access controls, DRM, membership restrictions or other access limitations.

**Free Usage**

Free-tier availability does not mean unlimited processing. Both platforms can impose changing resource limits.

---

## 12. Error Handling and Troubleshooting

### Problem 1 – Kaggle Authentication Failed

Possible reasons:

- Incorrect Kaggle username.
- Invalid API key.
- Missing GitHub Actions secrets.
- Expired or revoked credentials.

Check:

```text
KAGGLE_USERNAME
KAGGLE_KEY
```

### Problem 2 – Kaggle Dataset Creation Failed

Possible reasons:

- Dataset already exists.
- Incorrect dataset reference.
- Kaggle API permissions.
- Invalid metadata.
- Dataset versioning issue.

Check the Kaggle dataset page and GitHub Actions execution logs.

### Problem 3 – Kaggle Kernel Submission Failed

Possible reasons:

- Incorrect kernel metadata.
- Invalid dataset reference.
- Unsupported accelerator.
- GPU quota restrictions.
- Kaggle account restrictions.

Review:

```text
kaggle/kernel-metadata.json
```

Also check the Kaggle Notebook execution logs.

### Problem 4 – GPU Not Available

The worker checks CUDA availability.

If CUDA is not usable after the kernel starts, it attempts CPU execution.

However, if Kaggle cannot allocate the specifically requested accelerator, the kernel may fail before the Python worker starts.

### Problem 5 – Audio Retrieval Failed

Possible reasons:

- Video is unavailable.
- YouTube restricts automated access.
- Video requires authentication.
- Network restrictions.
- Video URL is invalid.

Review the Kaggle execution logs.

### Problem 6 – Transcription Failed

Possible reasons:

- Insufficient memory.
- Model loading failure.
- Unsupported runtime configuration.
- Audio decoding problem.
- Processing timeout.

Try a smaller Whisper model, such as `base` or `small`.

### Problem 7 – GitHub Artifact Not Found

Check:

- Whether the Kaggle kernel completed.
- Whether the Kaggle output command succeeded.
- Whether the `artifacts/` directory contains files.
- Whether the GitHub Actions artifact-upload step completed.

---

## 13. Security Practices

1. Never store Kaggle API credentials inside Python source files.
2. Use GitHub Actions Secrets for authentication.
3. Keep Kaggle request datasets private.
4. Avoid committing downloaded audio or generated transcripts unless required.
5. Exclude `.venv`, temporary files and API credentials using `.gitignore`.
6. Do not expose private or sensitive video URLs in public logs.
7. Process only content you own, have permission to process, or that is public domain.

---

## 14. Current Implementation Scope

The current M3 implementation provides:

| Feature | Status |
|---|---|
| GitHub Actions integration | Implemented |
| Multiple YouTube URL input | Implemented |
| Input validation | Implemented |
| Kaggle dataset upload | Implemented |
| Kaggle kernel submission | Implemented |
| Kaggle execution monitoring | Implemented |
| GPU detection | Implemented |
| CPU fallback attempt | Implemented |
| Automatic language detection | Implemented |
| TXT generation | Implemented |
| SRT generation | Implemented |
| VTT generation | Implemented |
| JSON generation | Implemented |
| GitHub artifact upload | Implemented |

These are code-level capabilities. Successful end-to-end operation still requires testing with the actual GitHub repository and Kaggle account.

### Features Not Yet Implemented

- Automatic topic extraction from transcripts.
- AI-generated chapter summaries.
- Topic identification with timestamps.
- Keyword extraction.
- Automatic comparison of video topics against a course syllabus.
- Detection of missing syllabus topics.
- Automatic generation of learning notes.
- LLM-based content analysis.

---

## 15. Future Enhancement – AI Topic Extraction

The generated JSON and TXT transcripts can serve as inputs for a subsequent AI processing stage.

A possible future architecture:

```text
YouTube URL
     |
     v
Audio Retrieval
     |
     v
Faster-Whisper
     |
     v
Transcript Generation
     |
     v
Transcript JSON
     |
     v
AI / LLM Processing
     |
     v
Topic Extraction
     |
     v
Chapter Identification
     |
     v
Topic-to-Syllabus Mapping
     |
     v
Missing Topic Identification
     |
     v
Structured Learning Report
```

Potential AI-generated outputs:

- Video title and overview.
- Covered topics.
- Subtopics.
- Topic timestamps.
- Important technical terms.
- Practical demonstrations.
- Commands and examples mentioned.
- Topics not covered in the video.
- Comparison with a supplied chapter or syllabus.

This future stage can use a free-tier or locally hosted LLM, depending on available resources.

---

## 16. Useful References

### GitHub

- GitHub Actions: https://docs.github.com/actions
- Workflow Dispatch: https://docs.github.com/actions

### Kaggle

- Kaggle: https://www.kaggle.com/
- Kaggle API: https://github.com/Kaggle/kaggle-api

### Python Libraries

- Faster-Whisper: https://github.com/SYSTRAN/faster-whisper
- yt-dlp: https://github.com/yt-dlp/yt-dlp

### Whisper

- OpenAI Whisper: https://github.com/openai/whisper

---

## 17. Project Summary

M3 – YouTube Video Transcription & Topic Extraction establishes an automated cloud-based transcription pipeline using GitHub Actions and Kaggle.

GitHub manages the workflow and orchestration, while Kaggle provides the Python execution environment for audio processing and speech recognition.

The module converts permitted YouTube video content into structured transcripts in TXT, SRT, VTT and JSON formats.

These transcripts establish the foundation for future AI-based topic extraction, chapter analysis and syllabus coverage evaluation.

**Primary objective:** Convert YouTube video content into structured, timestamped text that can be reused for AI-powered educational content analysis.

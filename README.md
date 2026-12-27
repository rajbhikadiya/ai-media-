# AI Media Studio

**100% Free, Zero-Credit Local + Hybrid Colab AI Audio, Voice, SFX, Image & Video Studio**

Built to run locally on **4 GB VRAM NVIDIA GPUs (e.g. GTX 1650)** with all caches pinned to your project directory (`./cache`) and an optional **Free Google Colab 16 GB T4 GPU** worker bridge for heavy video models (`Wan 2.1 T2V 1.3B` & `LTX-Video`).

## Features
- **Full AI Film & Reel Studio**: One prompt generates Voiceover, AI Music, SFX, AI Visuals, Subtitles (English + Hindi Devanagari), and seamless `xfade` crossfaded HD MP4 (`720p` / `1080p`).
- **AI Video & Image**:
  - Local photorealistic keyframes (`stablediffusionapi/realistic-vision-v51`, `stabilityai/sd-turbo`, `Lykon/dreamshaper-8`)
  - Local diffusion motion video (`ByteDance/AnimateDiff-Lightning` 8-step + optical-flow `minterpolate` 24 fps HD upscale)
  - Free Colab T4 GPU video (`Wan-AI/Wan2.1-T2V-1.3B-Diffusers`, `Lightricks/LTX-Video`, and shot-chained `LTXImageToVideoPipeline`)
- **AI Music & Sound Effects**:
  - `facebook/musicgen-small` (local AI music) & `cvssp/audioldm-s-full-v2` (local AI SFX)
  - 11 instant procedural DSP SFX presets + FFmpeg multi-track mixer with `sidechaincompress` ducking
- **AI Voiceover & Dubbing (TTS)**:
  - Free neural voices via `edge-tts` (Hindi, Indian English, US/UK English)
  - 100% offline **Kokoro 82M ONNX** (English) & **Meta MMS-TTS Hindi** (`facebook/mms-tts-hin`)

## Setup (After Cloning)
1. **Create a Python 3.12 virtual environment** inside the project folder:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\activate
   ```
2. **Install PyTorch CUDA** (for NVIDIA GPU, e.g. CUDA 12.6):
   ```powershell
   pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu126
   ```
3. **Install dependencies**:
   ```powershell
   pip install -r requirements.txt
   ```
   *(FFmpeg is automatically resolved from `./bin/ffmpeg.exe`, system `PATH`, or `imageio-ffmpeg`.)*
4. **Launch the Studio**:
   ```powershell
   python launch.py
   ```
   Open **http://127.0.0.1:7860** in your browser. Download local weights from the **Models & Disk** tab, or upload [colab/AI_Media_Studio_Colab_GPU.ipynb](colab/AI_Media_Studio_Colab_GPU.ipynb) to Google Colab (T4 GPU) for free cloud video rendering.

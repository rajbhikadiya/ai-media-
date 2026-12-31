"""
Zero-credit Local AI Image & Video Engine + HD Seamless FFmpeg Storyboard / Muxer.
Tuned for NVIDIA GTX 1650 (4 GB VRAM) with FP32 sequential offload, AnimateDiff-Lightning,
motion-compensated optical-flow interpolation, Lanczos HD upscaling, and xfade transitions.
"""

from __future__ import annotations

import re
import subprocess
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import imageio
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from backend.config import IMAGE_OUT_DIR, VIDEO_OUT_DIR, get_ffmpeg_path
from backend.engines.gpu_manager import (
    get_safe_diffusers_dtype,
    gpu_slot,
    prepare_diffusers_pipe,
    retry_load,
)


def _load_sd_turbo():
    from diffusers import StableDiffusionPipeline

    device, dtype, _ = get_safe_diffusers_dtype()
    pipe = retry_load(
        lambda: StableDiffusionPipeline.from_pretrained(
            "stabilityai/sd-turbo",
            torch_dtype=dtype,
            variant="fp16",
            safety_checker=None,
            requires_safety_checker=False,
        )
    )
    return prepare_diffusers_pipe(pipe, device, upcast_vae=False)


def _load_sd15_base(repo_id: str, variant: Optional[str] = None):
    from diffusers import DPMSolverMultistepScheduler, StableDiffusionPipeline

    device, dtype, _ = get_safe_diffusers_dtype()
    kwargs: Dict[str, Any] = {
        "torch_dtype": dtype,
        "safety_checker": None,
        "requires_safety_checker": False,
    }
    if variant:
        kwargs["variant"] = variant
    pipe = retry_load(lambda: StableDiffusionPipeline.from_pretrained(repo_id, **kwargs))
    pipe.scheduler = DPMSolverMultistepScheduler.from_config(
        pipe.scheduler.config, use_karras_sigmas=True
    )
    return prepare_diffusers_pipe(pipe, device, upcast_vae=False)


def generate_ai_image(
    prompt: str,
    negative_prompt: str = "blurry, deformed, ugly, watermark, text, low quality",
    model_choice: str = "realistic",
    width: int = 768,
    height: int = 432,
    steps: Optional[int] = None,
    seed: Optional[int] = None,
    out_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Generate an AI image locally using Realistic Vision V5.1, DreamShaper 8, or SD-Turbo."""
    import torch

    prompt = prompt.strip()
    if not prompt:
        raise ValueError("Image prompt cannot be empty.")

    w = max(256, min(1024, (int(width) // 8) * 8))
    h = max(256, min(1024, (int(height) // 8) * 8))

    if out_path is None:
        out_path = IMAGE_OUT_DIR / f"img_{uuid.uuid4().hex[:10]}.png"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    choice = (model_choice or "sd-turbo").strip().lower()
    if choice in ("anime", "cartoon", "mistoon", "mistoon-anime"):
        key = "mistoon-anime"
        repo_id = "Yntec/mistoonAnime2"
        loader = lambda: _load_sd15_base(repo_id, variant="fp16")
        use_turbo = False
        n_steps = steps if steps is not None else 20
    elif choice == "realistic":
        key = "realistic-vision-v51"
        repo_id = "stablediffusionapi/realistic-vision-v51"
        loader = lambda: _load_sd15_base(repo_id)
        use_turbo = False
        n_steps = steps if steps is not None else 20
    elif choice == "dreamshaper":
        key = "dreamshaper"
        repo_id = "Lykon/dreamshaper-8"
        loader = lambda: _load_sd15_base(repo_id)
        use_turbo = False
        n_steps = steps if steps is not None else 20
    else:
        key = "sd-turbo"
        repo_id = "stabilityai/sd-turbo"
        loader = _load_sd_turbo
        use_turbo = True
        n_steps = steps if steps is not None else 4

    n_steps = max(1, min(40, int(n_steps)))

    def _infer(pipe: Any) -> Dict[str, Any]:
        actual_seed = seed if seed is not None else int(torch.randint(0, 2**31 - 1, (1,)).item())
        gen = torch.Generator(device="cpu").manual_seed(int(actual_seed))

        kwargs: Dict[str, Any] = {
            "prompt": prompt,
            "width": w,
            "height": h,
            "num_inference_steps": n_steps,
            "generator": gen,
        }
        if use_turbo:
            kwargs["guidance_scale"] = 0.0
        else:
            kwargs["guidance_scale"] = 7.0
            kwargs["negative_prompt"] = negative_prompt

        res = pipe(**kwargs)
        img: Image.Image = res.images[0]
        arr = np.asarray(img)
        if np.isnan(arr).any():
            img = Image.fromarray(np.nan_to_num(arr, nan=0).astype(np.uint8))
        img.save(str(out_path))
        return {
            "file_path": str(out_path),
            "filename": out_path.name,
            "width": w,
            "height": h,
            "seed": actual_seed,
            "model": repo_id,
        }

    return gpu_slot.run_locked(key, loader, _infer)


def _load_animatediff_lightning(base_style: str = "cinema", video_to_video: bool = False):
    import gc
    import torch
    from diffusers import (
        AnimateDiffPipeline,
        AnimateDiffVideoToVideoPipeline,
        AutoencoderKL,
        EulerDiscreteScheduler,
        MotionAdapter,
        UNet2DConditionModel,
        UNetMotionModel,
    )
    from huggingface_hub import hf_hub_download
    from safetensors.torch import load_file
    from transformers import CLIPTextModel, CLIPTokenizer

    device, dtype, _ = get_safe_diffusers_dtype()
    ckpt = retry_load(
        lambda: hf_hub_download(
            "ByteDance/AnimateDiff-Lightning",
            "animatediff_lightning_8step_diffusers.safetensors",
        )
    )
    use_anime_base = (base_style or "").strip().lower() in ("anime", "ghibli", "cartoon", "pixar_3d", "mistoon-anime")
    base_repo = "Yntec/mistoonAnime2" if use_anime_base else "stablediffusionapi/realistic-vision-v51"
    sub_kwargs: Dict[str, Any] = {"variant": "fp16"} if use_anime_base else {}

    # Build UNetMotionModel in fp16 first and free temporary modules before fp32 cast
    # so 16 GB Windows systems never exceed virtual commit during UNet2d -> MotionUNet merge.
    adapter = MotionAdapter()
    adapter.load_state_dict(load_file(ckpt, device="cpu"))
    adapter.to(torch.float16)

    unet2d = retry_load(
        lambda: UNet2DConditionModel.from_pretrained(
            base_repo, subfolder="unet", torch_dtype=torch.float16, **sub_kwargs
        )
    )
    prev_dtype = torch.get_default_dtype()
    torch.set_default_dtype(torch.float16)
    try:
        mot_unet = UNetMotionModel.from_unet2d(unet2d, adapter)
    finally:
        torch.set_default_dtype(prev_dtype)
    del unet2d, adapter
    gc.collect()

    if dtype != torch.float16:
        mot_unet.to(dtype)

    vae = retry_load(
        lambda: AutoencoderKL.from_pretrained(base_repo, subfolder="vae", torch_dtype=dtype, **sub_kwargs)
    )
    te = retry_load(
        lambda: CLIPTextModel.from_pretrained(base_repo, subfolder="text_encoder", torch_dtype=dtype, **sub_kwargs)
    )
    tok = retry_load(lambda: CLIPTokenizer.from_pretrained(base_repo, subfolder="tokenizer"))
    sch = retry_load(
        lambda: EulerDiscreteScheduler.from_pretrained(
            base_repo,
            subfolder="scheduler",
            timestep_spacing="trailing",
            beta_schedule="linear",
        )
    )

    pipe_cls = AnimateDiffVideoToVideoPipeline if video_to_video else AnimateDiffPipeline
    pipe = pipe_cls(
        vae=vae,
        text_encoder=te,
        tokenizer=tok,
        unet=mot_unet,
        motion_adapter=None,
        scheduler=sch,
    )
    return prepare_diffusers_pipe(pipe, device, upcast_vae=False)


def _build_init_motion_frames(
    init_image_path: Path,
    width: int,
    height: int,
    frames_n: int,
    motion: str = "zoom_in",
) -> List[Image.Image]:
    """Generate smooth eased base camera frames from an approved storyboard for I2V animation."""
    src = Image.open(str(init_image_path)).convert("RGB")
    over_w = int(round(width * 1.12))
    over_h = int(round(height * 1.12))
    scaled = src.resize((over_w, over_h), Image.Resampling.LANCZOS)
    max_dx = over_w - width
    max_dy = over_h - height
    out_frames: List[Image.Image] = []
    for idx in range(frames_n):
        t = idx / max(1, frames_n - 1)
        ease = 0.5 * (1.0 - np.cos(np.pi * t))
        if motion == "pan_left":
            x0 = int(round(max_dx * (1.0 - ease)))
            y0 = max_dy // 2
            crop = scaled.crop((x0, y0, x0 + width, y0 + height))
        elif motion == "pan_right":
            x0 = int(round(max_dx * ease))
            y0 = max_dy // 2
            crop = scaled.crop((x0, y0, x0 + width, y0 + height))
        elif motion == "zoom_out":
            zoom = 1.10 - 0.10 * ease
            cw = int(round(width / zoom * 1.12))
            ch = int(round(height / zoom * 1.12))
            x0 = max(0, (over_w - cw) // 2)
            y0 = max(0, (over_h - ch) // 2)
            crop = scaled.crop((x0, y0, min(over_w, x0 + cw), min(over_h, y0 + ch))).resize((width, height), Image.Resampling.LANCZOS)
        else:
            zoom = 1.0 + 0.10 * ease
            cw = int(round(over_w / zoom))
            ch = int(round(over_h / zoom))
            x0 = max(0, (over_w - cw) // 2)
            y0 = max(0, (over_h - ch) // 2)
            crop = scaled.crop((x0, y0, min(over_w, x0 + cw), min(over_h, y0 + ch))).resize((width, height), Image.Resampling.LANCZOS)
        out_frames.append(crop)
    return out_frames


def _load_animatediff_classic():
    from diffusers import AnimateDiffPipeline, DDIMScheduler, MotionAdapter

    device, dtype, _ = get_safe_diffusers_dtype()
    adapter = retry_load(
        lambda: MotionAdapter.from_pretrained(
            "guoyww/animatediff-motion-adapter-v1-5-2",
            torch_dtype=dtype,
        )
    )
    pipe = retry_load(
        lambda: AnimateDiffPipeline.from_pretrained(
            "Lykon/dreamshaper-8",
            motion_adapter=adapter,
            torch_dtype=dtype,
            safety_checker=None,
            requires_safety_checker=False,
        )
    )
    pipe.scheduler = DDIMScheduler.from_config(
        pipe.scheduler.config,
        beta_schedule="linear",
        clip_sample=False,
        timestep_spacing="linspace",
        steps_offset=1,
    )
    return prepare_diffusers_pipe(pipe, device, upcast_vae=False)


def enhance_video_hd(
    raw_mp4: Path,
    out_path: Path,
    target_width: int = 1280,
    target_height: int = 720,
    target_fps: int = 24,
    optical_flow: bool = True,
) -> Path:
    """
    Upscale AI video clips smoothly to HD (720p/1080p) with motion-compensated
    frame interpolation, Lanczos scaling, unsharp detail enhancement, and filmic contrast.
    """
    ffmpeg = get_ffmpeg_path()
    interp = (
        f"minterpolate=fps={target_fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1,"
        if optical_flow
        else f"fps={target_fps},"
    )
    vf = (
        f"{interp}"
        f"scale={target_width}:{target_height}:flags=lanczos:force_original_aspect_ratio=increase,"
        f"crop={target_width}:{target_height},"
        f"unsharp=5:5:0.55:5:5:0.0,"
        f"eq=contrast=1.05:saturation=1.06:gamma=1.01,"
        f"setsar=1,format=yuv420p"
    )
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(raw_mp4),
        "-vf",
        vf,
        "-c:v",
        "libx264",
        "-profile:v",
        "high",
        "-preset",
        "medium",
        "-crf",
        "17",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not out_path.exists():
        # Fallback without heavy MCI interpolation if ffmpeg errors
        fallback_vf = (
            f"fps={target_fps},"
            f"scale={target_width}:{target_height}:flags=lanczos:force_original_aspect_ratio=increase,"
            f"crop={target_width}:{target_height},unsharp=5:5:0.45,setsar=1,format=yuv420p"
        )
        cmd[4] = fallback_vf
        proc2 = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc2.returncode != 0:
            raise RuntimeError(f"HD enhancement failed: {proc2.stderr[-500:]}")
    return out_path


def generate_local_animatediff_video(
    prompt: str,
    negative_prompt: str = "bad quality, blurry, distorted, flicker, watermark, deformed",
    variant: str = "lightning",
    base_style: str = "cinema",
    init_image_path: Optional[Path] = None,
    motion: str = "zoom_in",
    strength: float = 0.72,
    seamless_loop: bool = True,
    num_frames: int = 12,
    steps: Optional[int] = None,
    width: int = 448,
    height: int = 256,
    fps: int = 8,
    target_width: int = 1280,
    target_height: int = 720,
    smooth_to_24fps: bool = True,
    seed: Optional[int] = None,
    out_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Generate true local AI diffusion video using AnimateDiff-Lightning (automatically
    selecting MistoonAnime V2 for anime/cartoon styles or Realistic Vision V5.1 for cinema),
    supporting approved Storyboard image-to-video conditioning + seamless loop + 24fps HD.
    """
    import torch

    prompt = prompt.strip()
    if not prompt:
        raise ValueError("Video prompt cannot be empty.")

    w = max(256, min(640, (int(width) // 8) * 8))
    h = max(256, min(640, (int(height) // 8) * 8))
    frames_n = max(8, min(24, int(num_frames)))
    use_lightning = variant != "classic"
    n_steps = steps if steps is not None else (8 if use_lightning else 15)
    n_steps = max(4, min(30, int(n_steps)))
    use_v2v = bool(use_lightning and init_image_path is not None and init_image_path.exists())
    use_anime_base = (base_style or "").strip().lower() in ("anime", "ghibli", "cartoon", "pixar_3d", "mistoon-anime")
    guidance = 1.0 if (use_lightning and use_v2v) else (1.5 if use_lightning else 7.0)

    if use_lightning:
        key = f"animatediff-lightning-{'anime' if use_anime_base else 'real'}-{'v2v' if use_v2v else 't2v'}"
        loader = lambda: _load_animatediff_lightning(base_style=base_style, video_to_video=use_v2v)
    else:
        key = "animatediff-classic"
        loader = _load_animatediff_classic

    if out_path is None:
        out_path = VIDEO_OUT_DIR / f"anim_{uuid.uuid4().hex[:10]}.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    def _infer(pipe: Any) -> Dict[str, Any]:
        actual_seed = seed if seed is not None else int(torch.randint(0, 2**31 - 1, (1,)).item())
        gen = torch.Generator(device="cpu").manual_seed(int(actual_seed))

        if use_v2v and init_image_path is not None:
            init_frames = _build_init_motion_frames(init_image_path, w, h, frames_n, motion=motion)
            output = pipe(
                video=init_frames,
                prompt=prompt,
                negative_prompt=negative_prompt,
                strength=max(0.45, min(0.85, float(strength))),
                num_inference_steps=n_steps,
                guidance_scale=guidance,
                width=w,
                height=h,
                generator=gen,
                decode_chunk_size=2,
            )
        else:
            output = pipe(
                prompt=prompt,
                negative_prompt=negative_prompt,
                num_frames=frames_n,
                guidance_scale=guidance,
                num_inference_steps=n_steps,
                width=w,
                height=h,
                generator=gen,
                decode_chunk_size=2,
            )
        frames = list(output.frames[0])
        if seamless_loop and len(frames) >= 6:
            # Smooth forward-back loop eliminates backward jump when repeated across 5-8s shots
            frames = frames + list(reversed(frames[1:-1]))

        raw_mp4 = out_path.with_name(f"{out_path.stem}_raw.mp4")
        writer = imageio.get_writer(str(raw_mp4), fps=fps, codec="libx264", pixelformat="yuv420p")
        try:
            for fr in frames:
                arr = np.asarray(fr)
                if np.isnan(arr).any():
                    arr = np.nan_to_num(arr, nan=0).astype(np.uint8)
                writer.append_data(arr)
        finally:
            writer.close()

        if smooth_to_24fps:
            enhance_video_hd(
                raw_mp4,
                out_path,
                target_width=target_width,
                target_height=target_height,
                target_fps=24,
                optical_flow=True,
            )
            raw_mp4.unlink(missing_ok=True)
        else:
            raw_mp4.replace(out_path)

        base_label = "MistoonAnime V2" if use_anime_base else "Realistic Vision V5.1"
        return {
            "file_path": str(out_path),
            "filename": out_path.name,
            "width": target_width if smooth_to_24fps else w,
            "height": target_height if smooth_to_24fps else h,
            "gen_width": w,
            "gen_height": h,
            "frames": len(frames),
            "seed": actual_seed,
            "duration_sec": round(len(frames) / float(fps), 2),
            "model": (
                f"AnimateDiff-Lightning 8-Step ({base_label}{' I2V' if use_v2v else ''})"
                if use_lightning
                else "AnimateDiff v1.5.2 (DreamShaper 8)"
            ),
        }

    return gpu_slot.run_locked(key, loader, _infer)


def _load_subtitle_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        r"C:\Windows\Fonts\NirmalaB.ttf",
        r"C:\Windows\Fonts\Nirmala.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _render_subtitle_wpf(text: str, width: int, height: int, out_png: Path) -> bool:
    """Use Windows WPF FormattedText + Nirmala UI for crisp Devanagari & English shaping."""
    txt_file = out_png.with_suffix(".sub.txt")
    ps_file = out_png.with_suffix(".sub.ps1")
    try:
        txt_file.write_text(text.strip(), encoding="utf-8")
        font_size = max(24, int(height * 0.040))
        ps_code = f"""
Add-Type -AssemblyName PresentationCore,PresentationFramework,WindowsBase
$txt = [System.IO.File]::ReadAllText('{str(txt_file)}', [System.Text.Encoding]::UTF8)
$dv = New-Object System.Windows.Media.DrawingVisual
$dc = $dv.RenderOpen()
$ff = New-Object System.Windows.Media.FontFamily('Nirmala UI')
$tf = New-Object System.Windows.Media.Typeface($ff, [System.Windows.FontStyles]::Normal, [System.Windows.FontWeights]::SemiBold, [System.Windows.FontStretches]::Normal)
$ci = [System.Globalization.CultureInfo]::GetCultureInfo('hi-IN')
$white = New-Object System.Windows.Media.SolidColorBrush([System.Windows.Media.Color]::FromArgb(255, 248, 250, 252))
$shadow = New-Object System.Windows.Media.SolidColorBrush([System.Windows.Media.Color]::FromArgb(220, 0, 0, 0))
$ft = New-Object System.Windows.Media.FormattedText($txt, $ci, [System.Windows.FlowDirection]::LeftToRight, $tf, {font_size}, $white, 1.0)
$ft.TextAlignment = [System.Windows.TextAlignment]::Center
$ft.MaxTextWidth = {int(width * 0.80)}
$ftSh = New-Object System.Windows.Media.FormattedText($txt, $ci, [System.Windows.FlowDirection]::LeftToRight, $tf, {font_size}, $shadow, 1.0)
$ftSh.TextAlignment = [System.Windows.TextAlignment]::Center
$ftSh.MaxTextWidth = {int(width * 0.80)}
$boxW = [Math]::Min({width - 40}, $ft.WidthIncludingTrailingWhitespace + 52)
$boxH = $ft.Height + 28
$x0 = ({width} - $boxW) / 2.0
$y0 = {height} - $boxH - {int(height * 0.06)}
$bg = New-Object System.Windows.Media.SolidColorBrush([System.Windows.Media.Color]::FromArgb(190, 10, 12, 18))
$pen = New-Object System.Windows.Media.Pen((New-Object System.Windows.Media.SolidColorBrush([System.Windows.Media.Color]::FromArgb(65, 255, 255, 255))), 1.5)
$dc.DrawRoundedRectangle($bg, $pen, (New-Object System.Windows.Rect($x0, $y0, $boxW, $boxH)), 14, 14)
$tx = ({width} - $ft.MaxTextWidth) / 2.0
$ty = $y0 + 14
$dc.DrawText($ftSh, (New-Object System.Windows.Point(($tx + 1.5), ($ty + 1.5))))
$dc.DrawText($ft, (New-Object System.Windows.Point($tx, $ty)))
$dc.Close()
$rtb = New-Object System.Windows.Media.Imaging.RenderTargetBitmap({width}, {height}, 96, 96, [System.Windows.Media.PixelFormats]::Pbgra32)
$rtb.Render($dv)
$enc = New-Object System.Windows.Media.Imaging.PngBitmapEncoder
$enc.Frames.Add([System.Windows.Media.Imaging.BitmapFrame]::Create($rtb))
$fs = [System.IO.File]::OpenWrite('{str(out_png)}')
$enc.Save($fs)
$fs.Close()
"""
        ps_file.write_text(ps_code, encoding="utf-8")
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_file)],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        return proc.returncode == 0 and out_png.exists() and out_png.stat().st_size > 100
    except Exception:
        return False
    finally:
        txt_file.unlink(missing_ok=True)
        ps_file.unlink(missing_ok=True)


def _render_subtitle_overlay(text: str, width: int, height: int, out_png: Path) -> Path:
    """Render a crisp semi-transparent subtitle bar PNG (supports Hindi/Devanagari + English)."""
    if _render_subtitle_wpf(text, width, height, out_png):
        return out_png

    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font = _load_subtitle_font(max(24, int(height * 0.042)))

    words = text.strip().split()
    lines: List[str] = []
    cur = ""
    max_w = int(width * 0.82)
    for w in words:
        test = (cur + " " + w).strip()
        bbox = draw.textbbox((0, 0), test, font=font)
        if bbox[2] - bbox[0] <= max_w or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    lines = lines[:3]

    line_heights, line_widths = [], []
    for ln in lines:
        b = draw.textbbox((0, 0), ln, font=font)
        line_widths.append(b[2] - b[0])
        line_heights.append(b[3] - b[1])

    pad_x, pad_y, gap = 26, 14, 8
    box_w = max(line_widths, default=100) + pad_x * 2
    box_h = sum(line_heights) + gap * max(0, len(lines) - 1) + pad_y * 2
    x0 = (width - box_w) // 2
    y0 = height - box_h - int(height * 0.06)

    draw.rounded_rectangle(
        [x0, y0, x0 + box_w, y0 + box_h],
        radius=16,
        fill=(10, 12, 18, 185),
        outline=(255, 255, 255, 45),
        width=2,
    )

    cy = y0 + pad_y
    for idx, ln in enumerate(lines):
        lx = (width - line_widths[idx]) // 2
        draw.text((lx + 1, cy + 1), ln, font=font, fill=(0, 0, 0, 220))
        draw.text((lx, cy), ln, font=font, fill=(248, 250, 252, 255))
        cy += line_heights[idx] + gap

    img.save(str(out_png))
    return out_png


def _run_clip_with_optional_subtitle(
    base_inputs: List[str],
    base_vf: str,
    duration_sec: float,
    width: int,
    height: int,
    subtitle: Optional[str],
    out_path: Path,
) -> Path:
    """Shared FFmpeg clip encoder with optional transparent WPF subtitle overlay."""
    ffmpeg = get_ffmpeg_path()
    inputs = list(base_inputs)
    sub_png: Optional[Path] = None

    if subtitle and subtitle.strip():
        sub_png = out_path.with_suffix(".sub.png")
        _render_subtitle_overlay(subtitle.strip(), width, height, sub_png)
        inputs.extend(["-loop", "1", "-i", str(sub_png)])
        filter_args = [
            "-filter_complex",
            f"[0:v]{base_vf}[bg];[bg][1:v]overlay=0:0:shortest=1,format=yuv420p[v]",
            "-map",
            "[v]",
        ]
    else:
        filter_args = ["-vf", base_vf]

    cmd = [
        ffmpeg,
        "-y",
        *inputs,
        *filter_args,
        "-t",
        f"{duration_sec:.3f}",
        "-an",
        "-threads",
        "4",
        "-c:v",
        "libx264",
        "-profile:v",
        "high",
        "-preset",
        "medium",
        "-crf",
        "17",
        "-pix_fmt",
        "yuv420p",
        str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if sub_png is not None:
        sub_png.unlink(missing_ok=True)
    if proc.returncode != 0:
        raise RuntimeError(f"Clip render failed: {proc.stderr[-600:]}")
    return out_path


def animate_image_ken_burns(
    image_path: Path,
    duration_sec: float = 5.0,
    width: int = 1280,
    height: int = 720,
    fps: int = 30,
    motion: str = "zoom_in",
    subtitle: Optional[str] = None,
    out_path: Optional[Path] = None,
) -> Path:
    """Turn an AI keyframe into a crisp 30fps HD motion clip with eased camera movement."""
    if out_path is None:
        out_path = VIDEO_OUT_DIR / f"clip_{uuid.uuid4().hex[:10]}.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    frames = max(30, int(round(duration_sec * fps)))
    up_w, up_h = width * 2, height * 2

    if motion == "zoom_out":
        z_expr = f"max(1.16-0.16*sin(PI*on/(2*{frames})),1.0)"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    elif motion == "pan_right":
        z_expr = "1.14"
        x_expr = f"(iw-iw/zoom)*0.5*(1-cos(PI*on/{frames}))"
        y_expr = "ih/2-(ih/zoom/2)"
    elif motion == "pan_left":
        z_expr = "1.14"
        x_expr = f"(iw-iw/zoom)*(1-0.5*(1-cos(PI*on/{frames})))"
        y_expr = "ih/2-(ih/zoom/2)"
    else:
        z_expr = f"min(1.0+0.16*sin(PI*on/(2*{frames})),1.16)"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"

    base_vf = (
        f"scale={up_w}:{up_h}:flags=lanczos:force_original_aspect_ratio=increase,"
        f"crop={up_w}:{up_h},"
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={frames}:s={width}x{height}:fps={fps},"
        f"unsharp=5:5:0.45:5:5:0.0,"
        f"eq=contrast=1.04:saturation=1.05,"
        f"format=yuv420p"
    )
    return _run_clip_with_optional_subtitle(
        ["-loop", "1", "-i", str(image_path)],
        base_vf,
        duration_sec,
        width,
        height,
        subtitle,
        out_path,
    )


def fit_clip_to_duration(
    clip_path: Path,
    duration_sec: float,
    width: int = 1280,
    height: int = 720,
    fps: int = 30,
    subtitle: Optional[str] = None,
    out_path: Optional[Path] = None,
) -> Path:
    """Loop/trim an AI video clip to match a scene duration and upscale cleanly to HD."""
    if out_path is None:
        out_path = VIDEO_OUT_DIR / f"fit_{uuid.uuid4().hex[:10]}.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    base_vf = (
        f"scale={width}:{height}:flags=lanczos:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},fps={fps},unsharp=5:5:0.4:5:5:0.0,setsar=1,format=yuv420p"
    )
    return _run_clip_with_optional_subtitle(
        ["-stream_loop", "-1", "-i", str(clip_path)],
        base_vf,
        duration_sec,
        width,
        height,
        subtitle,
        out_path,
    )


def extract_last_frame(clip_path: Path, out_png: Path) -> Path:
    """Extract the final frame of a video clip for seamless I2V shot chaining."""
    ffmpeg = get_ffmpeg_path()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-sseof",
        "-0.15",
        "-i",
        str(clip_path),
        "-frames:v",
        "1",
        str(out_png),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not out_png.exists():
        raise RuntimeError(f"Failed to extract last frame: {proc.stderr[-400:]}")
    return out_png


def _probe_duration_sec(video_path: Path) -> float:
    ffmpeg = get_ffmpeg_path()
    proc = subprocess.run(
        [ffmpeg, "-i", str(video_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr)
    if not m:
        return 4.0
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def mux_video_and_audio(
    clip_paths: List[Path],
    audio_path: Optional[Path] = None,
    width: int = 1280,
    height: int = 720,
    fps: int = 30,
    transition: str = "dissolve",
    transition_dur: float = 0.6,
    out_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Combine clips with seamless xfade transitions (or cut) and mux HD audio.
    """
    if not clip_paths:
        raise ValueError("No video clips provided.")

    ffmpeg = get_ffmpeg_path()
    if out_path is None:
        out_path = VIDEO_OUT_DIR / f"final_{uuid.uuid4().hex[:10]}.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    inputs: List[str] = []
    v_filters: List[str] = []
    durations: List[float] = []
    for idx, clip in enumerate(clip_paths):
        inputs.extend(["-i", str(clip)])
        durations.append(_probe_duration_sec(clip))
        v_filters.append(
            f"[{idx}:v]scale={width}:{height}:flags=lanczos:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},fps={fps},settb=AVTB,setsar=1,format=yuv420p[v{idx}]"
        )

    if len(clip_paths) == 1:
        v_filters.append("[v0]copy[vcat]")
    elif transition == "cut" or transition_dur <= 0:
        labels = "".join(f"[v{i}]" for i in range(len(clip_paths)))
        v_filters.append(f"{labels}concat=n={len(clip_paths)}:v=1:a=0[vcat]")
    else:
        t_dur = max(0.2, min(1.5, float(transition_dur)))
        prev_label = "[v0]"
        acc_dur = durations[0]
        for idx in range(1, len(clip_paths)):
            step_fade = min(t_dur, max(0.2, min(acc_dur, durations[idx]) * 0.4))
            offset = max(0.1, acc_dur - step_fade)
            out_lbl = "[vcat]" if idx == len(clip_paths) - 1 else f"[vx{idx}]"
            v_filters.append(
                f"{prev_label}[v{idx}]xfade=transition={transition}:duration={step_fade:.3f}:offset={offset:.3f}{out_lbl}"
            )
            prev_label = out_lbl
            acc_dur = offset + durations[idx]

    v_filters.append("[vcat]format=yuv420p[vout]")

    cmd = [
        ffmpeg,
        "-y",
        *inputs,
    ]
    if audio_path and audio_path.exists():
        audio_idx = len(clip_paths)
        cmd.extend(["-i", str(audio_path)])
        cmd.extend(
            [
                "-filter_complex",
                ";".join(v_filters),
                "-map",
                "[vout]",
                "-map",
                f"{audio_idx}:a",
                "-threads",
                "4",
                "-c:v",
                "libx264",
                "-profile:v",
                "high",
                "-pix_fmt",
                "yuv420p",
                "-preset",
                "medium",
                "-crf",
                "17",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-shortest",
                "-movflags",
                "+faststart",
                str(out_path),
            ]
        )
    else:
        cmd.extend(
            [
                "-filter_complex",
                ";".join(v_filters),
                "-map",
                "[vout]",
                "-threads",
                "4",
                "-c:v",
                "libx264",
                "-profile:v",
                "high",
                "-pix_fmt",
                "yuv420p",
                "-preset",
                "medium",
                "-crf",
                "17",
                "-movflags",
                "+faststart",
                str(out_path),
            ]
        )

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Final video mux failed: {proc.stderr[-600:]}")

    return {
        "file_path": str(out_path),
        "filename": out_path.name,
        "width": width,
        "height": height,
    }

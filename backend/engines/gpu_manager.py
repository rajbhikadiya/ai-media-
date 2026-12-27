"""
Single-slot GPU pipeline manager for 4 GB VRAM GPUs (e.g., GTX 1650).
Ensures only one heavy model sits in VRAM at a time, unloading and clearing
CUDA memory cleanly before loading a different model.
"""

from __future__ import annotations

import gc
import threading
from typing import Any, Callable, Optional


class GPUSlotManager:
    """Thread-safe lifecycle manager for local PyTorch/Diffusers pipelines."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active_key: Optional[str] = None
        self._active_pipe: Any = None

    @property
    def active_key(self) -> Optional[str]:
        return self._active_key

    def get_device_info(self) -> dict[str, Any]:
        try:
            import torch

            if torch.cuda.is_available():
                props = torch.cuda.get_device_properties(0)
                total_mb = round(props.total_memory / (1024 ** 2))
                alloc_mb = round(torch.cuda.memory_allocated(0) / (1024 ** 2))
                reserved_mb = round(torch.cuda.memory_reserved(0) / (1024 ** 2))
                return {
                    "cuda_available": True,
                    "device": "cuda",
                    "gpu_name": props.name,
                    "total_vram_mb": total_mb,
                    "allocated_vram_mb": alloc_mb,
                    "reserved_vram_mb": reserved_mb,
                    "active_model": self._active_key,
                }
            return {
                "cuda_available": False,
                "device": "cpu",
                "gpu_name": "CPU Mode",
                "total_vram_mb": 0,
                "allocated_vram_mb": 0,
                "reserved_vram_mb": 0,
                "active_model": self._active_key,
            }
        except Exception as exc:
            return {
                "cuda_available": False,
                "device": "cpu",
                "gpu_name": f"Unavailable ({exc})",
                "total_vram_mb": 0,
                "allocated_vram_mb": 0,
                "reserved_vram_mb": 0,
                "active_model": self._active_key,
            }

    def unload(self) -> None:
        """Unload active model and aggressively reclaim RAM + CUDA VRAM."""
        if self._active_pipe is not None:
            try:
                if hasattr(self._active_pipe, "to"):
                    self._active_pipe.to("cpu")
            except Exception:
                pass
            self._active_pipe = None
            self._active_key = None

        gc.collect()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                torch.cuda.ipc_collect()
        except Exception:
            pass

    def acquire(self, key: str, loader: Callable[[], Any]) -> Any:
        """
        Return cached pipeline for `key`, or unload the current pipeline
        and load `key` via `loader()`. Caller should hold lock during inference
        via `use()` to prevent concurrent GPU clashes.
        """
        if self._active_key == key and self._active_pipe is not None:
            return self._active_pipe
        self.unload()
        pipe = loader()
        self._active_key = key
        self._active_pipe = pipe
        return pipe

    def run_locked(self, key: str, loader: Callable[[], Any], fn: Callable[[Any], Any]) -> Any:
        """Serialize GPU access so simultaneous UI requests never double-allocate VRAM."""
        with self._lock:
            pipe = self.acquire(key, loader)
            try:
                return fn(pipe)
            finally:
                try:
                    import torch

                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
                except Exception:
                    pass


def retry_load(fn: Callable[[], Any], attempts: int = 4) -> Any:
    """Retry HuggingFace weight loads when transient TLS resets (WinError 10054) occur."""
    import time

    last_err: Optional[Exception] = None
    for idx in range(attempts):
        try:
            return fn()
        except Exception as exc:
            last_err = exc
            if idx < attempts - 1:
                time.sleep(2.0 * (idx + 1))
    assert last_err is not None
    raise last_err


def get_safe_diffusers_dtype():
    """GTX 16xx (Turing TU117) cards suffer fp16 NaNs in SD UNet/VAE; use fp32 + sequential offload."""
    import torch

    if not torch.cuda.is_available():
        return "cpu", torch.float32, False
    name = torch.cuda.get_device_name(0).upper()
    if "GTX 16" in name:
        return "cuda", torch.float32, True
    return "cuda", torch.float16, False


def prepare_diffusers_pipe(pipe: Any, device: str, upcast_vae: bool = False) -> Any:
    """Configure a Diffusers pipeline safely for 4 GB GTX 1650 VRAM."""
    import torch

    if device == "cuda":
        _, safe_dtype, sequential = get_safe_diffusers_dtype()
        if upcast_vae and safe_dtype == torch.float16:
            if hasattr(pipe, "upcast_vae"):
                pipe.upcast_vae()
            elif hasattr(pipe, "vae") and pipe.vae is not None:
                pipe.vae.to(dtype=torch.float32)
        if hasattr(pipe, "enable_attention_slicing"):
            pipe.enable_attention_slicing()
        if hasattr(pipe, "enable_vae_slicing"):
            pipe.enable_vae_slicing()
        elif hasattr(pipe, "vae") and hasattr(pipe.vae, "enable_slicing"):
            pipe.vae.enable_slicing()
        if sequential and hasattr(pipe, "enable_sequential_cpu_offload"):
            pipe.enable_sequential_cpu_offload()
        elif hasattr(pipe, "enable_model_cpu_offload"):
            pipe.enable_model_cpu_offload()
    else:
        pipe.to("cpu")

    if hasattr(pipe, "set_progress_bar_config"):
        pipe.set_progress_bar_config(disable=True)
    return pipe


gpu_slot = GPUSlotManager()

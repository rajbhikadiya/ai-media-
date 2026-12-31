"""Model router implementing the blueprint's Model Selection Algorithm (Section 5B)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from backend.core.model_registry import (
    MODEL_REGISTRY,
    is_model_installed,
    probe_hardware,
)
from backend.engines.prompt_enhancer import is_animation_style


def select_model(
    task_type: str,
    quality_target: str = "balanced",
    preferred_model: Optional[str] = None,
    allow_colab: bool = True,
    require_commercial_safe: bool = False,
    hardware_override: Optional[Dict[str, Any]] = None,
    installed_override: Optional[Dict[str, bool]] = None,
    style: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Select the best feasible model and execution target for a given task type.
    Inputs: task_type, quality_target, hardware, installed status, license rules.
    """
    hw = hardware_override if hardware_override is not None else probe_hardware(check_colab=allow_colab)
    gpu = hw.get("gpu") or {}
    cuda_ok = bool(gpu.get("cuda_available"))
    vram_mb = int(gpu.get("total_vram_mb") or 0)
    ram_gb = float(hw.get("ram_total_gb") or 16.0)
    colab_ok = bool(allow_colab and (hw.get("colab") or {}).get("connected"))

    candidates: List[tuple[str, Dict[str, Any]]] = []
    rejected: List[Dict[str, str]] = []

    for key, spec in MODEL_REGISTRY.items():
        if task_type not in spec.get("task_types", []):
            continue
        if require_commercial_safe and not spec.get("commercial_safe", False):
            rejected.append({"model_key": key, "reason": f"License '{spec.get('weight_license')}' excluded by commercial-safe rule"})
            continue

        installed = (
            installed_override[key]
            if (installed_override is not None and key in installed_override)
            else is_model_installed(key)
        )
        target = spec["target"]

        if target == "colab_worker":
            if not colab_ok:
                rejected.append({"model_key": key, "reason": "Colab worker offline or disallowed"})
                continue
            worker = "colab_worker"
        elif target == "local_cpu":
            if ram_gb < float(spec.get("min_ram_gb") or 0):
                rejected.append({"model_key": key, "reason": "Insufficient system RAM"})
                continue
            worker = "local_cpu"
        else:
            # local_gpu
            if not installed:
                rejected.append({"model_key": key, "reason": "Model weights not installed locally"})
                continue
            if cuda_ok:
                # GTX 1650 (4096 MB) supports sequential CPU offload for models up to 3000 MB min_vram
                fits_vram = (vram_mb >= spec["min_vram_mb"]) or (vram_mb >= 3500 and spec["min_vram_mb"] <= 3000)
                if fits_vram and ram_gb >= float(spec.get("min_ram_gb") or 0):
                    worker = "local_gpu"
                elif spec.get("supports_cpu_fallback") and ram_gb >= float(spec.get("min_ram_gb") or 0):
                    worker = "local_cpu"
                else:
                    rejected.append({"model_key": key, "reason": f"Exceeds VRAM ({vram_mb} MB < {spec['min_vram_mb']} MB)"})
                    continue
            elif spec.get("supports_cpu_fallback") and ram_gb >= float(spec.get("min_ram_gb") or 0):
                worker = "local_cpu"
            else:
                rejected.append({"model_key": key, "reason": "Requires CUDA GPU"})
                continue

        candidates.append((key, {**spec, "_worker": worker, "_installed": installed}))

    if not candidates:
        return {
            "selected_model": None,
            "target_worker": None,
            "fallback_chain": [],
            "reason": "No feasible installed model matched hardware and license constraints.",
            "rejected": rejected,
        }

    anim_style = is_animation_style(style or "")

    def _rank(item: tuple[str, Dict[str, Any]]) -> tuple[int, int, int, int, int]:
        k, sp = item
        pref_bonus = 1 if (preferred_model and k == preferred_model) else 0
        style_bonus = 1 if (anim_style and k in ("mistoon-anime", "cartoon-2d-animator", "animatediff-lightning")) else 0
        q = int(sp.get("quality_score") or 50)
        s = int(sp.get("speed_score") or 50)
        if quality_target == "fast":
            primary = s * 2 + q
        elif quality_target == "high":
            primary = q * 2 + s
        else:
            primary = q + s
        # Prefer local_gpu over CPU fallback when scores tie
        worker_bonus = 2 if sp["_worker"] == "local_gpu" else (1 if sp["_worker"] == "colab_worker" else 0)
        return (pref_bonus, style_bonus, primary, worker_bonus, -int(sp.get("min_vram_mb") or 0))

    ranked = sorted(candidates, key=_rank, reverse=True)
    best_key, best_spec = ranked[0]
    fallback_chain = [k for k, _ in ranked[1:]]

    return {
        "selected_model": best_key,
        "target_worker": best_spec["_worker"],
        "fallback_chain": fallback_chain,
        "code_license": best_spec.get("code_license", ""),
        "weight_license": best_spec.get("weight_license", ""),
        "commercial_safe": best_spec.get("commercial_safe", False),
        "reason": f"Selected {best_spec['name']} on {best_spec['_worker']} ({quality_target} profile).",
        "rejected": rejected,
    }

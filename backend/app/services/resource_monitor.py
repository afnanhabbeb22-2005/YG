"""Measured host resource telemetry and conservative throttling gates."""
from __future__ import annotations

import shutil
import subprocess
from datetime import datetime, timezone

try:
    import psutil
except Exception:
    psutil = None

from app.config import settings


class ResourceMonitor:
    def snapshot(self) -> dict:
        cpu_percent = None
        ram_percent = None
        ram_available_gb = None
        disk_free_gb = None
        process_rss_mb = None
        if psutil:
            cpu_percent = float(psutil.cpu_percent(interval=None))
            memory = psutil.virtual_memory()
            ram_percent = float(memory.percent)
            ram_available_gb = round(memory.available / 1024 ** 3, 3)
            try:
                process_rss_mb = round(psutil.Process().memory_info().rss / 1024 ** 2, 1)
            except Exception:
                process_rss_mb = None
        try:
            disk_free_gb = round(shutil.disk_usage(settings.STORAGE_ROOT).free / 1024 ** 3, 3)
        except Exception:
            disk_free_gb = None

        gpu_percent = None
        vram_percent = None
        vram_used_mb = None
        vram_total_mb = None
        try:
            result = subprocess.run(
                ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=2, check=False,
            )
            if result.returncode == 0:
                values = [value.strip() for value in result.stdout.splitlines()[0].split(",")]
                if len(values) == 3:
                    gpu_percent = float(values[0])
                    vram_used_mb = float(values[1])
                    vram_total_mb = float(values[2])
                    vram_percent = round(vram_used_mb * 100 / vram_total_mb, 2) if vram_total_mb else None
        except Exception:
            pass

        cpu_blocked = cpu_percent is not None and cpu_percent >= settings.PROCESS_CPU_MAX_PERCENT
        ram_blocked = ram_percent is not None and ram_percent >= settings.PROCESS_RAM_MAX_PERCENT
        disk_blocked = disk_free_gb is not None and disk_free_gb < settings.PROCESS_DISK_MIN_GB
        gpu_blocked = gpu_percent is not None and gpu_percent >= settings.PROCESS_GPU_MAX_PERCENT
        vram_blocked = vram_percent is not None and vram_percent >= settings.PROCESS_VRAM_MAX_PERCENT
        return {
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "cpu_percent": cpu_percent,
            "ram_percent": ram_percent,
            "ram_available_gb": ram_available_gb,
            "process_rss_mb": process_rss_mb,
            "disk_free_gb": disk_free_gb,
            "gpu_percent": gpu_percent,
            "vram_percent": vram_percent,
            "vram_used_mb": vram_used_mb,
            "vram_total_mb": vram_total_mb,
            "throttled": cpu_blocked or ram_blocked or disk_blocked or gpu_blocked or vram_blocked,
            "blocked_reasons": [
                name for name, blocked in (
                    ("cpu", cpu_blocked), ("ram", ram_blocked), ("disk", disk_blocked),
                    ("gpu", gpu_blocked), ("vram", vram_blocked),
                ) if blocked
            ],
            "telemetry_available": {
                "cpu": cpu_percent is not None,
                "ram": ram_percent is not None,
                "disk": disk_free_gb is not None,
                "gpu": gpu_percent is not None,
                "vram": vram_percent is not None,
            },
        }


resource_monitor = ResourceMonitor()

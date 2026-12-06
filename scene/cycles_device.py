"""Choose a Cycles backend after resetting the scene. Set CLEC_CYCLES_DEVICE=CPU for a CPU render."""
import os

import bpy


def configure_cycles(scene):
    scene.render.engine = "CYCLES"
    settings = scene.cycles
    settings.use_denoising = True
    if os.environ.get("CLEC_CYCLES_DEVICE", "").upper() != "CPU":
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for backend in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
            try:
                prefs.compute_device_type = backend
                devices = prefs.get_devices_for_type(backend)
            except (TypeError, RuntimeError):
                continue
            gpus = [device for device in devices if device.type == backend and device.meets_driver_requirement]
            if gpus:
                for device in devices:
                    device.use = device in gpus
                settings.device = "GPU"
                settings.denoiser = "OPTIX" if backend == "OPTIX" else "OPENIMAGEDENOISE"
                print("Cycles:", backend, ", ".join(device.name for device in gpus), flush=True)
                return backend
    settings.device = "CPU"
    settings.denoiser = "OPENIMAGEDENOISE"
    settings.denoising_use_gpu = False
    print("Cycles: CPU (OpenImageDenoise)", flush=True)
    return "CPU"

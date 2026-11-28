"""Lazy backend resolution: basic SDK use never imports bpy or private wheels."""

from ..models import BackendUnavailable


def get_backend(name="auto"):
    if not isinstance(name, str):
        if all(
            hasattr(name, key)
            for key in ("name", "inspect", "apply", "supported_actions")
        ):
            return name
        raise ValueError("backend must be a registered name or backend object")
    if name == "numpy":
        from .numpy_backend import NumpyBackend

        return NumpyBackend()
    if name == "native":
        from .native import NativeBackend

        return NativeBackend()
    if name == "blender":
        from .blender import BlenderBackend

        return BlenderBackend()
    if name != "auto":
        raise ValueError("backend must be auto, numpy, native or blender")
    for candidate in ("native", "blender", "numpy"):
        try:
            return get_backend(candidate)
        except (BackendUnavailable, ImportError):
            continue
    raise BackendUnavailable("No usable backend. Install numpy for the basic backend.")

"""Give memory the server no longer needs back to the system.

PythonAnywhere stops any process that uses more than 3 GB, and start-up
makes several throwaway copies of the study table while it cleans it.
"""

import gc


def release_memory():
    """Collect garbage, then return free heap pages to the system (glibc only; elsewhere a no-op)."""
    gc.collect()
    try:
        import ctypes
        ctypes.CDLL('libc.so.6').malloc_trim(0)
    except (OSError, AttributeError):
        pass

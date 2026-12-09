"""RAM rules shared by the chat server's RAM guard and `make fit` (no server code needed to use them)."""
import os

MIN_FREE_MB = int(os.environ.get("MIN_FREE_MB", "700"))  # keep this much RAM for the OS + apps


def ram_need_mb(size_bytes):
    """RAM a model needs once loaded: weights + runtime/KV overhead (measured ~1.1-1.25x on CPU)."""
    return int(size_bytes / 1e6 * 1.15) + 150

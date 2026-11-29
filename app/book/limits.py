"""Keep a book ingest light on a shared family PC: 2 threads, below-normal priority, the MuPDF
cache released page by page, and the peak memory measured for the report.

    bound_process()   call first, before onnxruntime / fastembed / PyMuPDF do any work
    release()         after each page (cheap) or each book (also runs the garbage collector)
    peak_mb()         peak memory of this process so far
"""

from __future__ import annotations

import gc
import os
import sys

THREADS = 2


def bound_process(threads: int = THREADS) -> None:
    for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS",
                 "ORT_NUM_THREADS", "KT_EMBED_THREADS"):
        os.environ[name] = str(threads)
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    os.environ["KT_EMBED_BATCH"] = "8"  # embedding batches: peak memory about 1 GB
    try:
        if sys.platform == "win32":
            import ctypes

            below_normal = 0x00004000
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), below_normal)
        else:
            os.nice(10)
    except Exception:  # priority is a courtesy; never fail an ingest over it
        pass


def release(full: bool = False) -> None:
    try:
        import fitz

        fitz.TOOLS.store_shrink(100)  # drop MuPDF's cached fonts, images and pages
    except Exception:
        pass
    if full:
        gc.collect()


def peak_mb() -> float:
    try:
        import psutil

        info = psutil.Process().memory_info()
        peak = getattr(info, "peak_wset", None) or getattr(info, "rss", 0)
        return round(peak / 2**20, 1)
    except Exception:
        try:
            import resource

            return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
        except Exception:
            return 0.0

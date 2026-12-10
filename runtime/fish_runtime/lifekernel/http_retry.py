# -*- coding: utf-8 -*-
"""Small bounded retry helper for raw urllib chat requests."""
from __future__ import annotations

import time
import urllib.error

RETRY_STATUS = {429, 500, 502, 503, 504}


def open_with_retry(urlopen, request, *, timeout=120, retries=2,
                    backoff=1.0, sleep=time.sleep):
    """Call urlopen, retrying transient HTTP/network errors only.

    ``urlopen`` is injected so tests can avoid network I/O. The returned
    response is not entered as a context manager here; callers own that.
    """
    last_exc = None
    for attempt in range(max(0, int(retries)) + 1):
        try:
            return urlopen(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRY_STATUS or attempt >= int(retries):
                raise
            last_exc = exc
        except urllib.error.URLError as exc:
            if attempt >= int(retries):
                raise
            last_exc = exc
        sleep(float(backoff) * (2 ** attempt))
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("retry loop exhausted without result")

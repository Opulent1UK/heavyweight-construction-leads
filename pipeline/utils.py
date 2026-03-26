"""Shared utilities: rate limiter, HTTP session with retries."""

import time
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


class RateLimiter:
    """Sliding-window rate limiter for Companies House API (600 req / 5 min)."""

    def __init__(self, max_requests=600, window_seconds=300):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.timestamps = []

    def wait_if_needed(self, status_callback=None):
        now = time.time()
        cutoff = now - self.window_seconds
        self.timestamps = [t for t in self.timestamps if t > cutoff]

        if len(self.timestamps) >= self.max_requests:
            wait_time = self.timestamps[0] - cutoff + 0.1
            if status_callback:
                status_callback(f"Rate limited — waiting {wait_time:.0f}s...")
            time.sleep(wait_time)

        self.timestamps.append(time.time())


def create_session(retries=3, backoff=1.0):
    """Create a requests Session with retry logic."""
    session = requests.Session()
    retry = Retry(
        total=retries,
        backoff_factor=backoff,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET", "HEAD"],
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update({
        "User-Agent": "HeavyweightConstructionLeads/1.0"
    })
    return session


def safe_get(session, url, params=None, auth=None, rate_limiter=None, status_callback=None, timeout=15):
    """GET request with rate limiting and error handling. Returns response or None."""
    if rate_limiter:
        rate_limiter.wait_if_needed(status_callback)
    try:
        resp = session.get(url, params=params, auth=auth, timeout=timeout)
        resp.raise_for_status()
        return resp
    except requests.RequestException:
        return None

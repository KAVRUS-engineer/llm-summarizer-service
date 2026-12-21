# app/metrics.py
import time

from prometheus_client import Counter, Gauge, Histogram

REQUESTS_TOTAL = Counter(
    "summarize_requests_total",
    "Total requests to /api/v1/summarize",
    ["status"],  # "2xx", "429", "4xx", "5xx"
)

LLM_DURATION = Histogram(
    "summarize_llm_duration_seconds",
    "Duration of LLM calls",
    buckets=(0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0),
)

CACHE_HITS = Counter("summarize_cache_hits_total", "Cache hits")
CACHE_MISSES = Counter("summarize_cache_misses_total", "Cache misses")
CACHE_HIT_RATIO = Gauge("summarize_cache_hit_ratio", "Cache hit ratio")


def observe_llm(duration: float) -> None:
    LLM_DURATION.observe(duration)


def record_cache_event(hit: bool) -> None:
    if hit:
        CACHE_HITS.inc()
    else:
        CACHE_MISSES.inc()
    total = CACHE_HITS._value.get() + CACHE_MISSES._value.get()
    CACHE_HIT_RATIO.set(CACHE_HITS._value.get() / total)

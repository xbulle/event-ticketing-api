import time

from django.core.cache import cache

VERSION_KEY = "events:list:version"


def list_cache_key(url):
    version = cache.get_or_set(VERSION_KEY, time.time_ns, timeout=None)
    return f"events:list:v{version}:{url}"


def invalidate_event_lists():
    try:
        cache.incr(VERSION_KEY)
    except ValueError:
        cache.set(VERSION_KEY, time.time_ns(), timeout=None)

"""Match scoring (filled in during phase 4)."""
_profile_cache: dict = {}


def invalidate_profile_cache() -> None:
    _profile_cache.clear()

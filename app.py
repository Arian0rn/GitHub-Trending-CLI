import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

CACHE_TTL_SECONDS = 6 * 60 * 60

DURATION_DAYS = {"day": 1, "week": 7, "month": 30, "year": 365}


class GitHubRequestError(Exception):
    pass


def cache_path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache.json")


def _load_cache():
    try:
        with open(cache_path(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_cache(cache):
    cutoff = time.time() - 2 * CACHE_TTL_SECONDS
    stale = [
        key for key, entry in cache.items()
        if isinstance(entry, dict) and entry.get("fetched_at", 0) < cutoff
    ]
    for key in stale:
        del cache[key]
    try:
        with open(cache_path(), "w", encoding="utf-8") as f:
            json.dump(cache, f)
    except OSError:
        pass


def duration_to_date(unit, today=None):
    if unit not in DURATION_DAYS:
        raise ValueError(
            f"Unknown duration unit: {unit!r}. Choose from {sorted(DURATION_DAYS)}."
        )
    today = today or datetime.now(timezone.utc).date()
    return (today - timedelta(days=DURATION_DAYS[unit])).isoformat()


def _request_repos(limit, cutoff):
    url = "https://api.github.com/search/repositories"
    params = {
        "q": f"stars:>1 created:>={cutoff}",
        "sort": "stars",
        "order": "desc",
        "per_page": limit
    }
    try:
        response = requests.get(url, params=params, timeout=10)
        response.raise_for_status()
    except requests.RequestException as error:
        raise GitHubRequestError(f"Request error: {error}") from error

    try:
        data = response.json()
    except ValueError as error:
        raise GitHubRequestError("Unable to decode response from GitHub.") from error

    return [
        {
            "full_name": item["full_name"],
            "description": item.get("description"),
            "stargazers_count": item.get("stargazers_count", 0),
            "language": item.get("language"),
        }
        for item in data.get("items", [])
    ]


def fetch_trending_repos(limit, duration, refresh=False, ttl=CACHE_TTL_SECONDS):
    cutoff = duration_to_date(duration)
    key = f"{limit}|{duration}|{cutoff}"
    cache = _load_cache()
    entry = cache.get(key)
    cached = entry.get("repos") if isinstance(entry, dict) else None
    if not refresh and cached is not None and time.time() - entry.get("fetched_at", 0) < ttl:
        return cached

    repos = _request_repos(limit, cutoff)
    cache[key] = {"fetched_at": time.time(), "repos": repos}
    _save_cache(cache)
    return repos


def positive_limit(value):
    try:
        value = int(value)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError(f"Limit must be an integer, got {value!r}")
    if not 1 <= value <= 100:
        raise argparse.ArgumentTypeError(f"Limit must be between 1 and 100, got {value}")
    return value


def build_parser():
    parser = argparse.ArgumentParser(description="Fetch trending GitHub repositories.")
    parser.add_argument(
        "--duration",
        choices=["day", "week", "month", "year"],
        default="week",
        help="Time range for trending repos (default: week)",
    )
    parser.add_argument(
        "--limit",
        type=positive_limit,
        default=10,
        help="Number of repositories to display (1-100, default: 10)",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Bypass the cache and fetch from GitHub",
    )
    return parser


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args()

    try:
        repos = fetch_trending_repos(limit=args.limit, duration=args.duration, refresh=args.refresh)
    except GitHubRequestError as error:
        print(str(error))
        raise SystemExit(1)

    for repo in repos:
        stars = repo["stargazers_count"]
        language = repo.get("language") or "N/A"
        description = repo.get("description") or "No description"
        print(f"{repo['full_name']} ({stars} stars, {language})")
        print(f"  {description}")

if __name__ == "__main__":
    main()

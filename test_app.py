import argparse
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

import requests

import app


class DurationToDateTest(unittest.TestCase):

    def test_maps_units_to_cutoff(self):
        from datetime import date
        today = date(2026, 8, 12)
        self.assertEqual(app.duration_to_date("day", today), "2026-08-11")
        self.assertEqual(app.duration_to_date("week", today), "2026-08-05")
        self.assertEqual(app.duration_to_date("month", today), "2026-07-13")
        self.assertEqual(app.duration_to_date("year", today), "2025-08-12")

    def test_unknown_unit_raises_value_error(self):
        with self.assertRaises(ValueError):
            app.duration_to_date("decade")

    def test_default_today_uses_utc_clock(self):
        result = app.duration_to_date("day")
        self.assertRegex(result, r"^\d{4}-\d{2}-\d{2}$")


class FetchTrendingReposTest(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.cache_file = os.path.join(self.tmpdir.name, ".cache.json")
        patcher = mock.patch.object(app, "cache_path", return_value=self.cache_file)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmpdir.cleanup)
        self.cutoff_patcher = mock.patch.object(app, "duration_to_date", return_value="2026-08-05")
        self.cutoff_patcher.start()
        self.addCleanup(self.cutoff_patcher.stop)

    def _fake_response(self, payload):
        response = mock.Mock()
        response.json.return_value = payload
        return response

    def test_returns_repo_details(self):
        response = self._fake_response({
            "items": [{
                "full_name": "org/repo-a",
                "description": "Build stuff",
                "stargazers_count": 123,
                "language": "Python",
            }]
        })
        with mock.patch("app.requests.get", return_value=response):
            result = app.fetch_trending_repos(limit=10, duration="week")

        self.assertEqual(result, [{
            "full_name": "org/repo-a",
            "description": "Build stuff",
            "stargazers_count": 123,
            "language": "Python",
        }])

    def test_sends_correct_params(self):
        response = self._fake_response({"items": []})
        with mock.patch("app.requests.get", return_value=response) as get:
            app.fetch_trending_repos(limit=7, duration="week")

        get.assert_called_once_with(
            "https://api.github.com/search/repositories",
            params={
                "q": "stars:>1 created:>=2026-08-05",
                "sort": "stars",
                "order": "desc",
                "per_page": 7,
            },
            timeout=10,
        )

    def test_missing_optional_fields_default(self):
        response = self._fake_response({
            "items": [{"full_name": "org/repo-a"}]
        })
        with mock.patch("app.requests.get", return_value=response):
            result = app.fetch_trending_repos(limit=10, duration="week")

        self.assertEqual(result[0]["description"], None)
        self.assertEqual(result[0]["stargazers_count"], 0)
        self.assertEqual(result[0]["language"], None)

    def test_raises_on_request_error(self):
        with mock.patch(
            "app.requests.get", side_effect=requests.RequestException("boom")
        ):
            with self.assertRaises(app.GitHubRequestError):
                app.fetch_trending_repos(limit=10, duration="week")

    def test_raises_on_invalid_json(self):
        response = mock.Mock()
        response.json.side_effect = ValueError("no json")
        with mock.patch("app.requests.get", return_value=response):
            with self.assertRaises(app.GitHubRequestError):
                app.fetch_trending_repos(limit=10, duration="week")

    def test_returns_empty_when_items_missing(self):
        response = self._fake_response({})
        with mock.patch("app.requests.get", return_value=response):
            result = app.fetch_trending_repos(limit=10, duration="week")

        self.assertEqual(result, [])

    def test_second_call_hits_cache(self):
        response = self._fake_response({
            "items": [{"full_name": "org/repo-a", "stargazers_count": 1}]
        })
        with mock.patch("app.requests.get", return_value=response) as get:
            first = app.fetch_trending_repos(limit=10, duration="week")
            second = app.fetch_trending_repos(limit=10, duration="week")

        self.assertEqual(first, second)
        self.assertEqual(get.call_count, 1)
        self.assertTrue(os.path.exists(self.cache_file))

    def test_expired_cache_refetches(self):
        response = self._fake_response({
            "items": [{"full_name": "org/repo-a", "stargazers_count": 1}]
        })
        with mock.patch("app.requests.get", return_value=response) as get:
            app.fetch_trending_repos(limit=10, duration="week")
            with open(self.cache_file, encoding="utf-8") as f:
                cache = json.load(f)
            for entry in cache.values():
                entry["fetched_at"] = app.time.time() - 10 ** 7
            with open(self.cache_file, "w", encoding="utf-8") as f:
                json.dump(cache, f)
            app.fetch_trending_repos(limit=10, duration="week")

        self.assertEqual(get.call_count, 2)

    def test_forced_refresh_bypasses_cache(self):
        response = self._fake_response({
            "items": [{"full_name": "org/repo-a", "stargazers_count": 1}]
        })
        with mock.patch("app.requests.get", return_value=response) as get:
            app.fetch_trending_repos(limit=10, duration="week")
            app.fetch_trending_repos(limit=10, duration="week", refresh=True)

        self.assertEqual(get.call_count, 2)

    def test_cache_keyed_by_limit_and_duration(self):
        response = self._fake_response({
            "items": [{"full_name": "org/repo-a", "stargazers_count": 1}]
        })
        with mock.patch("app.requests.get", return_value=response) as get:
            app.fetch_trending_repos(limit=10, duration="week")
            app.fetch_trending_repos(limit=10, duration="month")

        self.assertEqual(get.call_count, 2)

    def test_corrupt_cache_file_is_ignored(self):
        with open(self.cache_file, "w", encoding="utf-8") as f:
            f.write("not json{")
        response = self._fake_response({
            "items": [{"full_name": "org/repo-a", "stargazers_count": 1}]
        })
        with mock.patch("app.requests.get", return_value=response):
            result = app.fetch_trending_repos(limit=10, duration="week")

        self.assertEqual(result[0]["full_name"], "org/repo-a")

    def test_malformed_cache_entry_is_ignored(self):
        with open(self.cache_file, "w", encoding="utf-8") as f:
            json.dump({"10|week|2026-08-05": 5}, f)
        response = self._fake_response({
            "items": [{"full_name": "org/repo-a", "stargazers_count": 1}]
        })
        with mock.patch("app.requests.get", return_value=response):
            result = app.fetch_trending_repos(limit=10, duration="week")

        self.assertEqual(result[0]["full_name"], "org/repo-a")

    def test_cache_entry_missing_repos_is_ignored(self):
        with open(self.cache_file, "w", encoding="utf-8") as f:
            json.dump({"10|week|2026-08-05": {"fetched_at": 10 ** 9}}, f)
        response = self._fake_response({
            "items": [{"full_name": "org/repo-a", "stargazers_count": 1}]
        })
        with mock.patch("app.requests.get", return_value=response):
            result = app.fetch_trending_repos(limit=10, duration="week")

        self.assertEqual(result[0]["full_name"], "org/repo-a")

    def test_failure_is_not_cached(self):
        with mock.patch(
            "app.requests.get", side_effect=requests.RequestException("boom")
        ):
            with self.assertRaises(app.GitHubRequestError):
                app.fetch_trending_repos(limit=10, duration="week")

        self.assertFalse(os.path.exists(self.cache_file))

    def test_save_prunes_stale_entries(self):
        response = self._fake_response({
            "items": [{"full_name": "org/repo-a", "stargazers_count": 1}]
        })
        with open(self.cache_file, "w", encoding="utf-8") as f:
            json.dump({
                "10|week|2020-01-01": {"fetched_at": 0, "repos": []},
                "10|week|2026-08-05": {"fetched_at": 0, "repos": []},
            }, f)
        with mock.patch("app.requests.get", return_value=response):
            app.fetch_trending_repos(limit=10, duration="week")

        with open(self.cache_file, encoding="utf-8") as f:
            cache = json.load(f)
        self.assertNotIn("10|week|2020-01-01", cache)
        self.assertIn("10|week|2026-08-05", cache)


class PositiveLimitTest(unittest.TestCase):

    def test_accepts_valid_limit(self):
        self.assertEqual(app.positive_limit("50"), 50)

    def test_rejects_zero(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            app.positive_limit("0")

    def test_rejects_negative(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            app.positive_limit("-3")

    def test_rejects_above_max(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            app.positive_limit("101")

    def test_rejects_non_integer(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            app.positive_limit("abc")


class ParserTest(unittest.TestCase):

    def test_defaults(self):
        args = app.build_parser().parse_args([])
        self.assertEqual(args.duration, "week")
        self.assertEqual(args.limit, 10)
        self.assertFalse(args.refresh)

    def test_invalid_duration_rejected(self):
        with self.assertRaises(SystemExit):
            app.build_parser().parse_args(["--duration", "decade"])


class MainTest(unittest.TestCase):

    @mock.patch("app.fetch_trending_repos", side_effect=app.GitHubRequestError("boom"))
    def test_exits_nonzero_on_request_error(self, _):
        with mock.patch.object(sys, "argv", ["app"]), \
             mock.patch.object(sys, "stdout", mock.Mock()):
            with self.assertRaises(SystemExit) as ctx:
                app.main()

        self.assertEqual(ctx.exception.code, 1)

    @mock.patch("app.fetch_trending_repos", return_value=[
        {"full_name": "org/repo-a", "stargazers_count": 123,
         "language": "Python", "description": "Build stuff"},
        {"full_name": "org/repo-b", "stargazers_count": 5,
         "language": None, "description": None},
    ])
    def test_prints_repo_lines_on_success(self, _):
        lines = []
        stdout = mock.Mock()
        stdout.write.side_effect = lines.append
        with mock.patch.object(sys, "argv", ["app"]), \
             mock.patch.object(sys, "stdout", stdout):
            app.main()

        printed = "".join(lines)
        self.assertIn("org/repo-a (123 stars, Python)\n  Build stuff\n", printed)
        self.assertIn("org/repo-b (5 stars, N/A)\n  No description\n", printed)


if __name__ == "__main__":
    unittest.main()

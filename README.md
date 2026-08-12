# GitHub-Trending-CLI

CLI application that talks to the GitHub API and shows trending repositories.

Project repository: <https://github.com/Arian0rn/GitHub-Trending-CLI>
Project roadmap: <https://roadmap.sh/projects/github-trending-cli>

## Requirements

- Python 3.8+
- [requests](https://pypi.org/project/requests/)

## Installation

```bash
pip install requests
```

No API token required — public repositories only.

## Usage

```bash
python app.py [--duration day|week|month|year] [--limit N] [--refresh]
```

Examples:

```bash
# Top 10 trending repos from the last week (defaults)
python app.py

# Top 20 trending repos from the last month
python app.py --duration month --limit 20

# Top 5 trending repos from the last day
python app.py --duration day --limit 5
```

## Options

| Option       | Description                                 | Default |
|--------------|---------------------------------------------|---------|
| `--duration` | Time range: `day`, `week`, `month`, `year`  | `week`  |
| `--limit`    | Number of repositories to display (1-100)   | `10`    |
| `--refresh`  | Bypass the cache and fetch fresh from GitHub| off     |

## Output

For each repository the CLI prints the name, star count, primary language,
and description, e.g.:

```
codecrafters-io/build-your-own-x (316284 stars, Markdown)
  Master programming by recreating your favorite technologies from scratch.
```

## Error handling

- Invalid `--duration` or out-of-range `--limit` values fail with a usage error.
- Network errors and undecodable responses print an error message and exit with
  a non-zero status code.
- A corrupted local cache file is ignored silently.

## Caching

Results are cached in `.cache.json` (next to `app.py`) for 6 hours, keyed by
limit, duration, and the computed cutoff date. Use `--refresh` to force a live
fetch. Entries older than 12 hours are pruned automatically on save.

## Tests

```bash
python -m unittest test_app -v
```

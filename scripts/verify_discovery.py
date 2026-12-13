"""Explicit real-source smoke check. Never reads candidate data."""

import os
from urllib.parse import urlsplit

from backend.discovery.fetch import PublicFetchError, fetch_public_url
from backend.discovery.sources import parse_source

SOURCES = (
    ("greenhouse", "https://boards-api.greenhouse.io/v1/boards/greenhouse/jobs?content=true",
     "https://greenhouse.com"),
    ("lever", "https://api.lever.co/v0/postings/wealthsimple?mode=json&limit=5", "https://wealthsimple.com"),
    ("ashby", "https://api.ashbyhq.com/posting-api/job-board/linear?includeCompensation=true", "https://linear.app"),
)


def main():
    if os.getenv("CAREERREACH_LIVE_RESEARCH") != "1":
        raise SystemExit("Set CAREERREACH_LIVE_RESEARCH=1 to run the public-source smoke check.")
    populated = 0
    for kind, url, website in SOURCES:
        host = urlsplit(url).hostname
        try:
            page = fetch_public_url(url, allow_url=lambda candidate: urlsplit(candidate).hostname == host)
            count = len(parse_source(kind, page, {"website": website}))
        except PublicFetchError as exc:
            print(f"{kind}: {exc.code}, HTTP {exc.status or 'unknown'}")
            continue
        populated += count > 0
        print(f"{kind}: HTTP {page.status_code}, {count} public postings parsed")
    return 0 if populated >= 2 else 1


if __name__ == "__main__":
    raise SystemExit(main())

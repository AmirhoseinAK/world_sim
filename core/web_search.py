"""Web search via DuckDuckGo - free, no key."""
from __future__ import annotations

from dataclasses import dataclass

from ddgs import DDGS

from .config import SearchConfig


@dataclass
class SearchResult:
    title: str
    snippet: str
    url: str

    def to_text(self) -> str:
        return f"- {self.title}\n  {self.snippet}\n  source: {self.url}"


class WebSearch:
    def __init__(self, cfg: SearchConfig):
        self.cfg = cfg

    def search(self, query: str) -> list[SearchResult]:
        if not self.cfg.enabled:
            return []
        try:
            with DDGS() as ddgs:
                raw = list(
                    ddgs.text(
                        query,
                        region=self.cfg.region,
                        max_results=self.cfg.max_results,
                    )
                )
        except Exception as e:
            print(f"[warn] search failed: {e}")
            return []

        return [
            SearchResult(
                title=r.get("title", ""),
                snippet=r.get("body", ""),
                url=r.get("href", ""),
            )
            for r in raw
        ]

    def search_as_text(self, query: str) -> str:
        results = self.search(query)
        if not results:
            return "(no search results found)"
        return "\n".join(r.to_text() for r in results)
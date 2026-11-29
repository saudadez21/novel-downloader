#!/usr/bin/env python3
"""Fetcher for the simplified and traditional editions of Linovelib."""

from typing import Any
from urllib.parse import urlsplit

from novel_downloader.plugins.base.fetcher import GenericFetcher
from novel_downloader.plugins.registry import registrar
from novel_downloader.schemas import FetcherConfig


@registrar.register_fetcher()
class LinovelibFetcher(GenericFetcher):
    site_name = "linovelib"

    BASE_URL_MAP = {
        "simplified": "https://www.bilinovel.net",
        "traditional": "https://tw.linovelib.com",
    }
    DEFAULT_BASE_URL = BASE_URL_MAP["simplified"]
    BOOK_INFO_URL = "{base_url}/novel/{book_id}.html"
    BOOK_CATALOG_URL = "{base_url}/novel/{book_id}/catalog"
    CHAPTER_URL = "{base_url}/novel/{book_id}/{chapter_id}.html"
    HAS_SEPARATE_CATALOG = True
    USE_PAGINATED_CHAPTER = True

    def __init__(
        self,
        config: FetcherConfig,
        cookies: dict[str, str] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(config, cookies, **kwargs)
        self.BASE_URL = self._base_url
        self.IMAGE_HEADERS = {**self.IMAGE_HEADERS, "Referer": f"{self._base_url}/"}
        self._cache_dir /= urlsplit(self._base_url).netloc

    @classmethod
    def relative_chapter_url(cls, book_id: str, chapter_id: str, idx: int) -> str:
        suffix = f"_{idx}" if idx > 1 else ""
        return f"/novel/{book_id}/{chapter_id}{suffix}.html"

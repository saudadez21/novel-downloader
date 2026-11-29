from unittest.mock import AsyncMock, call

import pytest

from novel_downloader.plugins.sites.linovelib.fetcher import LinovelibFetcher
from novel_downloader.plugins.sites.linovelib.parser import LinovelibParser
from novel_downloader.schemas import FetcherConfig, ParserConfig

BOOK = """
<meta property="og:title" content="示例小說">
<meta property="og:novel:author" content="作者">
<meta property="og:url" content="https://tw.linovelib.com/novel/4990.html">
"""

CATALOG = """
<div class="catalog-volume">
  <ul>
    <li class="chapter-bar chapter-li"><a href="/novel/4990/vol_308392.html">
      <h3>示例小說 第一卷</h3>
    </a></li>
    <li><a class="volume-cover-img" href="/novel/4990/vol_308392.html">
      <img src="/placeholder.svg" data-src="/cover.jpg">
    </a></li>
    <li><a href="/novel/4990/1.html" class="chapter-li-a"><span>第一章</span></a></li>
    <li><a href="javascript:cid(1)" class="chapter-li-a">鎖定章節</a></li>
  </ul>
</div>
<div class="catalog-volume">
  <ul>
    <li class="chapter-bar chapter-li">
      <a href="/novel/4990/vol_308685.html">第二卷</a>
    </li>
    <li><a href="/novel/4990/3.html" class="chapter-li-a">第三章</a></li>
  </ul>
</div>
"""


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("locale_style", "origin"),
    [
        ("simplified", "https://www.bilinovel.net"),
        ("traditional", "https://tw.linovelib.com"),
    ],
)
async def test_fetch_book_uses_one_catalog_for_the_selected_edition(
    tmp_path, monkeypatch, locale_style, origin
):
    fetcher = LinovelibFetcher(
        FetcherConfig(locale_style=locale_style, cache_dir=str(tmp_path))
    )
    request = AsyncMock(side_effect=[BOOK, CATALOG])
    monkeypatch.setattr(fetcher, "fetch", request)

    assert await fetcher.fetch_book_info("4990") == [BOOK, CATALOG]
    assert request.await_args_list == [
        call(f"{origin}/novel/4990.html"),
        call(f"{origin}/novel/4990/catalog"),
    ]
    assert fetcher.IMAGE_HEADERS["Referer"] == f"{origin}/"
    assert fetcher._cache_dir.name == origin.removeprefix("https://")


@pytest.mark.asyncio
async def test_fetch_paginated_chapter_stays_in_the_selected_edition(monkeypatch):
    fetcher = LinovelibFetcher(
        FetcherConfig(locale_style="traditional", request_interval=0)
    )
    first = '<a href="/novel/4990/1_2.html">下一頁</a>'
    second = '<a href="/novel/4990/2.html">下一章</a>'
    request = AsyncMock(side_effect=[first, second])
    monkeypatch.setattr(fetcher, "fetch", request)

    assert await fetcher.fetch_chapter_content("4990", "1") == [first, second]
    assert request.await_args_list == [
        call("https://tw.linovelib.com/novel/4990/1.html"),
        call("https://tw.linovelib.com/novel/4990/1_2.html"),
    ]


def test_parse_catalog_keeps_volume_order_and_ignores_locked_links():
    parser = LinovelibParser(ParserConfig())

    result = parser.parse_book_info([BOOK, CATALOG])

    assert result is not None
    assert result["book_name"] == "示例小說"
    assert result["author"] == "作者"
    first, second = result["volumes"]
    assert first["volume_name"] == "第一卷"
    assert first["volume_cover"] == "https://tw.linovelib.com/cover.jpg"
    assert first["chapters"] == [
        {"title": "第一章", "url": "/novel/4990/1.html", "chapterId": "1"}
    ]
    assert second["volume_name"] == "第二卷"
    assert [chapter["chapterId"] for chapter in second["chapters"]] == ["3"]


def test_parse_paginated_text_and_reading_area_images():
    parser = LinovelibParser(ParserConfig())
    pages = [
        '<h1 id="atitle">第一章</h1><div id="acontent">'
        '<p>第一段</p><img src="/placeholder.svg" data-src="//img.example.org/1.jpg">'
        '<div id="hidden-images"><img src="//img.example.org/1.jpg">'
        '<img data-src="//img.example.org/2.jpg"></div></div>',
        '<div id="acontent"><div class="cgo"><p>站點提示</p></div><p>第二段</p></div>',
    ]

    result = parser.parse_chapter_content(pages, "1")

    assert result is not None
    assert result["title"] == "第一章"
    assert result["content"] == "第一段\n第二段"
    assert result["extra"]["resources"] == [
        {
            "type": "image",
            "url": "https://img.example.org/1.jpg",
            "paragraph_index": 1,
        },
        {
            "type": "image",
            "url": "https://img.example.org/2.jpg",
            "paragraph_index": 1,
        },
    ]

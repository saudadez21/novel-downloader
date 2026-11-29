#!/usr/bin/env python3
"""Parser for the current Linovelib catalog and chapter layouts."""

import re
from typing import Any
from urllib.parse import urljoin

from lxml import html

from novel_downloader.plugins.base.parser import BaseParser
from novel_downloader.plugins.registry import registrar
from novel_downloader.schemas import (
    BookInfoDict,
    ChapterDict,
    ChapterInfoDict,
    MediaResource,
    VolumeInfoDict,
)


@registrar.register_parser()
class LinovelibParser(BaseParser):
    site_name = "linovelib"

    _CHAPTER_LINK = re.compile(r"(?:https?://[^/]+)?/novel/\d+/(\d+)\.html(?:[?#].*)?")

    def parse_book_info(
        self, raw_pages: list[str], **kwargs: Any
    ) -> BookInfoDict | None:
        if len(raw_pages) < 2:
            return None

        book = html.fromstring(raw_pages[0])
        book_url = self._first_str(book.xpath("//meta[@property='og:url']/@content"))
        book_name = self._first_str(
            book.xpath("//meta[@property='og:novel:book_name']/@content")
        ) or self._first_str(book.xpath("//meta[@property='og:title']/@content"))
        book_cover = self._first_str(
            book.xpath("//meta[@property='og:image']/@content")
        )

        volumes: list[VolumeInfoDict] = []
        for page in raw_pages[1:]:
            catalog = html.fromstring(page)
            for group in catalog.find_class("catalog-volume"):
                chapters: list[ChapterInfoDict] = []
                for link in group.find_class("chapter-li-a"):
                    href = (link.get("href") or "").strip()
                    match = self._CHAPTER_LINK.fullmatch(href)
                    if match is None:
                        continue
                    chapters.append(
                        {
                            "title": self._norm_space(link.text_content()),
                            "url": href,
                            "chapterId": match.group(1),
                        }
                    )
                if not chapters:
                    continue

                heading = self._join_strs(
                    group.xpath(".//li[starts-with(@class, 'chapter-bar')]/a//text()")
                )
                cover = self._first_str(
                    group.xpath(".//a[@class='volume-cover-img']/img/@data-src")
                ) or self._first_str(
                    group.xpath(".//a[@class='volume-cover-img']/img/@src")
                )
                if not heading:
                    heading = self._first_str(
                        catalog.xpath("//meta[@property='og:title']/@content")
                    )
                    cover = cover or self._first_str(
                        catalog.xpath("//meta[@property='og:image']/@content")
                    )
                if book_name and heading.startswith(book_name):
                    heading = heading[len(book_name) :].lstrip(" ：:·-—") or book_name

                volume: VolumeInfoDict = {
                    "volume_name": heading or book_name,
                    "chapters": chapters,
                }
                if cover:
                    volume["volume_cover"] = urljoin(book_url, cover)
                volumes.append(volume)

        if not volumes:
            return None

        return {
            "book_name": book_name,
            "author": self._first_str(
                book.xpath("//meta[@property='og:novel:author']/@content")
            )
            or self._first_str(book.xpath("//meta[@name='author']/@content")),
            "cover_url": urljoin(book_url, book_cover) if book_cover else "",
            "serial_status": self._first_str(
                book.xpath("//meta[@property='og:novel:status']/@content")
            ),
            "word_count": self._first_str(
                book.xpath("//meta[@property='og:novel:word_count']/@content")
            )
            or self._first_str(
                book.xpath(
                    "//div[contains(@class,'nums')]/span"
                    "[contains(., '字数') or contains(., '字數')]/text()"
                ),
                replaces=[("字数：", ""), ("字數：", "")],
            ),
            "summary": self._first_str(
                book.xpath("//meta[@property='og:description']/@content")
            ),
            "update_time": self._first_str(
                book.xpath("//meta[@property='og:novel:update_time']/@content")
            )
            or self._first_str(book.xpath("//meta[@name='update']/@content")),
            "volumes": volumes,
            "extra": {},
        }

    def parse_chapter_content(
        self, raw_pages: list[str], chapter_id: str, **kwargs: Any
    ) -> ChapterDict | None:
        title = ""
        paragraphs: list[str] = []
        resources: list[MediaResource] = []

        for page in raw_pages:
            tree = html.fromstring(page)
            content = tree.xpath("//div[@id='acontent']")
            if not content:
                continue
            if not title:
                title = self._norm_space(
                    "".join(tree.xpath("//h1[@id='atitle']//text()"))
                )

            page_images: set[str] = set()
            for node in content[0].xpath(
                "./p | ./img | ./p//img | ./div[@id='hidden-images']/img"
            ):
                if node.tag == "p":
                    paragraph = self._norm_space(node.text_content())
                    if paragraph:
                        paragraphs.append(paragraph)
                else:
                    src = (node.get("data-src") or node.get("src") or "").strip()
                    if not src:
                        continue
                    url = f"https:{src}" if src.startswith("//") else src
                    # The site stages later illustrations in the hidden container.
                    if (
                        node.getparent().get("id") == "hidden-images"
                        and url in page_images
                    ):
                        continue
                    page_images.add(url)
                    resources.append(
                        {
                            "type": "image",
                            "paragraph_index": len(paragraphs),
                            "url": url,
                        }
                    )

        if not paragraphs and not resources:
            return None
        return {
            "id": chapter_id,
            "title": title,
            "content": "\n".join(paragraphs),
            "extra": {"site": self.site_name, "resources": resources},
        }

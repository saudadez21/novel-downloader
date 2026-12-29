import json
from unittest.mock import AsyncMock
from zipfile import ZipFile

import pytest
from PIL import Image

from novel_downloader.infra.persistence.chapter_storage import ChapterStorage
from novel_downloader.libs.filesystem import image_filename
from novel_downloader.plugins.sites.qidian.client import QidianClient
from novel_downloader.plugins.sites.qidian.parser import QidianParser
from novel_downloader.schemas import ClientConfig, ExporterConfig, ParserConfig

URL = "https://aigcc.yuewen.com/imgChapter/1/2/sample.webp"


def page(content):
    chapter = {"chapterName": "示例", "chapterId": "2", "content": content}
    data = {"pageContext": {"pageProps": {"pageData": {"chapterInfo": chapter}}}}
    return f'<script id="vite-plugin-ssr_pageContext">{json.dumps(data)}</script>'


@pytest.fixture
def parser(tmp_path):
    return QidianParser(ParserConfig(cache_dir=str(tmp_path)))


def test_plain_text_unchanged(parser):
    chap = parser.parse_chapter_content([page("<p>A &amp; B<p>C")], "2")
    assert chap["content"] == "A & B\nC"
    assert "resources" not in chap["extra"]


def test_images_only_and_order(parser):
    src = f'<img src="{URL}"><img src="{URL}?a=1&amp;b=2">'
    chap = parser.parse_chapter_content([page(src)], "2")
    assert chap["content"] == ""
    images = chap["extra"]["resources"]
    assert [r["paragraph_index"] for r in images] == [0, 0]
    assert [r["url"] for r in images] == [URL, URL + "?a=1&b=2"]
    txt = QidianClient("qidian")._xp_txt_chapter(None, chap)
    assert txt.splitlines()[2:4] == [URL, URL + "?a=1&b=2"]


def test_inline_text_and_multiple_boundaries(parser):
    src = f'<img src="{URL}">'
    content = f"{src}<p>First <b>part</b>{src}Next<br>Last{src}"
    chap = parser.parse_chapter_content([page(content)], "2")
    assert chap["content"] == "First part\nNext\nLast"
    assert [r["paragraph_index"] for r in chap["extra"]["resources"]] == [0, 1, 3]
    txt = QidianClient("qidian")._xp_txt_chapter(None, chap)
    assert f"{URL}\nFirst part\n{URL}\nNext\nLast\n{URL}" in txt
    assert URL not in chap["content"]


def test_ignore_other_images(parser):
    content = (
        '<p>A<img src="https://example.org/image.webp">'
        '<img src="https://aigcc.yuewen.com/other.webp"><img><p>B'
    )
    chap = parser.parse_chapter_content([page(content)], "2")
    assert chap["content"] == "A\nB"
    assert "resources" not in chap["extra"]


@pytest.mark.asyncio
async def test_inline_image_download_and_export(tmp_path, parser):
    client = QidianClient(
        "qidian",
        ClientConfig(
            raw_data_dir=str(tmp_path / "raw"),
            output_dir=str(tmp_path / "out"),
            retry_times=1,
        ),
    )
    client._parser = parser
    client._fetcher = AsyncMock()
    content = f'<p>Before</p><p><img alt="插图" src="{URL}"/></p><p>After</p>'
    client.fetcher.fetch_chapter_content.return_value = [page(content)]
    chap = await client.get_chapter("1", "2")
    base = client._raw_data_dir / "1"
    media = base / "media"
    images = chap["extra"]["resources"]
    client.fetcher.fetch_media.assert_awaited_once_with(media, images)
    assert len(images) == 1
    assert images[0]["type"] == "image" and images[0]["url"] == URL
    assert images[0]["paragraph_index"] == 1
    assert chap["content"] == "Before\nAfter"

    media.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (2, 2)).save(media / image_filename(URL), "WEBP")
    with ChapterStorage(base, "chapter.raw.sqlite") as store:
        store.upsert_chapter(chap)

    for pictures in (True, False):
        paths = client.export_chapter(
            "1", "2", ExporterConfig(include_picture=pictures), formats=["epub", "txt"]
        )
        assert f"Before\n{URL}\nAfter" in paths["txt"].read_text(encoding="utf-8")
        with ZipFile(paths["epub"]) as epub:
            chapter = next(p for p in epub.namelist() if p.endswith("c2.xhtml"))
            html = epub.read(chapter).decode()
            assert URL not in html
            if pictures:
                assert html.index("Before") < html.index("<img ") < html.index("After")
                assert "插图" in html
                assert any(p.endswith(".webp") for p in epub.namelist())
            else:
                assert "<img " not in html

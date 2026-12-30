import time
from argparse import ArgumentParser
from unittest.mock import AsyncMock, call
from zipfile import ZipFile

import pytest

from novel_downloader.apps.cli.commands.download import DownloadCmd
from novel_downloader.apps.cli.commands.export import ExportCmd
from novel_downloader.infra.persistence.chapter_storage import ChapterStorage
from novel_downloader.plugins.common.client import CommonClient
from novel_downloader.schemas import BookConfig, ClientConfig, ExporterConfig


@pytest.fixture
def client(tmp_path):
    config = ClientConfig(
        request_interval=0,
        workers=1,
        raw_data_dir=str(tmp_path / "raw"),
        output_dir=str(tmp_path / "out"),
    )
    client = CommonClient("sample", config)
    client._save_book_info(
        "1",
        {
            "book_name": "Example",
            "author": "Author",
            "last_checked": time.time(),
            "volumes": [
                {
                    "volume_name": "First",
                    "volume_cover": "first.jpg",
                    "chapters": [
                        {"chapterId": "a", "title": "Apple"},
                        {"chapterId": "", "title": "Missing ID"},
                    ],
                },
                {
                    "volume_name": "Second",
                    "volume_cover": "second.jpg",
                    "chapters": [
                        {"chapterId": "b", "title": "Banana"},
                        {"chapterId": "c", "title": "Cherry"},
                    ],
                },
            ],
        },
    )
    client._fetcher = AsyncMock()
    return client


@pytest.mark.parametrize("command", [DownloadCmd, ExportCmd])
def test_volume_option(command):
    parser = ArgumentParser()
    command.add_arguments(parser)
    assert parser.parse_args([]).volume is None
    assert parser.parse_args(["--volume", "2"]).volume == 2


@pytest.mark.asyncio
async def test_download_only_requests_selected_volume(client):
    client.get_chapter = AsyncMock(
        return_value={"id": "b", "title": "Banana", "content": "Test", "extra": {}}
    )
    book = BookConfig("1", volume=2, end_id="b")
    await client.download_book(book)
    client.get_chapter.assert_awaited_once_with("1", "b")
    media = client._raw_data_dir / "1/media"
    client.fetcher.fetch_images.assert_awaited_once_with(media, ["second.jpg"])

    info, ids, _ = client._pc_prepare_env(book, None)
    assert ids == ["b"]
    assert len(info["volumes"]) == 2
    assert info["volumes"][0]["chapters"][1]["chapterId"] == ""
    with ChapterStorage(media.parent, "chapter.raw.sqlite") as store:
        assert store.existing_ids() == {"b"}

    await client.cache_media(book)
    assert client.fetcher.fetch_images.await_args_list == [
        call(media, ["second.jpg"]),
        call(media, ["second.jpg"]),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("number", [-1, 0, 3])
async def test_invalid_volume_never_falls_back_to_whole_book(client, number):
    client.get_chapter = AsyncMock()
    book = BookConfig("1", volume=number)
    await client.download_book(book)
    client.get_chapter.assert_not_awaited()
    client.fetcher.fetch_images.assert_not_awaited()
    assert client.export_book(book, formats=["txt"]) == {"txt": []}


def test_export_does_not_replace_whole_book(client):
    cfg = ExporterConfig(append_timestamp=False)
    book = BookConfig("1", volume=2, ignore_ids=frozenset({"c"}))
    (whole,) = client.export_book(BookConfig("1"), cfg, formats=["txt"])["txt"]
    (part,) = client.export_book(book, cfg, formats=["txt"])["txt"]
    assert part.stem == "v2-" + whole.stem
    assert "Apple" in whole.read_text(encoding="utf-8")
    text = part.read_text(encoding="utf-8")
    assert "Banana" in text and "Cherry" not in text and "Apple" not in text
    assert cfg.filename_template == "{title}_{author}"


@pytest.mark.parametrize("fmt", ["txt", "epub", "html"])
def test_long_book_name_keeps_volume_output_separate(client, fmt):
    info = client._load_book_info("1")
    info["book_name"] = "X" * 252
    client._save_book_info("1", info)
    cfg = ExporterConfig(append_timestamp=False)
    (whole,) = client.export_book(BookConfig("1"), cfg, formats=[fmt])[fmt]
    original = whole / "index.html" if fmt == "html" else whole
    before = original.read_bytes()
    (part,) = client.export_book(BookConfig("1", volume=2), cfg, formats=[fmt])[fmt]
    assert part != whole
    assert original.read_bytes() == before


@pytest.mark.parametrize("mode", ["book", "volume"])
def test_epub_includes_only_selected_volume(client, mode):
    book = BookConfig("1", volume=2, start_id="c")
    (path,) = client.export_book(book, ExporterConfig(split_mode=mode))["epub"]
    with ZipFile(path) as epub:
        text = b"".join(epub.read(p) for p in epub.namelist() if p.endswith(".xhtml"))
    assert b"Cherry" in text and b"Banana" not in text and b"Apple" not in text


def test_html_index_has_only_selected_chapters(client):
    (folder,) = client.export_book(BookConfig("1", volume=2), formats=["html"])["html"]
    html = (folder / "index.html").read_text(encoding="utf-8")
    assert "Second" in html and "First" not in html
    assert "Cherry" in html and "Apple" not in html


def test_volume_does_not_delete_shared_cache(client):
    with pytest.raises(ValueError, match="volume"):
        client.cleanup_book(BookConfig("1", volume=1))
    assert len(client._load_book_info("1")["volumes"]) == 2

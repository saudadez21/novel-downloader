import pytest

from novel_downloader.infra.persistence.chapter_storage import ChapterStorage
from novel_downloader.plugins.common.client import CommonClient
from novel_downloader.schemas import BookConfig, ClientConfig, ExporterConfig


@pytest.fixture
def client(tmp_path):
    config = ClientConfig(
        raw_data_dir=str(tmp_path / "raw"),
        output_dir=str(tmp_path / "out"),
    )
    client = CommonClient("sample", config)
    client._save_book_info(
        "1",
        {
            "book_name": "示例书",
            "author": "作者甲",
            "volumes": [
                {
                    "volume_name": "上卷",
                    "volume_intro": "卷首简介",
                    "chapters": [
                        {"chapterId": "1", "title": "第一章"},
                        {"chapterId": "2", "title": "第二章"},
                        {"chapterId": "3", "title": "第三章"},
                    ],
                }
            ],
        },
    )
    with ChapterStorage(tmp_path / "raw/sample/1", "chapter.raw.sqlite") as store:
        store.upsert_chapter(
            {
                "id": "1",
                "title": "第一章",
                "content": "第一段\n第二段\n# 不是标题",
                "extra": {},
            }
        )
    return client


def test_export_markdown_alongside_txt(client):
    result = client.export_book(
        BookConfig("1", ignore_ids=frozenset({"3"})),
        ExporterConfig(append_timestamp=False),
        formats=["md", "txt"],
    )
    (md,) = result["md"]
    (txt,) = result["txt"]
    assert md == txt.with_suffix(".md")
    content = md.read_text(encoding="utf-8")
    assert content.startswith("# 示例书\n\n")
    assert "作者：作者甲" in content
    assert "**上卷**\n\n简介：卷首简介" in content
    assert "## 第一章\n\n第一段\n\n第二段\n\n\\# 不是标题" in content
    assert "## 第二章\n\n本章内容暂不可用" in content
    assert "第三章" not in content

    plain = txt.read_text(encoding="utf-8")
    assert plain.startswith("示例书\n作者：作者甲")
    assert "=== 上卷 ===" in plain
    assert "第一章\n\n第一段\n第二段\n# 不是标题" in plain
    assert "## 第二章" not in plain


def test_markdown_respects_missing_chapter_setting(client):
    result = client.export_book(
        BookConfig("1"),
        ExporterConfig(render_missing_chapter=False),
        formats=["md"],
    )
    (path,) = result["md"]
    content = path.read_text(encoding="utf-8")
    assert "## 第一章" in content
    assert "第二章" not in content
    assert "本章内容暂不可用" not in content


def test_export_single_chapter_markdown(client):
    result = client.export_chapter("1", "1", formats=["md"])
    path = result["md"]
    assert path.suffix == ".md"
    assert path.read_text(encoding="utf-8").startswith("# 第一章\n\n第一段\n\n第二段")
    assert client.export_chapter("1", "2", formats=["md"])["md"] is None


def test_markdown_keeps_plain_text_literal(client):
    with ChapterStorage(client._raw_data_dir / "1", "chapter.raw.sqlite") as store:
        store.upsert_chapter(
            {
                "id": "2",
                "title": "第二章",
                "content": "1. 列表\n<示例>\n---\n[文字](url)\n**星号**",
                "extra": {},
            }
        )
    (path,) = client.export_book(BookConfig("1"), formats=["md"])["md"]
    content = path.read_text(encoding="utf-8")
    assert "1\\. 列表\n\n\\<示例\\>\n\n\\---" in content
    assert r"\[文字\](url)" in content
    assert r"\*\*星号\*\*" in content

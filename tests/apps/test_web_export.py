import asyncio

import pytest

from novel_downloader.infra.persistence.chapter_storage import ChapterStorage


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("settings", "expected_formats"),
    [
        ('[general.output]\nformats = ["txt"]', {"txt"}),
        ('[general.output]\nformats = ["md"]', {"md"}),
        (
            '[general.output]\nformats = ["epub"]\n'
            '[sites.linovelib.output]\nformats = ["txt", "epub"]',
            {"txt", "epub"},
        ),
        ("[general.output]", {"epub"}),
    ],
)
async def test_web_export_respects_configured_formats(
    tmp_path, monkeypatch, settings, expected_formats
):
    pytest.importorskip("nicegui")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "settings.toml").write_text(settings, encoding="utf-8")

    from novel_downloader.apps.web.models import DownloadTask, Status
    from novel_downloader.apps.web.services.task_manager import TaskManager

    manager = TaskManager()
    site = "linovelib"
    book_id = "1"
    chapter_id = "2"
    chapter_text = "A sample chapter with plain text."
    manager._get_client(site)._save_book_info(
        book_id,
        {
            "book_name": "Sample Book",
            "author": "Sample Author",
            "cover_url": "",
            "update_time": "",
            "summary": "",
            "extra": {},
            "volumes": [
                {
                    "volume_name": "First Volume",
                    "chapters": [
                        {"title": "First Chapter", "url": "", "chapterId": chapter_id}
                    ],
                }
            ],
        },
    )
    with ChapterStorage(
        tmp_path / "raw_data" / site / book_id, "chapter.raw.sqlite"
    ) as store:
        store.upsert_chapter(
            {
                "id": chapter_id,
                "title": "First Chapter",
                "content": chapter_text,
                "extra": {},
            }
        )

    task = DownloadTask(title="Sample Book", site=site, book_id=book_id)
    manager._queue_for_export(task)
    try:
        await asyncio.wait_for(manager._export_waiting.join(), timeout=10)
    finally:
        await manager.close()

    assert task.status is Status.COMPLETED, task.error
    assert set(task.exported_paths) == expected_formats
    assert {p.suffix for p in (tmp_path / "downloads").iterdir()} == {
        f".{fmt}" for fmt in expected_formats
    }
    if "txt" in expected_formats:
        assert chapter_text in task.exported_paths["txt"].read_text(encoding="utf-8")
    if "md" in expected_formats:
        from novel_downloader.apps.web.pages import history

        content = task.exported_paths["md"].read_text(encoding="utf-8")
        assert content.startswith("# Sample Book\n")
        assert "## First Chapter\n\n" + chapter_text in content
        monkeypatch.setattr(history, "_OUTPUT_DIR", tmp_path / "downloads")
        items = history._apply_filter(history._scan_files(), "md")
        assert [item.name for item in items] == [task.exported_paths["md"].name]

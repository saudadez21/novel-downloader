from argparse import ArgumentParser
from unittest.mock import Mock

import pytest

from novel_downloader.apps.cli import prompts, ui
from novel_downloader.apps.cli.commands import commands
from novel_downloader.apps.cli.commands.clean import CleanBookCmd
from novel_downloader.apps.cli.commands.download import DownloadCmd
from novel_downloader.apps.cli.commands.export import ExportCmd


@pytest.fixture
def cached(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    config = tmp_path / "custom.toml"
    config.write_text('[general]\nraw_data_dir = "library"\n', encoding="utf-8")
    site = tmp_path / "library" / "example"
    for book in ("10", "12", "20", "30"):
        (site / book).mkdir(parents=True)
    return site


def _run(monkeypatch, *answers):
    parser = ArgumentParser()
    sub = parser.add_subparsers()
    for command in commands:
        command.register(sub)
    args = parser.parse_args(["manage", "--config", "custom.toml"])
    answer = iter(answers)
    monkeypatch.setattr(ui, "prompt_choice", lambda *args: next(answer))
    monkeypatch.setattr(ui, "prompt", lambda *args: next(answer))
    args.func(args)


def test_select_books_reprompts_for_invalid_ranges(cached, monkeypatch):
    answers = iter(["0", "3-2", "1-999999999", "1,,2", "2-3, 1, 2"])
    monkeypatch.setattr(ui, "prompt", lambda *args: next(answers))
    assert prompts.select_books(cached.parent, cached.name) == ["10", "12", "20"]


@pytest.mark.parametrize(("action", "command"), [("e", ExportCmd), ("u", DownloadCmd)])
def test_manage_passes_cached_selection_and_config(
    cached, monkeypatch, action, command
):
    run = Mock()
    monkeypatch.setattr(command, "run", run)
    _run(monkeypatch, "1", action, "1,3-4")
    (args,) = run.call_args.args
    assert args.book_ids == ["10", "20", "30"]
    assert args.site == "example"
    assert args.config == "custom.toml"


@pytest.mark.parametrize("answers", [("",), ("1", ""), ("1", "d", "")])
def test_cancel_never_falls_back_to_site_cleanup(cached, monkeypatch, answers):
    clean = Mock()
    monkeypatch.setattr(CleanBookCmd, "run", clean)
    _run(monkeypatch, *answers)
    clean.assert_not_called()


@pytest.mark.parametrize(("action", "ids"), [("d", ["12"]), ("s", [])])
def test_cleanup_keeps_confirmation(cached, monkeypatch, action, ids):
    clean = Mock()
    monkeypatch.setattr(CleanBookCmd, "run", clean)
    _run(monkeypatch, "1", action, "2")
    (args,) = clean.call_args.args
    assert args.site == "example"
    assert args.book_ids == ids
    assert args.all and not args.yes


def test_redownload_only_after_cleanup_succeeds(cached, monkeypatch):
    download = Mock()
    clean = Mock()
    monkeypatch.setattr(DownloadCmd, "run", download)
    monkeypatch.setattr(CleanBookCmd, "run", clean)
    _run(monkeypatch, "1", "r", "2")
    download.assert_not_called()
    assert not clean.call_args.args[0].yes

    clean.side_effect = lambda args: (cached / args.book_ids[0]).rmdir()
    _run(monkeypatch, "1", "r", "2")
    assert download.call_args.args[0].book_ids == ["12"]
    assert (cached / "10").is_dir()

"""Choose an operation on cached books without looking up their IDs."""

from argparse import ArgumentParser, Namespace
from pathlib import Path

from novel_downloader.apps.cli import prompts, ui
from novel_downloader.apps.utils import load_or_init_config
from novel_downloader.infra.config import ConfigAdapter
from novel_downloader.infra.i18n import t

from .base import Command
from .clean import CleanBookCmd
from .download import DownloadCmd
from .export import ExportCmd


class ManageCmd(Command):
    name = "manage"
    help = t("Manage locally cached books.")

    @classmethod
    def add_arguments(cls, parser: ArgumentParser) -> None:
        parser.add_argument("--config", help=t("Path to the configuration file"))

    @classmethod
    def run(cls, args: Namespace) -> None:
        config = load_or_init_config(Path(args.config) if args.config else None)
        if config is None:
            return
        raw_dir = ConfigAdapter(config=config).get_raw_data_dir()
        site = prompts.select_site(raw_dir)
        if not site:
            return

        ui.render_table(
            site,
            [t("#"), t("Action")],
            [
                ["e", t("Export previously downloaded novels")],
                ["u", t("Update cached books")],
                ["d", t("Delete selected books from the cache")],
                ["r", t("Clear and download selected books again")],
                ["s", t("Clear the entire site cache")],
                ["", t("Cancel")],
            ],
        )
        action = ui.prompt_choice(t("Select an action"), ["e", "u", "d", "r", "s"])
        if not action:
            return

        if action == "s":
            _run_command(CleanBookCmd, site, [], args.config)
            return

        books = prompts.select_books(raw_dir, site)
        if not books:
            # An empty list with clean --all would remove the entire site.
            return

        if action == "e":
            _run_command(ExportCmd, site, books, args.config)
            return
        if action in ("d", "r"):
            _run_command(CleanBookCmd, site, books, args.config)
            # Cleanup can be cancelled or only partially completed.
            if action == "d" or any((raw_dir / site / bid).exists() for bid in books):
                return
        _run_command(DownloadCmd, site, books, args.config)


def _run_command(
    command: type[Command], site: str, books: list[str], config: str | None
) -> None:
    """Use each command's defaults, including the normal cleanup confirmation."""
    parser = ArgumentParser(add_help=False)
    command.add_arguments(parser)
    args = parser.parse_args([])
    args.site = site
    args.book_ids = books
    args.config = config
    if command is CleanBookCmd:
        args.all = True
    command.run(args)

import gettext

from novel_downloader.infra import i18n


def test_get_translation_missing_mo(monkeypatch, tmp_path):
    monkeypatch.setattr(i18n, "files", lambda package: tmp_path)
    tr = i18n.get_translation("zh_CN")
    assert type(tr) is gettext.NullTranslations


def test_get_translation_valid_mo(monkeypatch, tmp_path):
    monkeypatch.setattr(i18n, "files", lambda package: tmp_path)
    mo_path = tmp_path / "locales" / "zh_CN" / "LC_MESSAGES" / "messages.mo"
    mo_path.parent.mkdir(parents=True)
    mo_path.write_bytes(b"\xde\x12\x04\x95" + bytes(16))
    tr = i18n.get_translation("zh_CN")
    assert isinstance(tr, gettext.GNUTranslations)

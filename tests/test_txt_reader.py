from __future__ import annotations

import pytest

from core.txt_reader import TxtReader


def test_reads_utf8_and_normalizes_newlines(tmp_path) -> None:
    path = tmp_path / "novel.txt"
    path.write_bytes("第一章\r\n正文\r尾声".encode("utf-8"))

    document = TxtReader().read(path)

    assert document.encoding == "UTF-8"
    assert document.source_path == path
    assert document.lines == ["第一章", "正文", "尾声"]
    assert document.text == "第一章\n正文\n尾声"


def test_reads_gb18030_when_utf8_decode_fails(tmp_path) -> None:
    path = tmp_path / "gb.txt"
    path.write_bytes("第一章 风起".encode("gb18030"))

    document = TxtReader().read(path)

    assert document.encoding == "GB18030"
    assert document.text == "第一章 风起"


def test_rejects_bytes_that_match_no_supported_encoding(tmp_path) -> None:
    path = tmp_path / "invalid.txt"
    path.write_bytes(b"\x81\x30\x81")

    with pytest.raises(ValueError, match="Unable to decode file"):
        TxtReader().read(path)

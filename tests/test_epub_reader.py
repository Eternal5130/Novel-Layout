from __future__ import annotations

import zipfile

import pytest

from core.cancellation import OperationCancelled
from core.epub_reader import EpubReader


def _write_minimal_epub(path) -> None:
    container_xml = """<?xml version="1.0"?>
<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""
    content_opf = """<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0">
  <manifest>
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
    <item id="c1" href="chapter1.xhtml" media-type="application/xhtml+xml"/>
    <item id="c2" href="chapter2.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine>
    <itemref idref="c1"/>
    <itemref idref="c2"/>
  </spine>
</package>
"""
    nav_xhtml = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
  <body><nav epub:type="toc"><ol>
    <li><a href="chapter1.xhtml">第一章 晨雾</a></li>
    <li><a href="chapter2.xhtml">第二章 归途</a></li>
  </ol></nav></body>
</html>
"""
    chapter1 = """<html xmlns="http://www.w3.org/1999/xhtml"><body>
<h1>第一章 晨雾</h1><p>清晨的雾还没有散去。</p><script>ignored()</script>
</body></html>"""
    chapter2 = """<html xmlns="http://www.w3.org/1999/xhtml"><body>
<p>她终于踏上了回家的路。<br/>天色渐暗。</p>
</body></html>"""

    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("META-INF/container.xml", container_xml)
        archive.writestr("OEBPS/content.opf", content_opf)
        archive.writestr("OEBPS/nav.xhtml", nav_xhtml)
        archive.writestr("OEBPS/chapter1.xhtml", chapter1)
        archive.writestr("OEBPS/chapter2.xhtml", chapter2)


def test_reads_spine_text_and_builds_toc_hints(tmp_path) -> None:
    path = tmp_path / "book.epub"
    _write_minimal_epub(path)
    progress: list[tuple[int, int]] = []

    document, hints = EpubReader().read(
        path,
        progress_cb=lambda current, total: progress.append((current, total)),
    )

    assert document.encoding == "UTF-8"
    assert document.source_path == path
    assert document.lines == [
        "第一章 晨雾",
        "清晨的雾还没有散去。",
        "第二章 归途",
        "她终于踏上了回家的路。",
        "天色渐暗。",
    ]
    assert [(item.line_number, item.text) for item in hints] == [
        (1, "第一章 晨雾"),
        (3, "第二章 归途"),
    ]
    assert progress == [(1, 2), (2, 2)]


def test_honors_cancellation_before_reading_spine_item(tmp_path) -> None:
    path = tmp_path / "book.epub"
    _write_minimal_epub(path)

    with pytest.raises(OperationCancelled):
        EpubReader().read(path, should_cancel=lambda: True)


def test_rejects_zip_without_opf(tmp_path) -> None:
    path = tmp_path / "broken.epub"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")

    with pytest.raises(ValueError, match="OPF"):
        EpubReader().read(path)

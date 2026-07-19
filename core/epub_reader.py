from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Callable
from xml.etree import ElementTree as ET

import warnings

from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

from core.cancellation import OperationCancelled
from models.document_state import DocumentState
from models.review_item import DetectionItem, DetectionKind


class EpubReader:
    """Extract plain text and chapter hints from an EPUB file."""

    def read(
        self,
        path: Path,
        progress_cb: Callable[[int, int], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> tuple[DocumentState, list[DetectionItem]]:
        with zipfile.ZipFile(path, "r") as zf:
            namelist = zf.namelist()
            opf_path = self._find_opf(zf, namelist)
            opf_dir = str(Path(opf_path).parent).replace("\\", "/")
            if opf_dir == ".":
                opf_dir = ""

            opf_xml = zf.read(opf_path).decode("utf-8", errors="replace")
            spine_ids, manifest = self._parse_opf(opf_xml)

            # Build spine href list (relative to OPF dir)
            spine_hrefs: list[str] = []
            for sid in spine_ids:
                href = manifest.get(sid)
                if href:
                    full = f"{opf_dir}/{href}".lstrip("/") if opf_dir else href
                    spine_hrefs.append(full)

            # Extract TOC titles keyed by spine href
            toc_titles = self._extract_toc_titles(zf, namelist, opf_dir, manifest)

            # Build full plain-text document
            all_lines: list[str] = []
            chapter_hints: list[DetectionItem] = []

            total_items = len(spine_hrefs)
            for item_index, href in enumerate(spine_hrefs, start=1):
                if should_cancel is not None and should_cancel():
                    raise OperationCancelled
                title = toc_titles.get(href)
                chapter_start_line = len(all_lines) + 1  # 1-based

                # Read and parse the XHTML spine item
                item_lines = self._extract_lines(zf, href, namelist)
                if not item_lines:
                    continue

                if title:
                    # Insert chapter title as its own line if not already first line
                    first_nonempty = next((l for l in item_lines if l.strip()), "")
                    if first_nonempty.strip() != title.strip():
                        all_lines.append(title)
                        chapter_start_line = len(all_lines)  # title line
                        all_lines.extend(item_lines)
                    else:
                        all_lines.extend(item_lines)
                        # title is already the first non-empty line — find its 1-based index
                        for offset, line in enumerate(item_lines):
                            if line.strip():
                                chapter_start_line = len(all_lines) - len(item_lines) + offset + 1
                                break

                    chapter_hints.append(
                        DetectionItem(
                            kind=DetectionKind.CHAPTER,
                            line_number=chapter_start_line,
                            text=title,
                            reason="EPUB 目录结构",
                        )
                    )
                else:
                    all_lines.extend(item_lines)

                if progress_cb is not None:
                    progress_cb(item_index, total_items)

            text = "\n".join(all_lines)
            document = DocumentState.from_text(text, source_path=path, encoding="UTF-8")
            return document, chapter_hints

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _find_opf(self, zf: zipfile.ZipFile, namelist: list[str]) -> str:
        """Locate the OPF file via META-INF/container.xml."""
        try:
            container = zf.read("META-INF/container.xml").decode("utf-8", errors="replace")
            root = ET.fromstring(container)
            ns = {"c": "urn:oasis:names:tc:opendocument:xmlns:container"}
            rootfile = root.find(".//c:rootfile", ns)
            if rootfile is not None:
                return rootfile.attrib["full-path"]
        except Exception:
            pass
        # Fallback: find any .opf file
        for name in namelist:
            if name.endswith(".opf"):
                return name
        raise ValueError("找不到 OPF 文件，可能不是有效的 EPUB。")

    def _parse_opf(self, opf_xml: str) -> tuple[list[str], dict[str, str]]:
        """Return (spine_id_list, manifest_id_to_href dict)."""
        root = ET.fromstring(opf_xml)
        ns_opf = "http://www.idpf.org/2007/opf"

        # manifest: id -> href
        manifest: dict[str, str] = {}
        for item in root.iter(f"{{{ns_opf}}}item"):
            item_id = item.attrib.get("id", "")
            href = item.attrib.get("href", "")
            if item_id and href:
                manifest[item_id] = href

        # spine: ordered list of idref
        spine_ids: list[str] = []
        spine_el = root.find(f"{{{ns_opf}}}spine")
        if spine_el is not None:
            for itemref in spine_el:
                idref = itemref.attrib.get("idref", "")
                if idref:
                    spine_ids.append(idref)

        return spine_ids, manifest

    def _extract_toc_titles(  # noqa: PLR0912
        self,
        zf: zipfile.ZipFile,
        namelist: list[str],
        opf_dir: str,
        manifest: dict[str, str],
    ) -> dict[str, str]:
        """Return mapping of spine-item href (normalized) -> chapter title from TOC."""
        titles: dict[str, str] = {}

        # Try EPUB3 NAV document first
        nav_href = next(
            (v for v in manifest.values() if "nav" in v.lower() and v.endswith(".xhtml")),
            None,
        )
        if nav_href:
            full_nav = f"{opf_dir}/{nav_href}".lstrip("/") if opf_dir else nav_href
            if full_nav in namelist:
                try:
                    nav_xml = zf.read(full_nav).decode("utf-8", errors="replace")
                    soup = BeautifulSoup(nav_xml, "lxml")
                    for a in soup.select("nav[epub\\:type='toc'] a, nav a"):
                        href_val = a.get("href", "")
                        # strip fragment
                        href_val = href_val.split("#")[0]
                        if not href_val:
                            continue
                        # resolve relative to nav's directory
                        nav_dir = str(Path(full_nav).parent).replace("\\", "/")
                        resolved = f"{nav_dir}/{href_val}".lstrip("/") if nav_dir and nav_dir != "." else href_val
                        titles[resolved] = a.get_text(strip=True)
                    if titles:
                        return titles
                except Exception:
                    pass

        # Fallback: EPUB2 NCX
        ncx_href = next(
            (v for v in manifest.values() if v.endswith(".ncx")),
            None,
        )
        if ncx_href:
            full_ncx = f"{opf_dir}/{ncx_href}".lstrip("/") if opf_dir else ncx_href
            if full_ncx in namelist:
                try:
                    ncx_xml = zf.read(full_ncx).decode("utf-8", errors="replace")
                    root = ET.fromstring(ncx_xml)
                    ns_ncx = "http://www.daisy.org/z3986/2005/ncx/"
                    for nav_point in root.iter(f"{{{ns_ncx}}}navPoint"):
                        content_el = nav_point.find(f"{{{ns_ncx}}}content")
                        label_el = nav_point.find(f"{{{ns_ncx}}}navLabel/{{{ns_ncx}}}text")
                        if content_el is None or label_el is None:
                            continue
                        src = content_el.attrib.get("src", "").split("#")[0]
                        if not src:
                            continue
                        ncx_dir = str(Path(full_ncx).parent).replace("\\", "/")
                        resolved = f"{ncx_dir}/{src}".lstrip("/") if ncx_dir and ncx_dir != "." else src
                        text = label_el.text or ""
                        if text.strip():
                            titles[resolved] = text.strip()
                except Exception:
                    pass

        return titles

    def _extract_lines(self, zf: zipfile.ZipFile, href: str, namelist: list[str]) -> list[str]:
        """Parse one XHTML spine item into a list of plain-text lines."""
        if href not in namelist:
            return []
        try:
            raw = zf.read(href).decode("utf-8", errors="replace")
        except Exception:
            return []

        soup = BeautifulSoup(raw, features="xml")
        # Remove script/style noise
        for tag in soup(["script", "style"]):
            tag.decompose()

        BLOCK_TAGS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "section", "article"}

        lines: list[str] = []
        body = soup.find("body") or soup

        def extract_block(el) -> None:
            for br in el.find_all("br"):
                br.replace_with("\n")
            text = el.get_text(separator="")
            for line in text.splitlines():
                stripped = line.strip()
                if stripped:
                    lines.append(stripped)

        def walk(el) -> None:
            if getattr(el, "name", None) in BLOCK_TAGS:
                extract_block(el)
                return
            for child in el.children:
                if getattr(child, "name", None):
                    walk(child)

        walk(body)
        return lines

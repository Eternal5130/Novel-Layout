from __future__ import annotations

from pathlib import Path

from models.document_state import DocumentState


class TxtReader:
    ENCODINGS = ("utf-8", "utf-8-sig", "gb18030", "gbk")

    def read(self, path: Path) -> DocumentState:
        raw_bytes = path.read_bytes()

        for encoding in self.ENCODINGS:
            try:
                text = raw_bytes.decode(encoding)
                return DocumentState.from_text(
                    text=text,
                    source_path=path,
                    encoding=encoding.upper(),
                )
            except UnicodeDecodeError:
                continue

        raise ValueError(f"Unable to decode file: {path}")

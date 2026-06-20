from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.chapter_dedup_service import annotate_duplicates
from core.chapter_scan_service import ChapterScanService
from core.chapter_structure_diagnostic_service import ChapterStructureDiagnosticService
from core.duplicate_content_diagnostic_service import DuplicateContentDiagnosticService
from core.editor_service import EditorService
from core.epub_reader import EpubReader
from core.layout_processor import LayoutProcessor
from core.noise_scan_service import NoiseScanService
from core.rule_diagnostic_service import RuleDiagnosticService
from core.rule_store import RuleStore
from core.txt_reader import TxtReader
from models.diagnostic_item import DiagnosticItem
from models.processed_document import LayoutOptions
from models.review_item import DetectionItem, DetectionKind, DetectionStatus

SAMPLES_DIR = ROOT / "samples"
EXPECTED_RESULTS_PATH = SAMPLES_DIR / "expected_results.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run regression checks against local sample files.",
    )
    parser.add_argument(
        "--sample",
        action="append",
        default=[],
        help="Only run files whose names contain this text. Can be used multiple times.",
    )
    return parser.parse_args()


def load_expected_results() -> dict[str, dict]:
    data = json.loads(EXPECTED_RESULTS_PATH.read_text(encoding="utf-8"))
    return data["files"]


def should_run(filename: str, filters: list[str]) -> bool:
    if not filters:
        return True
    name = filename.lower()
    return any(token.lower() in name for token in filters)


def load_document(path: Path, txt_reader: TxtReader, epub_reader: EpubReader):
    suffix = path.suffix.lower()
    if suffix == ".txt":
        return txt_reader.read(path), None
    if suffix == ".epub":
        return epub_reader.read(path)
    raise ValueError(f"Unsupported sample file type: {path.name}")


def clone_detections(items: list[DetectionItem]) -> list[DetectionItem]:
    return [replace(item) for item in items]


def scan_document(document, hints, chapter_service, noise_service) -> tuple[list[DetectionItem], list[DetectionItem]]:
    chapters = annotate_duplicates(chapter_service.detect(document, hints=hints))
    noise = noise_service.detect(document)
    return chapters, noise


def duplicate_warning_count(chapters: list[DetectionItem]) -> int:
    return sum(1 for item in chapters if "⚠" in item.reason)


def detection_signature(items: list[DetectionItem]) -> list[list]:
    """A stable [line_number, text] view used to assert *which* lines matched,
    not just how many. Sorted by line so order never causes a false mismatch."""
    return [[item.line_number, item.text] for item in sorted(items, key=lambda d: d.line_number)]


def validate_scan(
    filename: str,
    expected_scan: dict,
    document,
    chapters: list[DetectionItem],
    noise: list[DetectionItem],
) -> list[str]:
    issues: list[str] = []
    if document.encoding != expected_scan["encoding"]:
        issues.append(f"encoding expected {expected_scan['encoding']} but got {document.encoding}")
    if len(chapters) != expected_scan["chapters"]:
        issues.append(f"chapters expected {expected_scan['chapters']} but got {len(chapters)}")
    if len(noise) != expected_scan["noise"]:
        issues.append(f"noise expected {expected_scan['noise']} but got {len(noise)}")

    expected_dup = expected_scan.get("duplicate_warnings")
    if expected_dup is not None:
        actual_dup = duplicate_warning_count(chapters)
        if actual_dup != expected_dup:
            issues.append(f"duplicate warnings expected {expected_dup} but got {actual_dup}")

    expected_chapter_lines = expected_scan.get("chapter_lines")
    if expected_chapter_lines is not None:
        actual = detection_signature(chapters)
        expected = [list(pair) for pair in expected_chapter_lines]
        if actual != expected:
            issues.append(f"chapter lines expected {expected} but got {actual}")

    expected_noise_lines = expected_scan.get("noise_lines")
    if expected_noise_lines is not None:
        actual = detection_signature(noise)
        expected = [list(pair) for pair in expected_noise_lines]
        if actual != expected:
            issues.append(f"noise lines expected {expected} but got {actual}")

    return issues


def validate_diagnostics(
    expected_diagnostics: dict,
    document,
    chapters: list[DetectionItem],
    noise: list[DetectionItem],
    rule_set,
    editor_service: EditorService,
    structure_service: ChapterStructureDiagnosticService,
    duplicate_service: DuplicateContentDiagnosticService,
    rule_service: RuleDiagnosticService,
) -> list[str]:
    """Run the three diagnostic services over a freshly scanned sample and
    assert how many findings carry each expected title. This is what brings
    the ~870 lines of diagnostic logic (plus EditorService.build_sections,
    which every diagnostic depends on) under regression."""
    issues: list[str] = []
    detections = clone_detections(chapters) + clone_detections(noise)
    sections = editor_service.build_sections(document, detections)

    findings: list[DiagnosticItem] = []
    findings.extend(
        structure_service.diagnose(document=document, detections=detections, sections=sections)
    )
    findings.extend(
        duplicate_service.diagnose(document=document, detections=detections, sections=sections)
    )
    findings.extend(
        rule_service.diagnose(document=document, detections=detections, rule_set=rule_set)
    )

    title_counts: dict[str, int] = {}
    for finding in findings:
        title_counts[finding.title] = title_counts.get(finding.title, 0) + 1

    for title, expected_count in expected_diagnostics.get("title_counts", {}).items():
        actual_count = title_counts.get(title, 0)
        if actual_count != expected_count:
            issues.append(
                f"diagnostic '{title}' expected {expected_count} occurrence(s) but got {actual_count}"
            )

    for title in expected_diagnostics.get("absent_titles", []):
        if title in title_counts:
            issues.append(f"diagnostic '{title}' should be absent but appeared {title_counts[title]} time(s)")

    return issues


def build_layout_options(raw_options: dict) -> LayoutOptions:
    return LayoutOptions(**raw_options)


def run_layout_check(
    filename: str,
    check: dict,
    document,
    chapters: list[DetectionItem],
    noise: list[DetectionItem],
    replace_rules,
    processor: LayoutProcessor,
) -> list[str]:
    issues: list[str] = []
    detections = clone_detections(chapters) + clone_detections(noise)

    if check.get("confirm_noise"):
        for item in detections:
            if item.kind == DetectionKind.NOISE:
                item.status = DetectionStatus.CONFIRMED

    if check.get("ignore_chapters"):
        for item in detections:
            if item.kind == DetectionKind.CHAPTER:
                item.status = DetectionStatus.IGNORED

    options = build_layout_options(check.get("options", {}))
    processed = processor.apply(
        document=document,
        detections=detections,
        options=options,
        replace_rules=replace_rules,
    )

    for snippet in check.get("contains", []):
        if snippet not in processed.text:
            issues.append(f"[{check['name']}] missing text: {snippet}")

    for snippet in check.get("not_contains", []):
        if snippet in processed.text:
            issues.append(f"[{check['name']}] unexpected text still present: {snippet}")

    expected_titles = check.get("chapter_titles")
    if expected_titles is not None:
        actual_titles = [chapter.title for chapter in processed.chapters]
        if actual_titles != expected_titles:
            issues.append(f"[{check['name']}] chapter titles expected {expected_titles} but got {actual_titles}")

    min_lines = check.get("line_count_min")
    if min_lines is not None and len(processed.lines) < min_lines:
        issues.append(f"[{check['name']}] line count expected >= {min_lines} but got {len(processed.lines)}")

    return issues


def main() -> int:
    args = parse_args()
    expected_results = load_expected_results()
    rule_set = RuleStore().load()

    txt_reader = TxtReader()
    epub_reader = EpubReader()
    chapter_service = ChapterScanService(rule_set.chapter_rules)
    noise_service = NoiseScanService(rule_set.noise_rules)
    processor = LayoutProcessor()
    editor_service = EditorService()
    structure_service = ChapterStructureDiagnosticService()
    duplicate_service = DuplicateContentDiagnosticService()
    rule_service = RuleDiagnosticService()

    total = 0
    passed = 0
    failed = 0

    for filename, expected in expected_results.items():
        if not should_run(filename, args.sample):
            continue

        total += 1
        path = SAMPLES_DIR / filename
        if not path.exists():
            print(f"[FAIL] {filename}")
            print("  - sample file is missing")
            failed += 1
            continue

        document, hints = load_document(path, txt_reader, epub_reader)
        chapters, noise = scan_document(document, hints, chapter_service, noise_service)

        issues = validate_scan(filename, expected["scan"], document, chapters, noise)
        for check in expected.get("layout_checks", []):
            issues.extend(
                run_layout_check(
                    filename=filename,
                    check=check,
                    document=document,
                    chapters=chapters,
                    noise=noise,
                    replace_rules=rule_set.replace_rules,
                    processor=processor,
                )
            )

        expected_diagnostics = expected.get("diagnostics")
        if expected_diagnostics is not None:
            issues.extend(
                validate_diagnostics(
                    expected_diagnostics=expected_diagnostics,
                    document=document,
                    chapters=chapters,
                    noise=noise,
                    rule_set=rule_set,
                    editor_service=editor_service,
                    structure_service=structure_service,
                    duplicate_service=duplicate_service,
                    rule_service=rule_service,
                )
            )

        summary = (
            f"chapters={len(chapters)}, noise={len(noise)}, "
            f"dup={duplicate_warning_count(chapters)}, encoding={document.encoding}"
        )
        if issues:
            print(f"[FAIL] {filename} | {summary}")
            for issue in issues:
                print(f"  - {issue}")
            failed += 1
            continue

        print(f"[PASS] {filename} | {summary}")
        passed += 1

    if total == 0:
        print("No samples matched the current filter.")
        return 1

    print(f"\nSummary: {passed} passed, {failed} failed, {total} total")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

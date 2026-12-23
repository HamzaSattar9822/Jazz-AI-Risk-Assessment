"""Admin use-case register (Excel) and extra document library."""

from __future__ import annotations

import json
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from openpyxl import load_workbook

from app.config import get_settings

_REPO_ROOT = Path(__file__).resolve().parents[3]
_BACKEND_ROOT = Path(__file__).resolve().parents[2]

_DEFAULT_NAMES = (
    "AI_Use_Cases_Updated.xlsx",
    "Merged_AI_Use_Cases.xlsx",
)

_ALLOWED_EXT = {".xlsx", ".xls", ".csv", ".pdf", ".docx", ".doc", ".txt", ".json"}
_MAX_UPLOAD_BYTES = 25 * 1024 * 1024


def _data_root() -> Path:
    settings = get_settings()
    url = (settings.database_url or "").strip()
    if url.startswith("sqlite:////data") or url.startswith("sqlite:///data"):
        root = Path("/data/admin_library")
    else:
        root = _BACKEND_ROOT / "admin_library"
    root.mkdir(parents=True, exist_ok=True)
    (root / "uploads").mkdir(parents=True, exist_ok=True)
    return root


def resolve_use_cases_path() -> Path | None:
    settings = get_settings()
    configured = (getattr(settings, "admin_use_cases_path", None) or "").strip()
    candidates: list[Path] = []
    if configured:
        candidates.append(Path(configured))
    for name in _DEFAULT_NAMES:
        candidates.append(_REPO_ROOT / name)
        candidates.append(Path("/app") / name)
        candidates.append(Path("/app/static") / name)
        candidates.append(_BACKEND_ROOT / "static" / name)
        candidates.append(_data_root() / name)
    seen: set[str] = set()
    for path in candidates:
        key = str(path.resolve()) if path.exists() else str(path)
        if key in seen:
            continue
        seen.add(key)
        if path.is_file():
            return path
    return None


def _cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def load_use_case_workbook() -> dict:
    path = resolve_use_cases_path()
    if path is None:
        return {
            "source": None,
            "fileName": None,
            "sheets": [],
            "message": "No use-case Excel file found. Place AI_Use_Cases_Updated.xlsx in the project root.",
        }

    wb = load_workbook(path, read_only=True, data_only=True)
    sheets = []
    try:
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows_raw: list[list[str]] = []
            for row in ws.iter_rows(values_only=True):
                rows_raw.append([_cell_text(c) for c in row])
            # Drop trailing fully empty rows
            while rows_raw and not any(rows_raw[-1]):
                rows_raw.pop()
            header_idx = 0
            for i, row in enumerate(rows_raw[:12]):
                nonempty = sum(1 for c in row if c)
                if nonempty >= 4:
                    header_idx = i
                    break
            headers = rows_raw[header_idx] if rows_raw else []
            # Normalize header width
            width = max((len(r) for r in rows_raw), default=0)
            headers = (headers + [""] * width)[:width]
            for i, h in enumerate(headers):
                if not h:
                    headers[i] = f"Column {i + 1}"
            data_rows = []
            for row in rows_raw[header_idx + 1 :]:
                if not any(row):
                    continue
                padded = (row + [""] * width)[:width]
                data_rows.append(padded)
            sheets.append(
                {
                    "name": sheet_name,
                    "headers": headers,
                    "rows": data_rows,
                    "rowCount": len(data_rows),
                }
            )
    finally:
        wb.close()

    return {
        "source": str(path),
        "fileName": path.name,
        "updatedAt": datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(),
        "sheets": sheets,
        "message": None,
    }


def _manifest_path() -> Path:
    return _data_root() / "manifest.json"


def _read_manifest() -> list[dict]:
    path = _manifest_path()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return data if isinstance(data, list) else []


def _write_manifest(items: list[dict]) -> None:
    path = _manifest_path()
    path.write_text(json.dumps(items, indent=2), encoding="utf-8")


def _safe_filename(name: str) -> str:
    base = Path(name or "document").name
    base = re.sub(r"[^\w.\- ()]+", "_", base).strip("._ ") or "document"
    return base[:160]


def list_documents() -> list[dict]:
    items = _read_manifest()
    uploads = _data_root() / "uploads"
    live = []
    for item in items:
        stored = item.get("storedName") or ""
        file_path = uploads / stored
        if not file_path.is_file():
            continue
        live.append(
            {
                "id": item.get("id"),
                "fileName": item.get("fileName"),
                "contentType": item.get("contentType") or "application/octet-stream",
                "sizeBytes": item.get("sizeBytes") or file_path.stat().st_size,
                "uploadedAt": item.get("uploadedAt"),
                "uploadedBy": item.get("uploadedBy") or "",
                "note": item.get("note") or "",
            }
        )
    return live


def save_document(
    *,
    filename: str,
    content: bytes,
    content_type: str | None,
    uploaded_by: str,
    note: str = "",
) -> dict:
    if not content:
        raise ValueError("Empty file.")
    if len(content) > _MAX_UPLOAD_BYTES:
        raise ValueError("File is too large (max 25 MB).")
    safe = _safe_filename(filename)
    ext = Path(safe).suffix.lower()
    if ext not in _ALLOWED_EXT:
        raise ValueError(
            "Unsupported file type. Allowed: " + ", ".join(sorted(_ALLOWED_EXT))
        )
    doc_id = uuid.uuid4().hex[:12]
    stored = f"{doc_id}_{safe}"
    dest = _data_root() / "uploads" / stored
    dest.write_bytes(content)
    item = {
        "id": doc_id,
        "fileName": safe,
        "storedName": stored,
        "contentType": content_type or "application/octet-stream",
        "sizeBytes": len(content),
        "uploadedAt": datetime.now(timezone.utc).isoformat(),
        "uploadedBy": uploaded_by or "",
        "note": (note or "").strip()[:500],
    }
    items = _read_manifest()
    items.insert(0, item)
    _write_manifest(items)
    return {
        "id": item["id"],
        "fileName": item["fileName"],
        "contentType": item["contentType"],
        "sizeBytes": item["sizeBytes"],
        "uploadedAt": item["uploadedAt"],
        "uploadedBy": item["uploadedBy"],
        "note": item["note"],
    }


def get_document_file(doc_id: str) -> tuple[Path, dict] | None:
    for item in _read_manifest():
        if item.get("id") != doc_id:
            continue
        path = _data_root() / "uploads" / (item.get("storedName") or "")
        if path.is_file():
            return path, item
    return None


def delete_document(doc_id: str) -> bool:
    items = _read_manifest()
    kept = []
    removed = None
    for item in items:
        if item.get("id") == doc_id:
            removed = item
        else:
            kept.append(item)
    if removed is None:
        return False
    path = _data_root() / "uploads" / (removed.get("storedName") or "")
    if path.is_file():
        path.unlink()
    _write_manifest(kept)
    return True


def ensure_seed_workbook_copy() -> None:
    """Copy repo workbook into /data when missing so OpenShift PVC keeps a copy."""
    dest = _data_root() / "AI_Use_Cases_Updated.xlsx"
    if dest.is_file():
        return
    src = resolve_use_cases_path()
    if src and src.is_file() and src.resolve() != dest.resolve():
        shutil.copy2(src, dest)

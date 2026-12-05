"""Read-only archive of explicitly published synthetic evaluations; never enumerate uploads."""

from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from fastapi.responses import FileResponse

ROOT = Path(__file__).resolve().parents[2] / "benchmarks/reports"
PUBLICATIONS = {
    "grounding-before": ("Grounding diagnostic · earlier revision", ("json",)),
    "grounding-after": ("Grounding diagnostic · revised policy", ("json",)),
    "local-smoke-verified": ("Local fixed vs adaptive · archived v1", ("json", "csv")),
}


def archived_file(report_id: str, file_format: Literal["json", "csv"]) -> FileResponse:
    item = PUBLICATIONS.get(report_id)
    if not item or file_format not in item[1]:
        raise HTTPException(404, "No such published report or format")
    filename = f"{report_id}.{file_format}"
    path = ROOT / filename
    if not path.is_file():
        raise HTTPException(503, "Published artifact is not installed")
    return FileResponse(
        path,
        filename=filename,
        headers={"Cache-Control": "private, no-cache"},
        media_type="application/json" if file_format == "json" else "text/csv",
    )

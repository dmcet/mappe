"""CV routes: create, parse, fix, confirm, delete."""

from __future__ import annotations

import shutil
from dataclasses import asdict
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlmodel import Session, select

from mappe.checks.completeness import check_cv
from mappe.checks.conversion import PdfRejected, read_pdf
from mappe.config import get_settings
from mappe.db import CV, Run, SavedSearch, Search
from mappe.domain.models import ParsedCV
from mappe.domain.summary import summarize
from mappe.runner.states import WORKING, CVStatus
from mappe.search.service import delete_saved, delete_search
from mappe.web.deps import SessionDep, engine_of, remove_run

router = APIRouter(prefix="/api/cvs")
PDF_NAME = "source.pdf"

# Fields the user can fill in directly; everything else is fixed by editing the Markdown.
QUICK_FIELDS: dict[str, str] = {
    "contact.email": "Email",
    "contact.phone": "Phone",
    "contact.city": "City",
    "contact.address": "Address",
    "notice_period": "Notice period",
    "earliest_start": "Earliest start",
    "salary_expectation": "Salary expectation",
    "work_permit": "Work permit / visa status",
}


class CVCreate(BaseModel):
    label: str
    markdown: str


class CVMarkdown(BaseModel):
    markdown: str


def _get(session: Session, cv_id: int) -> CV:
    cv = session.get(CV, cv_id)
    if cv is None:
        raise HTTPException(404, "CV not found")
    return cv


def _touch(session: Session, cv: CV) -> None:
    cv.updated_at = datetime.now(UTC)
    session.add(cv)
    session.commit()


def cv_summary(cv: CV, runs: int = 0) -> dict:
    return {
        "id": cv.id,
        "label": cv.label,
        "status": str(cv.status),
        "error": cv.error,
        "cost_usd": cv.cost_usd,
        "warnings": len(cv.warnings or []),
        "runs": runs,
        "roles_status": cv.roles_status,
        "has_pdf": bool(cv.source_file),
        "created_at": cv.created_at,
        "updated_at": cv.updated_at,
    }


def cv_detail(cv: CV, runs: int) -> dict:
    parsed = ParsedCV.model_validate(cv.parsed) if cv.parsed else None
    quick = {}
    if parsed:
        for key in QUICK_FIELDS:
            obj: object = parsed
            for part in key.split("."):
                obj = getattr(obj, part)
            quick[key] = obj or ""
    return cv_summary(cv, runs) | {
        "markdown": cv.markdown,
        "warnings": cv.warnings or [],
        "parsed": parsed.model_dump(mode="json") if parsed else None,
        "summary": asdict(summarize(parsed)) if parsed else None,
        "quick_fields": QUICK_FIELDS,
        "quick_values": quick,
        "roles": cv.roles or [],
        "roles_error": cv.roles_error,
    }


def _run_count(session: Session, cv_id: int) -> int:
    return len(session.exec(select(Run.id).where(Run.cv_id == cv_id)).all())


@router.get("")
def list_cvs(session: SessionDep) -> list[dict]:
    cvs = session.exec(select(CV).order_by(CV.created_at.desc())).all()  # type: ignore[attr-defined]
    return [cv_summary(cv, _run_count(session, cv.id)) for cv in cvs]


@router.post("", status_code=201)
def create_cv(body: CVCreate, request: Request, session: SessionDep) -> dict:
    if not body.label.strip() or not body.markdown.strip():
        raise HTTPException(400, "Label and CV text are required")
    cv = CV(label=body.label.strip(), markdown=body.markdown.strip())
    session.add(cv)
    session.commit()
    engine_of(request).enqueue_cv(cv.id)  # type: ignore[arg-type]
    return cv_detail(cv, 0)


@router.post("/pdf", status_code=201)
async def create_cv_from_pdf(
    request: Request, session: SessionDep, label: str = Query(...)
) -> dict:
    """Upload a CV as PDF (the request body). Claude transcribes it to Markdown, which the
    user checks before it is parsed. Refused before any Claude call if it isn't a usable PDF."""
    settings = get_settings()
    if not label.strip():
        raise HTTPException(400, "A label is required")
    limit = int(settings.cv.max_pdf_mb * 1024 * 1024)
    data = b""
    async for chunk in request.stream():
        data += chunk
        if len(data) > limit:
            raise HTTPException(413, f"The file is larger than {settings.cv.max_pdf_mb:g} MB")
    try:
        read_pdf(data, settings.cv.max_pdf_mb, settings.cv.max_pdf_pages)
    except PdfRejected as exc:
        raise HTTPException(400, str(exc)) from exc
    cv = CV(label=label.strip(), markdown="", status=CVStatus.CONVERTING)
    session.add(cv)
    session.commit()
    folder = settings.cvs_dir / str(cv.id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / PDF_NAME).write_bytes(data)
    cv.source_file = f"cvs/{cv.id}/{PDF_NAME}"
    session.add(cv)
    session.commit()
    engine_of(request).enqueue_cv(cv.id)  # type: ignore[arg-type]
    return cv_detail(cv, 0)


@router.get("/{cv_id}")
def get_cv(cv_id: int, session: SessionDep) -> dict:
    return cv_detail(_get(session, cv_id), _run_count(session, cv_id))


@router.get("/{cv_id}/source.pdf")
def get_cv_pdf(cv_id: int, session: SessionDep) -> FileResponse:
    """The uploaded PDF, shown next to its transcription."""
    cv = _get(session, cv_id)
    path = get_settings().data_dir / (cv.source_file or "missing")
    if not cv.source_file or not path.is_file():
        raise HTTPException(404, "This CV has no PDF")
    return FileResponse(path, media_type="application/pdf")


@router.post("/{cv_id}/convert")
def convert_again(cv_id: int, request: Request, session: SessionDep) -> dict:
    """Transcribe the uploaded PDF again (after a failure, or to start over)."""
    cv = _get(session, cv_id)
    if not cv.source_file:
        raise HTTPException(409, "This CV has no PDF")
    if cv.status in (CVStatus.CONVERTING, CVStatus.PARSING):
        raise HTTPException(409, "CV is being processed")
    cv.status, cv.parsed, cv.warnings, cv.error = CVStatus.CONVERTING, None, [], None
    _clear_roles(cv)
    _touch(session, cv)
    engine_of(request).enqueue_cv(cv_id)
    return cv_detail(cv, _run_count(session, cv_id))


@router.patch("/{cv_id}/fields")
def update_fields(cv_id: int, values: dict[str, str], session: SessionDep) -> dict:
    cv = _get(session, cv_id)
    if cv.status != CVStatus.WAITING_FOR_CONFIRMATION or not cv.parsed:
        raise HTTPException(409, "CV is not waiting for confirmation")
    data = dict(cv.parsed)
    data["contact"] = dict(data["contact"])
    for key in QUICK_FIELDS:
        if key not in values:
            continue
        value = values[key].strip() or None
        if key.startswith("contact."):
            data["contact"][key.removeprefix("contact.")] = value
        else:
            data[key] = value
    parsed = ParsedCV.model_validate(data)
    cv.parsed = parsed.model_dump(mode="json")
    cv.warnings = check_cv(parsed)
    _touch(session, cv)
    return cv_detail(cv, _run_count(session, cv_id))


@router.put("/{cv_id}/markdown")
def update_markdown(cv_id: int, body: CVMarkdown, request: Request, session: SessionDep) -> dict:
    """Save the edited Markdown and parse again (also retries a failed parse). For a PDF
    upload this is the gate: the user confirms the transcription, then the CV is parsed."""
    cv = _get(session, cv_id)
    if cv.status == CVStatus.PARSING:
        raise HTTPException(409, "CV is being parsed")
    if cv.status == CVStatus.CONVERTING:
        raise HTTPException(409, "The PDF is being transcribed")
    if not body.markdown.strip():
        raise HTTPException(400, "The CV text is empty")
    cv.markdown = body.markdown.strip()
    cv.status = CVStatus.PARSING
    cv.parsed = None
    cv.warnings = []
    cv.error = None
    _clear_roles(cv)
    _touch(session, cv)
    engine_of(request).enqueue_cv(cv_id)
    return cv_detail(cv, _run_count(session, cv_id))


def _clear_roles(cv: CV) -> None:
    cv.roles_status, cv.roles, cv.roles_error = None, [], None


@router.post("/{cv_id}/confirm")
def confirm(cv_id: int, request: Request, session: SessionDep) -> dict:
    """Confirm the CV, then suggest alternative roles for the job search in the background."""
    cv = _get(session, cv_id)
    if cv.status != CVStatus.WAITING_FOR_CONFIRMATION:
        raise HTTPException(409, "CV is not waiting for confirmation")
    cv.status = CVStatus.CONFIRMED
    cv.roles_status, cv.roles_error = "suggesting", None
    _touch(session, cv)
    engine_of(request).enqueue_cv(cv_id)
    return cv_detail(cv, _run_count(session, cv_id))


@router.post("/{cv_id}/roles")
def suggest_roles_again(cv_id: int, request: Request, session: SessionDep) -> dict:
    """Ask Claude for new role suggestions (one small call)."""
    cv = _get(session, cv_id)
    if cv.status != CVStatus.CONFIRMED:
        raise HTTPException(409, "Confirm the CV first")
    if cv.roles_status == "suggesting":
        raise HTTPException(409, "Roles are being suggested")
    cv.roles_status, cv.roles_error = "suggesting", None
    _touch(session, cv)
    engine_of(request).enqueue_cv(cv_id)
    return cv_detail(cv, _run_count(session, cv_id))


@router.delete("/{cv_id}", status_code=204)
def delete_cv(
    cv_id: int, request: Request, session: SessionDep, cascade: bool = Query(False)
) -> None:
    """Delete a CV. With ``cascade``, its applications are deleted too.

    Cost history (the usage ledger) is kept, so total spend stays correct.
    """
    cv = _get(session, cv_id)
    engine = engine_of(request)
    if cv.status in (CVStatus.PARSING, CVStatus.CONVERTING) or engine.is_busy("cv", cv_id):
        raise HTTPException(409, "The CV is being processed; delete it when that is done")
    runs = session.exec(select(Run).where(Run.cv_id == cv_id)).all()
    if runs and not cascade:
        raise HTTPException(409, f"The CV has {len(runs)} application(s); delete them too?")
    busy = [r.id for r in runs if r.status in WORKING or engine.is_busy("run", r.id)]
    if busy:
        raise HTTPException(409, f"Applications {busy} are still working; wait until they pause")
    for run in runs:
        remove_run(session, run)
    for saved in session.exec(select(SavedSearch).where(SavedSearch.cv_id == cv_id)).all():
        delete_saved(session, saved)
    session.flush()
    for search in session.exec(select(Search).where(Search.cv_id == cv_id)).all():
        delete_search(session, search)
    shutil.rmtree(get_settings().cvs_dir / str(cv_id), ignore_errors=True)  # the uploaded PDF
    session.delete(cv)
    session.commit()

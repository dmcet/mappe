"""A CV uploaded as PDF: accepted files, transcription, the comparison and the gate."""

import io

import pytest
from pypdf import PdfReader, PdfWriter
from sqlmodel import Session

from mappe.checks.conversion import PdfRejected, compare, read_pdf
from mappe.config import DEFAULT_CONFIG_PATH, get_settings, load_settings
from mappe.db import CV, get_engine, init_engine
from mappe.domain.conversion import ConvertedCV
from mappe.llm import client as llm
from mappe.llm import demo
from mappe.runner.engine import Engine
from mappe.runner.states import CVStatus
from mappe.steps.cv import convert_cv
from tests.pdfs import CV_LINES, CV_MARKDOWN, make_pdf
from tests.test_web import status_is, wait_for

PDF = make_pdf(CV_LINES)
TEXT = read_pdf(PDF, 5, 10)[0]


def encrypted(pdf: bytes) -> bytes:
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
    writer.encrypt("secret")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


# --- which files are accepted ------------------------------------------------------------


def test_text_and_pages_of_a_pdf():
    text, pages = read_pdf(make_pdf(CV_LINES, ["Seite zwei"]), 5, 10)
    assert pages == 2 and "Erika Beispiel" in text and "Seite zwei" in text


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"x" * (1024 * 1024 + 1), "larger than 1 MB"),
        (b"PK\x03\x04 a docx", "not a PDF"),
        (b"", "not a PDF"),
        (make_pdf(["a"], ["b"], ["c"]), "has 3 pages; a CV may have up to 2"),
        (make_pdf(), "no pages"),
        (b"%PDF-1.4\nthis is not a pdf at all", "can't be read"),
    ],
)
def test_unusable_files_are_rejected_with_a_reason(data, message):
    with pytest.raises(PdfRejected, match=message):
        read_pdf(data, max_mb=1, max_pages=2)


def test_password_protected_pdfs_are_rejected():
    with pytest.raises(PdfRejected, match="password-protected"):
        read_pdf(encrypted(PDF), 5, 10)


# --- comparing the transcription with the PDF's text ----------------------------------------


def test_a_faithful_transcription_has_no_warnings():
    assert compare(CV_MARKDOWN, TEXT, 1) == []
    # Formatting differences don't count: the phone number without spaces, a link's host.
    assert compare(CV_MARKDOWN.replace("+49 30 1234567", "+49301234567"), TEXT, 1) == []


def test_invented_numbers_and_addresses_are_reported():
    changed = CV_MARKDOWN.replace("12 Millionen", "15 Millionen").replace("erika@", "e.beispiel@")
    warnings = compare(changed + "\nhttps://other.example/profile\n", TEXT, 1)
    assert warnings == [
        "Numbers that are not in the PDF: 15",
        "Addresses that are not in the PDF: e.beispiel@example.com, other.example",
    ]
    many = compare(" ".join(str(n) for n in range(500, 512)), TEXT * 3, 1)
    assert "(+4 more)" in many[0]  # only a few examples are shown


def test_a_left_out_section_is_reported():
    (warning,) = compare("# Erika Beispiel\nSachbearbeiterin Haushalt\n", TEXT, 1)
    assert "of the PDF's words are missing" in warning and "berufserfahrung" in warning


def test_a_scan_cannot_be_compared():
    (warning,) = compare(CV_MARKDOWN, "  \n", 2)
    assert "scan" in warning
    assert "scan" in compare(CV_MARKDOWN, "x" * 150, 2)[0]  # too little text for two pages


# --- Claude gets the PDF itself -------------------------------------------------------------


def test_a_pdf_block_is_sent_as_a_document():
    content = llm._content([llm.Block(pdf=b"%PDF-1.4 x"), llm.Block("text", cache=True)], "task")
    assert content[0] == {
        "type": "document",
        "source": {"type": "base64", "media_type": "application/pdf", "data": "JVBERi0xLjQgeA=="},
    }
    assert content[1] == {"type": "text", "text": "text", "cache_control": {"type": "ephemeral"}}
    assert content[2] == {"type": "text", "text": "task"}


def test_demo_mode_and_config_know_the_step():
    answer = demo.demo_response("convert_cv", ConvertedCV)
    assert answer.markdown.startswith("# Jane Doe")
    settings = load_settings(DEFAULT_CONFIG_PATH)
    assert settings.llm_for("convert_cv").model == "claude-haiku-5-5"
    assert (settings.cv.max_pdf_mb, settings.cv.max_pdf_pages) == (5, 10)
    assert llm.load_prompt("convert_cv").startswith("You transcribe a CV from a PDF")


# --- the whole flow through the API ---------------------------------------------------------


def upload(client, data=PDF, label="Mein CV"):
    return client.post(
        "/api/cvs/pdf",
        params={"label": label},
        content=data,
        headers={"Content-Type": "application/pdf"},
    )


def test_upload_transcribe_check_and_parse(client, fake_llm):
    fake_llm.results["convert_cv"] = ConvertedCV(markdown=CV_MARKDOWN + "\nTel. 0170 9999999\n")
    resp = upload(client)
    assert resp.status_code == 201, resp.text
    cv = resp.json()
    assert cv["status"] == "converting" and cv["has_pdf"] and cv["markdown"] == ""

    data = wait_for(client, f"/api/cvs/{cv['id']}", status_is("waiting_for_markdown"))
    assert data["markdown"].startswith("# Erika Beispiel") and data["parsed"] is None
    assert data["warnings"] == ["Numbers that are not in the PDF: 0170, 9999999"]
    assert data["cost_usd"] > 0
    call = next(c for c in fake_llm.calls if c["step"] == "convert_cv")
    assert call["blocks"][0].pdf == PDF and "<instructions>" in call["blocks"][1].text
    assert not any(c["step"] == "parse_cv" for c in fake_llm.calls)  # not before the user agrees

    pdf = client.get(f"/api/cvs/{cv['id']}/source.pdf")
    assert pdf.content == PDF and pdf.headers["content-type"] == "application/pdf"
    assert "content-disposition" not in pdf.headers  # shown in the page, not downloaded

    # The gate: the user corrects the Markdown and has the CV read.
    assert client.put(f"/api/cvs/{cv['id']}/markdown", json={"markdown": " "}).status_code == 400
    resp = client.put(f"/api/cvs/{cv['id']}/markdown", json={"markdown": CV_MARKDOWN})
    assert resp.json()["status"] == "parsing"
    data = wait_for(client, f"/api/cvs/{cv['id']}", status_is("waiting_for_confirmation"))
    assert data["markdown"] == CV_MARKDOWN.strip() and data["parsed"] and data["has_pdf"]

    # Starting over from the PDF is possible at any time; deleting removes the file.
    again = client.post(f"/api/cvs/{cv['id']}/convert").json()
    assert again["status"] == "converting" and again["parsed"] is None
    wait_for(client, f"/api/cvs/{cv['id']}", status_is("waiting_for_markdown"))
    folder = get_settings().cvs_dir / str(cv["id"])
    assert (folder / "source.pdf").is_file()
    assert client.delete(f"/api/cvs/{cv['id']}").status_code == 204
    assert not folder.exists()


def test_uploads_are_refused_before_any_claude_call(client, fake_llm, monkeypatch):
    assert upload(client, b"not a pdf").status_code == 400
    assert (
        upload(client, encrypted(PDF)).json()["detail"].startswith("The PDF is password-protected")
    )
    assert upload(client, label=" ").status_code == 400
    assert client.post("/api/cvs/pdf", content=PDF).status_code == 422  # no label
    too_big = upload(client, b"%PDF-" + b"x" * (6 * 1024 * 1024))
    assert too_big.status_code == 413 and "5 MB" in too_big.json()["detail"]
    assert fake_llm.calls == [] and client.get("/api/cvs").json() == []


def test_failed_transcription_can_be_retried(client, fake_llm):
    fake_llm.error = RuntimeError("overloaded")
    cv = upload(client).json()
    data = wait_for(client, f"/api/cvs/{cv['id']}", status_is("failed"))
    assert data["error"] == "overloaded" and data["markdown"] == ""

    fake_llm.error = None
    fake_llm.results["convert_cv"] = ConvertedCV(markdown="  ")
    client.post(f"/api/cvs/{cv['id']}/convert")
    data = wait_for(client, f"/api/cvs/{cv['id']}", status_is("failed"))
    assert "empty" in data["error"]

    fake_llm.results["convert_cv"] = ConvertedCV(markdown=CV_MARKDOWN)
    client.post(f"/api/cvs/{cv['id']}/convert")
    data = wait_for(client, f"/api/cvs/{cv['id']}", status_is("waiting_for_markdown"))
    assert data["warnings"] == [] and data["error"] is None


def test_pasted_cvs_have_no_pdf_and_busy_cvs_are_left_alone(client, fake_llm):
    pasted = client.post("/api/cvs", json={"label": "Pasted", "markdown": "# Jane"}).json()
    assert pasted["has_pdf"] is False
    assert client.get(f"/api/cvs/{pasted['id']}/source.pdf").status_code == 404
    assert client.post(f"/api/cvs/{pasted['id']}/convert").status_code == 409

    with Session(get_engine()) as session:
        busy = CV(label="Busy", markdown="", status=CVStatus.CONVERTING, source_file="cvs/0/x.pdf")
        session.add(busy)
        session.commit()
        busy_id = busy.id
    assert client.post(f"/api/cvs/{busy_id}/convert").status_code == 409
    assert client.put(f"/api/cvs/{busy_id}/markdown", json={"markdown": "x"}).status_code == 409
    assert client.delete(f"/api/cvs/{busy_id}").status_code == 409
    assert client.get(f"/api/cvs/{busy_id}/source.pdf").status_code == 404  # the file is gone


async def test_interrupted_transcriptions_resume_and_stale_jobs_do_nothing(tmp_path, fake_llm):
    db = init_engine(f"sqlite:///{tmp_path / 'test.db'}")
    settings = load_settings(DEFAULT_CONFIG_PATH)
    with Session(db) as session:
        converting = CV(label="a", markdown="", status=CVStatus.CONVERTING, source_file="x.pdf")
        no_file = CV(label="b", markdown="", status=CVStatus.CONVERTING)
        parsed = CV(label="c", markdown="#", status=CVStatus.CONFIRMED, source_file="x.pdf")
        session.add_all([converting, no_file, parsed])
        session.commit()
        ids = [converting.id, no_file.id, parsed.id]
    engine = Engine(settings)
    engine._requeue_interrupted()
    assert {(j["kind"], j["id"]) for j in engine.queued()} == {("cv", ids[0]), ("cv", ids[1])}

    for cv_id in (ids[1], ids[2], 9999):  # nothing to transcribe: no call, no change
        await convert_cv(cv_id, settings)
    assert fake_llm.calls == []

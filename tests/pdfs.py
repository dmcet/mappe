"""Tiny PDFs for tests, written by hand (no PDF library needed to create them)."""


def make_pdf(*pages: list[str]) -> bytes:
    """A PDF with one page per list of text lines (Helvetica, a real text layer)."""
    objects: list[bytes] = []
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    objects.append(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    )
    for i, lines in enumerate(pages):
        text = ["BT /F1 11 Tf 50 780 Td 14 TL"]
        for line in lines:
            escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            text.append(f"({escaped}) Tj T*")
        text.append("ET")
        stream = "\n".join(text).encode("cp1252")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {5 + 2 * i} 0 R "
            "/Resources << /Font << /F1 3 0 R >> >> >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    out = b"%PDF-1.4\n"
    offsets = []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return out


CV_LINES = [
    "Erika Beispiel",
    "Sachbearbeiterin Haushalt",
    "erika@example.com  +49 30 1234567  Berlin",
    "www.example.org/erika",
    "Berufserfahrung",
    "Sachbearbeiterin Haushalt, Stadt Beispielstadt (01/2019 - heute)",
    "Haushaltsplanung fuer drei Aemter mit einem Volumen von 12 Millionen Euro",
    "Verwaltungsfachangestellte, Landratsamt Musterkreis (09/2014 - 12/2018)",
    "Bearbeitung von Antraegen im Buergeramt",
    "Kenntnisse",
    "Haushaltsrecht, Doppik, Microsoft Office",
]

CV_MARKDOWN = """# Erika Beispiel
Sachbearbeiterin Haushalt
erika@example.com · +49 30 1234567 · Berlin · www.example.org/erika

## Berufserfahrung
### Sachbearbeiterin Haushalt, Stadt Beispielstadt (01/2019 - heute)
- Haushaltsplanung fuer drei Aemter mit einem Volumen von 12 Millionen Euro

### Verwaltungsfachangestellte, Landratsamt Musterkreis (09/2014 - 12/2018)
- Bearbeitung von Antraegen im Buergeramt

## Kenntnisse
Haushaltsrecht, Doppik, Microsoft Office
"""

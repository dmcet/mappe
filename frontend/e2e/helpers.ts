import { expect, type Page } from "@playwright/test";

export const SAMPLE_CV = `# Erika Mustermann
erika@example.com · +49 170 1234567 · Berlin

## Erfahrung
### Senior Backend Engineer, Beispiel GmbH (2020 – heute)
- Python-Services mit FastAPI entwickelt
`;

export const SAMPLE_LISTING = `Backend Engineer (m/w/d) bei Beispiel AG, Berlin.
Wir suchen Verstärkung mit Python, FastAPI und PostgreSQL.`;

/** A unique label, so tests don't depend on what earlier tests left in the database. */
export const unique = (prefix: string) => `${prefix} ${Date.now().toString(36)}`;

/** Add a CV through the UI and confirm it; ends on the CV page. */
export async function addConfirmedCv(page: Page, label: string) {
  await page.goto("/cvs");
  await page.getByLabel("Label").fill(label);
  await page.getByLabel("CV (Markdown)").fill(SAMPLE_CV);
  await page.getByRole("button", { name: "Parse CV" }).click();
  await expect(page).toHaveURL(/\/cvs\/\d+$/);
  await page.getByRole("button", { name: /^Confirm CV/ }).click();
  await expect(page.getByRole("button", { name: /^Confirm CV/ })).toBeHidden();
}

/** The CV picker of "New application" (its accessible name includes the chosen option). */
export const cvSelect = (page: Page) => page.locator("label").filter({ hasText: /^CV/ }).locator("select");

/** A one-page PDF with a text layer (written by hand, see tests/pdfs.py). */
export const SAMPLE_PDF = "%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n2 0 obj\n<< /Type /Pages /Kids [4 0 R] /Count 1 >>\nendobj\n3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>\nendobj\n4 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 5 0 R /Resources << /Font << /F1 3 0 R >> >> >>\nendobj\n5 0 obj\n<< /Length 168 >>\nstream\nBT /F1 11 Tf 50 780 Td 14 TL\n(Jane Doe) Tj T*\n(Senior Backend Engineer) Tj T*\n(jane@example.com  Berlin) Tj T*\n(Acme GmbH 04/2021) Tj T*\n(Own the payments API) Tj T*\nET\nendstream\nendobj\nxref\n0 6\n0000000000 65535 f \n0000000009 00000 n \n0000000058 00000 n \n0000000115 00000 n \n0000000212 00000 n \n0000000338 00000 n \ntrailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n557\n%%EOF\n";

import { expect, test } from "@playwright/test";
import { SAMPLE_PDF, unique } from "./helpers";

test("upload a CV as PDF, check the transcription and have it read", async ({ page }) => {
  const label = unique("E2E PDF");
  await page.goto("/cvs");
  await page.getByLabel("Label").fill(label);
  await page.getByLabel(/^CV as PDF/).setInputFiles({
    name: "cv.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from(SAMPLE_PDF, "latin1"),
  });
  await page.getByRole("button", { name: "Upload PDF" }).click();
  await expect(page).toHaveURL(/\/cvs\/\d+$/);

  // Demo mode always "transcribes" the sample CV; nothing is extracted before the user agrees.
  await expect(page.getByRole("heading", { name: "Check the text" })).toBeVisible();
  await expect(page.getByLabel("CV text (Markdown)")).toHaveValue(/# Jane Doe/);
  await expect(page.locator("iframe.pdf-preview")).toHaveAttribute("src", /\/api\/cvs\/\d+\/source\.pdf$/);
  await expect(page.getByRole("button", { name: /^Confirm CV/ })).toHaveCount(0);

  await page.getByRole("button", { name: "The text is right: read my CV" }).click();
  await expect(page.getByRole("button", { name: /^Confirm CV/ })).toBeVisible();
});

test("a file that is not a PDF is refused", async ({ page }) => {
  await page.goto("/cvs");
  await page.getByLabel("Label").fill(unique("E2E not a PDF"));
  await page.getByLabel(/^CV as PDF/).setInputFiles({
    name: "cv.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("just text"),
  });
  await page.getByRole("button", { name: "Upload PDF" }).click();
  await expect(page.getByText("The file is not a PDF")).toBeVisible();
});

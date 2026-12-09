"""Claude's answer when it transcribes a PDF CV to Markdown."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ConvertedCV(BaseModel):
    markdown: str = Field(description="The whole CV as Markdown, transcribed verbatim")

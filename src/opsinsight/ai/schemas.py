from typing import List
from pydantic import BaseModel, Field


class ErrorExplanation(BaseModel):
    """
    Beginner-friendly breakdown of what went wrong, why it happened,
    and how the patch resolves the issue.
    """
    what_went_wrong: str = Field(
        ...,
        description="Plain-English summary of the error/crash without heavy jargon."
    )
    why_it_happened: str = Field(
        ...,
        description="Step-by-step explanation of the bug in the user's code."
    )
    how_the_fix_works: str = Field(
        ...,
        description="Beginner-friendly explanation of how the patch resolves the bug."
    )


class CodeEdit(BaseModel):
    """
    A single targeted code edit on a target file using exact search and replace blocks.
    """
    file_path: str = Field(
        ...,
        description="Relative or absolute path of the target file to edit."
    )
    search_block: str = Field(
        ...,
        description="Exact code block inside the file to be replaced (must match whitespace and indentation)."
    )
    replace_block: str = Field(
        ...,
        description="Exact replacement code block."
    )


class PatchProposal(BaseModel):
    """
    Structured patch proposal returned by the LLM Brain, containing
    beginner-friendly explanations and a list of exact code edits.
    """
    explanation: ErrorExplanation = Field(
        ...,
        description="Clear, beginner-friendly explanation breakdown."
    )
    confidence: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Confidence score for the patch between 0.0 and 1.0."
    )
    edits: List[CodeEdit] = Field(
        ...,
        description="List of targeted code edits to apply."
    )

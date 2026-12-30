from pydantic import BaseModel, Field, model_validator


class Item(BaseModel):
    """A single entry extracted from the bulletin — one entity's announcement."""

    part: str
    subpart: str | None = None
    entity: str = Field(description="Entity name (H4 text)")
    body: str
    final_line: str
    from_page: int
    to_page: int

    @model_validator(mode="before")
    @classmethod
    def _extract_final_line(cls, values: object) -> object:
        """Fallback Nación-only trailer split when caller did not set final_line.

        ItemSplitter._flush() is the source of truth in the real pipeline: when
        a profile has final_line_pattern it always passes an explicit
        final_line (including ""), and this validator must not touch it.
        """
        if not isinstance(values, dict) or "final_line" in values:
            return values
        if "body" not in values:
            return values
        body: str = values["body"]
        lines = body.split("\n")
        if lines and lines[-1].strip().startswith("e."):
            return {
                **values,
                "body": "\n".join(lines[:-1]).strip(),
                "final_line": lines[-1].strip(),
            }
        return {**values, "final_line": ""}

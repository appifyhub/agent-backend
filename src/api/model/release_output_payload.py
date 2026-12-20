from pydantic import BaseModel


class ReleaseOutputPayload(BaseModel):
    release_output_b64: str
    existing_pr_body_b64: str | None = None

from pydantic import BaseModel


class LabelInput(BaseModel):
    payload: dict


class LabelEntry(BaseModel):
    id: int
    workshop: str
    code: str
    status: str
    run_id: int | None
    ticket_id: str | None
    reserved_at: int | None
    expires_at: int | None
    dispensed_at: int | None
    created_by: str
    created_at: int

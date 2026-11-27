from fastapi import APIRouter, Depends

from src.config.resources import engine
from src.controllers.access import identity, operator
from src.controllers.workbench import register_labels
from src.schemas.labels import LabelEntry, LabelInput
from src.services import labels

router = APIRouter(prefix="/labels", tags=["SpareLabels"])


@router.get("", response_model=list[LabelEntry], dependencies=[Depends(identity)])
def list_labels():
    with engine.connect() as db:
        return labels.list_entries(db)


@router.post("", response_model=list[LabelEntry], status_code=201)
def register(form: LabelInput, user=Depends(operator)):
    return register_labels(form, user)

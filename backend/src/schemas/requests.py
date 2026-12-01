from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints
from typing import Annotated

from src.constants.workflow import Decision

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Request):
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class Import(Request):
    name: Name
    csv: Annotated[str, StringConstraints(min_length=1, max_length=1_000_000)]


class RunRequest(Request):
    dataset_id: Annotated[str, StringConstraints(min_length=36, max_length=36)]
    label: Name
    parameter: FiniteFloat


class BlindBatchRequest(Request):
    name: Name
    csv: Annotated[str, StringConstraints(min_length=1, max_length=2_000_000)]


class BlindTrialRequest(Request):
    blind_batch_id: Annotated[str, StringConstraints(min_length=36, max_length=36)]
    model_dataset_id: Annotated[str, StringConstraints(min_length=36, max_length=36)]
    candidate_version: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=40)]
    label: Name
    parameter: FiniteFloat = 0.95


class ReviewRequest(Request):
    decision: Decision
    samples: Annotated[list[Annotated[str, StringConstraints(min_length=1, max_length=120)]], Field(max_length=500)]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=1000)]

"""Shared execution contract. No provider or database dependencies."""

from typing import Literal
from pydantic import BaseModel, PrivateAttr
from app.assistant.response_scope import Reply


class Plan(BaseModel):
    model_config = {"validate_assignment": True}
    route: Literal["NONE", "CLARIFY", "SQL", "HYBRID", "VECTOR"] = "CLARIFY"
    intent: Literal[
        "help",
        "lookup",
        "rank",
        "recurrence",
        "count",
        "average",
        "group",
        "recommend",
        "search",
    ] = "help"
    active: str | None = None
    filters: dict[str, str] = {}
    matched: list[str] = []
    reranked: bool = False
    rejection_stage: (
        Literal["similarity", "pair_support", "observations", "scope"] | None
    ) = None
    _synthetic_guidance: str | None = PrivateAttr(default=None)
    _versions: dict[str, str] = PrivateAttr(default_factory=dict)
    procedure_version: str | None = None
    population: list[str] | None = None
    focus: str = ""
    reply: Reply | None = None
    fields: list[str] = []
    order: Literal["oldest", "newest"] | None = None
    limit: int = 10
    semantic: str = ""
    operations: list[str] = []
    clarification: str = "Which incident ID or symptoms should I investigate?"

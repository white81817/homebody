from typing import Literal

from fastapi import APIRouter, Header, Request
from pydantic import Field

from ..errors import ApiError
from ..extraction import seconds_to_utc_midnight, utc_day
from ..plan.schema import Model, PlanV1
from ..planner.audit import AuditResult, audit_plan, autofix_plan
from ..planner.service import chat
from .routes import Project

router = APIRouter(prefix="/api/projects/{project_id}/planner")


class Input(Model):
    plan: PlanV1


class Turn(Model):
    role: Literal["user", "assistant"]
    content: str


class Chat(Input):
    message: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    history: list[Turn] = Field(default_factory=list)
    mode: Literal["auto", "propose", "refine"] = "auto"


class AuditSummary(Model):
    score: int
    issue_count: int
    critical_count: int


class PlannerProposal(Model):
    id: str
    title: str
    summary: str
    style_tag: str
    plan: PlanV1
    audit_summary: AuditSummary


class PlannerResponse(Model):
    reply: str
    proposals: list[PlannerProposal]


class FixResponse(Model):
    plan: PlanV1
    changes: list[str]
    summary: str
    audit: AuditResult


def catalog(request, project, body):
    if body.plan.id != project["id"]:
        raise ApiError(422, "PLAN_ID", "平面圖與專案不符。")
    items, _ = request.app.state.catalog.search(
        style=None, category=None, q=None, min_price=None, max_price=None, limit=1000, offset=0
    )
    return {i.id: i for i in items}


@router.post("/audit")
def audit(project: Project, request: Request, body: Input) -> AuditResult:
    return audit_plan(body.plan, catalog(request, project, body))


@router.post("/autofix", response_model=FixResponse)
def fix(project: Project, request: Request, body: Input):
    plan, changes, result = autofix_plan(body.plan, catalog(request, project, body))
    return dict(
        plan=plan,
        changes=changes,
        summary=f"已調整 {len(changes)} 件家具。"
        if changes
        else "目前沒有可自動改善的位置，請參考健檢建議。",
        audit=result,
    )


@router.post("/chat", response_model=PlannerResponse, response_model_exclude_none=True)
def converse(project: Project, request: Request, body: Chat, x_account_token: str | None = Header(None)):
    state = request.app.state
    state.limits.ai(request, project["id"], x_account_token)
    items = catalog(request, project, body)
    if state.db.reserve_usage([("planner_day", utc_day(), state.settings.daily_planner_limit)]):
        raise ApiError(
            429, "DAILY_QUOTA", "今日規劃次數已達上限，請明天再試。", retry_after=seconds_to_utc_midnight()
        )
    return chat(body, items, state.settings)

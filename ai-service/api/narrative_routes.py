from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from dataclasses import asdict, replace

from fastapi import APIRouter, BackgroundTasks, Body, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse

from api.deps import (
    get_bootstrap_service,
    get_brainstorm_service,
    get_narrative_repository,
    get_narrative_service,
    get_revision_analysis_service,
    get_settings,
    get_semantic_materializer,
    get_writing_service,
    require_service_token,
)
from api.plan_routes import router as plan_router, legacy_scope, guard_manual_autonomy, manual_plan, principal as plan_principal, service_principal
from api.setup_schemas import (
    SetupRequest,
    SetupReviewRequest,
    SetupActivationRequest,
    SetupRuleAmendmentProposalRequest,
    SetupRuleAmendmentDecisionRequest,
)
from api.setup_auth import setup_principal, identity_headers, SetupValidationRoute
from application.setup_service import SetupService, SetupFailure, public_job
from api.schemas import (
    EventCorrectionRequest,
    BaselineActivationRequest,
    EntityMergeRequest,
    EntityRetireRequest,
    FactCorrectionRequest,
    IdeaBootstrapRequest,
    ManuscriptBootstrapRequest,
    ProposalDecisionRequest,
    ProposalEditAcceptRequest,
    ProposalGroupAcceptRequest,
    ProposalGroupRejectRequest,
    ProposalRejectRequest,
    RevisionAnalysisRequest,
    StoryPlanCreateRequest,
    StoryPlanObjectiveUpdateRequest,
    AutonomousRunCreateRequest,
    AutonomousRunUpdateRequest,
    AutonomousRunStopRequest,
    WritingGenerationRequest,
)
from api.brainstorm_schemas import BrainstormRequest
from domain.models import AutonomousRun, StoryPlan, StoryPlanObjective
from application.narrative_service import NarrativeApplicationService
from application.semantic_memory_service import refresh_semantic_memory_safely
from application.bootstrap_service import ManuscriptBootstrapService
from application.writing_service import WritingService
from application.ports import ContentHashMismatchError, RevisionNotFoundError
from application.revision_analysis_service import RevisionAnalysisService
from domain.errors import (
    BootstrapConflictError,
    ActiveRunConflictError,
    ContextRoutingUnresolvedError,
    IdempotencyConflictError,
    BaselineReviewRequiredError,
    BootstrapLimitExceededError,
    OptimisticLockError,
    ProposalAlreadyDecidedError,
    SelectionOutOfBoundsError,
    WritingGenerationNotFoundError,
)
from domain.projection import DuplicateEventError, ProjectionError


import logging
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/v1", tags=["narrative-memory"], dependencies=[Depends(require_service_token)], route_class=SetupValidationRoute)
internal_router = APIRouter(prefix="/internal/v1", tags=["internal-writing"], dependencies=[Depends(require_service_token)])


def _invalid_projection_detail(error: ProjectionError) -> dict[str, str]:
    detail = {"code": "INVALID_PROJECTION", "message": str(error)}
    if isinstance(error, DuplicateEventError):
        detail["reason"] = "duplicate_event"
    return detail



@router.get("/story-brains/by-novel/{novel_id}")
def get_story_brain_by_novel(
    novel_id: str,
    service: NarrativeApplicationService = Depends(get_narrative_service),
):
    return {
        "data": service.get_story_brain_summary(novel_id),
        "meta": {"schema_version": 1},
    }


@router.post("/story-brains/bootstrap/from-manuscript", status_code=202)
def bootstrap_from_manuscript(
    payload: ManuscriptBootstrapRequest,
    background_tasks: BackgroundTasks,
    tenant_id: str = Header(..., alias="X-Tenant-Id"),
    request_id: str = Header(..., alias="X-Request-Id"),
    service: ManuscriptBootstrapService = Depends(get_bootstrap_service),
):
    try:
        job = service.start(
            tenant_id=tenant_id,
            idempotency_key=payload.idempotency_key,
            novel_id=payload.novel_id,
            revisions=[item.model_dump() for item in payload.revisions],
            locale=payload.locale,
            options=payload.options.model_dump(),
        )
    except BootstrapConflictError as exc:
        raise HTTPException(503 if exc.code == 'BOOTSTRAP_REQUIRES_POSTGRES' else 409, detail={'code': exc.code}) from exc
    except PermissionError as exc:
        raise HTTPException(403, detail={'code': str(exc)}) from exc
    except IdempotencyConflictError as exc:
        raise HTTPException(409, detail={'code': 'IDEMPOTENCY_CONFLICT'}) from exc
    except RevisionNotFoundError as exc:
        raise HTTPException(404, detail={"code": "REVISION_NOT_FOUND"}) from exc
    except ContentHashMismatchError as exc:
        raise HTTPException(422, detail={"code": "CONTENT_HASH_MISMATCH"}) from exc
    except BootstrapLimitExceededError as exc:
        raise HTTPException(
            422, detail={"code": "BOOTSTRAP_LIMIT_EXCEEDED", "details": exc.details}
        ) from exc
    if job.status == "queued":
        background_tasks.add_task(service.process, job.job_id)
    return {
        "data": {
            "job_id": job.job_id,
            "story_brain_id": payload.novel_id,
            "status": job.status,
        },
        "meta": {"request_id": request_id, "schema_version": 1},
    }


@router.post("/story-brains/bootstrap/from-idea", status_code=202)
def bootstrap_from_idea(
    payload: SetupRequest | IdeaBootstrapRequest,
    tenant_id: str = Header(..., alias="X-Tenant-Id"),
    request_id: str = Header(..., alias="X-Request-Id"),
    author_id: str | None = Header(None, alias="X-Author-Id"),
    service: ManuscriptBootstrapService = Depends(get_bootstrap_service),
    request: Request = None,
):
    try:
        if isinstance(payload, SetupRequest):
            tenant_id, author_id = setup_principal(request, service)
            job = SetupService(service).start(payload, tenant_id=tenant_id, actor_id=author_id)
        else:
            job = service.start_from_idea(
                tenant_id=tenant_id,
                idempotency_key=payload.idempotency_key,
                novel_id=payload.novel_id,
                idea=payload.idea,
                mode=payload.mode,
                outline=payload.outline,
                locale=payload.locale,
                preferences=payload.preferences.model_dump(exclude_none=True),
                author_constraints=payload.author_constraints,
            )
    except KeyError:
        raise HTTPException(404, detail={'code':'SETUP_NOT_FOUND'}) from None
    except SetupFailure as exc:
        raise HTTPException(exc.status, detail={'code':exc.code}) from None
    except BootstrapConflictError as exc:
        raise HTTPException(503 if exc.code == 'BOOTSTRAP_REQUIRES_POSTGRES' else 409, detail={'code': exc.code}) from exc
    except PermissionError as exc:
        raise HTTPException(403, detail={'code': str(exc)}) from exc
    except IdempotencyConflictError as exc:
        raise HTTPException(409, detail={'code': 'IDEMPOTENCY_CONFLICT'}) from exc
    except OptimisticLockError as exc:
        raise HTTPException(409, detail={'code': 'BRAIN_VERSION_CONFLICT'}) from exc
    except ValueError as exc:
        raise HTTPException(422, detail={"code": "EXTRACT_NOT_IMPLEMENTED" if str(exc) == "EXTRACT_NOT_IMPLEMENTED" else "INVALID_IDEA", "message": str(exc)}) from exc
    return {
        "data": {
            "job_id": job.job_id,
            "story_brain_id": payload.novel_id,
            "status": job.status,
        },
        "meta": {"request_id": request_id, "schema_version": 1},
    }


def compute_plan_input_hash(
    novel_id: str,
    source_outline: str | None,
    objectives: list[Any] | tuple[Any, ...],
) -> str:
    canonical_objs = []
    for obj in objectives:
        canonical_objs.append({
            "order_index": int(getattr(obj, "order_index", 0) if not isinstance(obj, dict) else obj.get("order_index", 0)),
            "title": str(getattr(obj, "title", "") if not isinstance(obj, dict) else obj.get("title", "")).strip(),
            "description": str(getattr(obj, "description", "") if not isinstance(obj, dict) else obj.get("description", "")).strip(),
            "target_chapter": getattr(obj, "target_chapter", None) if not isinstance(obj, dict) else obj.get("target_chapter"),
            "objective_type": str(getattr(obj, "objective_type", "chapter_goal") if not isinstance(obj, dict) else obj.get("objective_type", "chapter_goal")).strip(),
            "metadata": dict(getattr(obj, "metadata", {}) or {} if not isinstance(obj, dict) else obj.get("metadata", {}) or {}),
        })
    canonical_objs.sort(key=lambda x: x["order_index"])
    payload = {
        "novel_id": str(novel_id).strip(),
        "source_outline": (source_outline or "").strip(),
        "objectives": canonical_objs,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


router.include_router(plan_router)

@router.post("/story-plans", status_code=201)
def create_story_plan(
    payload: StoryPlanCreateRequest,
    tenant_id: str = Header(..., alias="X-Tenant-Id"),
    request_id: str = Header(..., alias="X-Request-Id"),
    author_id: str | None = Header(None, alias="X-Author-Id"),
    request: Request = None,
    response: Response = None,
    repository = Depends(get_narrative_repository),
):
    legacy_scope(request,repository,novel_id=payload.novel_id)
    if response is not None:response.headers['Cache-Control']='no-store'
    source_outline = (payload.source_outline or "").strip()
    outline_hash = hashlib.sha256(source_outline.encode("utf-8")).hexdigest() if source_outline else ""
    input_hash = compute_plan_input_hash(payload.novel_id, source_outline, payload.objectives)

    plan_id = str(uuid.uuid4())
    objectives = tuple(
        StoryPlanObjective(
            objective_id=str(uuid.uuid4()),
            order_index=obj.order_index,
            title=obj.title,
            description=obj.description,
            target_chapter=obj.target_chapter,
            objective_type=obj.objective_type,
            status="pending",
            metadata=dict(obj.metadata or {}),
        )
        for obj in payload.objectives
    )
    plan = StoryPlan(
        plan_id=plan_id,
        novel_id=payload.novel_id,
        tenant_id=tenant_id,
        plan_version=1,
        status="draft",
        objectives=objectives,
        source_outline=source_outline,
        source_outline_hash=outline_hash,
        idempotency_key=payload.idempotency_key,
        input_hash=input_hash,
        created_by=author_id,
    )
    try:
        created = repository.create_story_plan(plan)
    except IdempotencyConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "IDEMPOTENCY_CONFLICT", "message": str(exc)},
        ) from exc

    return {
        "data": asdict(created),
        "meta": {"request_id": request_id, "schema_version": 1},
    }


@router.get("/story-plans/by-novel/{novel_id}/active")
def get_active_story_plan(
    novel_id: str,
    request_id: str = Header(..., alias="X-Request-Id"),
    request: Request = None,
    response: Response = None,
    repository = Depends(get_narrative_repository),
):
    legacy_scope(request,repository,novel_id=novel_id,active_only=True)
    if response is not None:response.headers['Cache-Control']='no-store'
    plan = repository.get_active_story_plan(novel_id)
    if not plan:
        raise HTTPException(404, detail={"code": "PLAN_NOT_FOUND", "message": "No active story plan found"})
    # Live retest 3 (P3): the web could not tell why Full auto was unavailable.
    blocked = "MANUAL_PLAN_AUTONOMY_NOT_AVAILABLE" if manual_plan(repository, novel_id, plan.plan_id) else None
    return {
        "data": {**asdict(plan), "autonomy_blocked": blocked},
        "meta": {"request_id": request_id, "schema_version": 1},
    }


@router.get("/story-plans/by-novel/{novel_id}")
def list_story_plans(
    novel_id: str,
    request_id: str = Header(..., alias="X-Request-Id"),
    request: Request = None,
    response: Response = None,
    repository = Depends(get_narrative_repository),
):
    legacy_scope(request,repository,novel_id=novel_id)
    if response is not None:response.headers['Cache-Control']='no-store'
    plans = repository.list_story_plans(novel_id)
    return {
        "data": [asdict(p) for p in plans],
        "meta": {"request_id": request_id, "schema_version": 1},
    }


@router.get("/story-plans/{plan_id}")
def get_story_plan(
    plan_id: str,
    request_id: str = Header(..., alias="X-Request-Id"),
    request: Request = None,
    response: Response = None,
    repository = Depends(get_narrative_repository),
):
    legacy_scope(request,repository,plan_id=plan_id)
    if response is not None:response.headers['Cache-Control']='no-store'
    plan = repository.get_story_plan(plan_id)
    if not plan:
        raise HTTPException(404, detail={"code": "PLAN_NOT_FOUND", "message": f"StoryPlan {plan_id} not found"})
    return {
        "data": asdict(plan),
        "meta": {"request_id": request_id, "schema_version": 1},
    }


@router.post("/story-plans/{plan_id}/activate")
def activate_story_plan(
    plan_id: str,
    novel_id: str = Query(..., description="Target novel id"),
    request_id: str = Header(..., alias="X-Request-Id"),
    request: Request = None,
    response: Response = None,
    repository = Depends(get_narrative_repository),
):
    legacy_scope(request,repository,novel_id=novel_id,plan_id=plan_id)
    if response is not None:response.headers['Cache-Control']='no-store'
    try:
        plan = repository.activate_story_plan(novel_id, plan_id)
    except BootstrapConflictError as exc:
        raise HTTPException(409,detail={'code':exc.code}) from None
    except KeyError as exc:
        raise HTTPException(404, detail={"code": "PLAN_NOT_FOUND", "message": str(exc)}) from exc
    return {
        "data": asdict(plan),
        "meta": {"request_id": request_id, "schema_version": 1},
    }


@router.patch("/story-plans/{plan_id}/objectives/{objective_id}")
def update_story_plan_objective(
    plan_id: str,
    objective_id: str,
    payload: StoryPlanObjectiveUpdateRequest,
    novel_id: str = Query(..., description="Target novel id"),
    request_id: str = Header(..., alias="X-Request-Id"),
    request: Request = None,
    response: Response = None,
    repository = Depends(get_narrative_repository),
):
    legacy_scope(request,repository,novel_id=novel_id,plan_id=plan_id)
    if response is not None:response.headers['Cache-Control']='no-store'
    try:
        obj = repository.update_objective_status(
            novel_id=novel_id,
            plan_id=plan_id,
            objective_id=objective_id,
            status=payload.status,
        )
    except BootstrapConflictError as exc:
        raise HTTPException(409,detail={'code':exc.code}) from None
    except KeyError as exc:
        raise HTTPException(404, detail={"code": "OBJECTIVE_NOT_FOUND", "message": str(exc)}) from exc
    return {
        "data": asdict(obj),
        "meta": {"request_id": request_id, "schema_version": 1},
    }


def compute_autonomous_run_input_hash(
    novel_id: str,
    plan_id: str,
    max_iterations: int,
    max_retries_per_objective: int,
) -> str:
    payload = {
        "novel_id": str(novel_id).strip(),
        "plan_id": str(plan_id).strip(),
        "max_iterations": int(max_iterations),
        "max_retries_per_objective": int(max_retries_per_objective),
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@router.post("/autonomous/runs", status_code=201)
def create_autonomous_run(
    payload: AutonomousRunCreateRequest,
    tenant_id: str = Header(..., alias="X-Tenant-Id"),
    request_id: str = Header(..., alias="X-Request-Id"),
    author_id: str | None = Header(None, alias="X-Author-Id"),
    request: Request = None,
    repository = Depends(get_narrative_repository),
):
    # 1. Resolve Story Plan
    if payload.plan_id:
        plan = repository.get_story_plan(payload.plan_id)
        if not plan or plan.novel_id != payload.novel_id:
            raise HTTPException(404, detail={"code": "PLAN_NOT_FOUND", "message": f"StoryPlan {payload.plan_id} not found for novel"})
    else:
        plan = repository.get_active_story_plan(payload.novel_id)
        if not plan:
            raise HTTPException(400, detail={"code": "NO_ACTIVE_PLAN", "message": "Novel does not have an active story plan"})

    guard_manual_autonomy(request,repository,payload.novel_id,plan.plan_id)

    # 2. Get current brain version
    brain = repository.get_story_brain(payload.novel_id)
    brain_version = int(brain.metadata.get("brain_version", "1"))

    input_hash = compute_autonomous_run_input_hash(
        payload.novel_id,
        plan.plan_id,
        payload.max_iterations,
        payload.max_retries_per_objective,
    )

    run_id = str(uuid.uuid4())
    run = AutonomousRun(
        run_id=run_id,
        novel_id=payload.novel_id,
        tenant_id=tenant_id,
        plan_id=plan.plan_id,
        plan_version=plan.plan_version,
        status="running",
        max_iterations=payload.max_iterations,
        max_retries_per_objective=payload.max_retries_per_objective,
        last_brain_version=brain_version,
        idempotency_key=payload.idempotency_key,
        input_hash=input_hash,
        created_by=author_id,
    )
    try:
        created = repository.create_autonomous_run(run)
    except ActiveRunConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "ACTIVE_RUN_CONFLICT", "message": str(exc)},
        ) from exc
    except IdempotencyConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "IDEMPOTENCY_CONFLICT", "message": str(exc)},
        ) from exc

    return {
        "data": asdict(created),
        "meta": {"request_id": request_id, "schema_version": 1},
    }


@router.get("/autonomous/runs/{run_id}")
def get_autonomous_run(
    run_id: str,
    request_id: str = Header(..., alias="X-Request-Id"),
    repository = Depends(get_narrative_repository),
):
    run = repository.get_autonomous_run(run_id)
    if not run:
        raise HTTPException(404, detail={"code": "RUN_NOT_FOUND", "message": f"AutonomousRun {run_id} not found"})
    return {
        "data": asdict(run),
        "meta": {"request_id": request_id, "schema_version": 1},
    }


@router.get("/autonomous/by-novel/{novel_id}/active")
def get_active_autonomous_run(
    novel_id: str,
    request_id: str = Header(..., alias="X-Request-Id"),
    repository = Depends(get_narrative_repository),
):
    run = repository.get_active_autonomous_run(novel_id)
    if not run:
        raise HTTPException(404, detail={"code": "NO_ACTIVE_RUN", "message": f"No active autonomous run found for novel {novel_id}"})
    return {
        "data": asdict(run),
        "meta": {"request_id": request_id, "schema_version": 1},
    }


@router.patch("/autonomous/runs/{run_id}")
def update_autonomous_run(
    run_id: str,
    payload: AutonomousRunUpdateRequest,
    request_id: str = Header(..., alias="X-Request-Id"),
    repository = Depends(get_narrative_repository),
):
    current = repository.get_autonomous_run(run_id)
    if not current:
        raise HTTPException(404, detail={"code": "RUN_NOT_FOUND", "message": f"AutonomousRun {run_id} not found"})

    updated = replace(
        current,
        status=payload.status if payload.status is not None else current.status,
        current_objective_id=payload.current_objective_id if payload.current_objective_id is not None else current.current_objective_id,
        current_chapter_id=payload.current_chapter_id if payload.current_chapter_id is not None else current.current_chapter_id,
        current_iteration=payload.current_iteration if payload.current_iteration is not None else current.current_iteration,
        current_retries=payload.current_retries if payload.current_retries is not None else current.current_retries,
        last_generation_id=payload.last_generation_id if payload.last_generation_id is not None else current.last_generation_id,
        last_accepted_revision_id=payload.last_accepted_revision_id if payload.last_accepted_revision_id is not None else current.last_accepted_revision_id,
        last_brain_version=payload.last_brain_version if payload.last_brain_version is not None else current.last_brain_version,
        stop_reason=payload.stop_reason if payload.stop_reason is not None else current.stop_reason,
    )
    saved = repository.update_autonomous_run(updated)
    return {
        "data": asdict(saved),
        "meta": {"request_id": request_id, "schema_version": 1},
    }


@router.post("/autonomous/runs/{run_id}/stop")
def stop_autonomous_run(
    run_id: str,
    payload: AutonomousRunStopRequest,
    request_id: str = Header(..., alias="X-Request-Id"),
    repository = Depends(get_narrative_repository),
):
    current = repository.get_autonomous_run(run_id)
    if not current:
        raise HTTPException(404, detail={"code": "RUN_NOT_FOUND", "message": f"AutonomousRun {run_id} not found"})

    stopped = replace(
        current,
        status="stopped",
        stop_reason=payload.reason or "cancelled_by_user",
    )
    saved = repository.update_autonomous_run(stopped)
    return {
        "data": asdict(saved),
        "meta": {"request_id": request_id, "schema_version": 1},
    }


@router.post('/story-brains/{novel_id}/setup/{snapshot_id}/review')
def review_setup_snapshot(
    novel_id: uuid.UUID, snapshot_id: uuid.UUID, body: SetupReviewRequest,
    request: Request, response: Response,
    request_id: str = Header(..., alias='X-Request-Id'),
    service: ManuscriptBootstrapService = Depends(get_bootstrap_service),
):
    response.headers['Cache-Control'] = 'no-store'
    try:
        tenant, author = setup_principal(request, service)
        data = SetupService(service).review(str(novel_id), str(snapshot_id), body,
                                            tenant_id=tenant, actor_id=author)
    except SetupFailure as exc:
        raise HTTPException(exc.status, detail={'code':exc.code}) from None
    except KeyError:
        raise HTTPException(404, detail={'code':'SETUP_NOT_FOUND'}) from None
    except (BootstrapConflictError, OptimisticLockError) as exc:
        raise HTTPException(409, detail={'code':getattr(exc, 'code', 'SETUP_REVIEW_CONFLICT')}) from None
    return {'data':data, 'meta':{'request_id':request_id, 'schema_version':1}}


@router.api_route('/story-brains/{novel_id}/setup/{snapshot_id}/activate',methods=['GET','POST'])
def activate_setup_m0(
    novel_id: uuid.UUID, snapshot_id: uuid.UUID, request: Request, response: Response,
    body: SetupActivationRequest | None = None,
    service: ManuscriptBootstrapService = Depends(get_bootstrap_service),
):
    response.headers['Cache-Control']='no-store'
    tenant,author=setup_principal(request,service)
    if request.method=='POST' and body is None:raise HTTPException(422,detail={'code':'M0_ACTIVATION_REQUEST_REQUIRED'})
    try:
        data=SetupService(service).activate(str(novel_id),str(snapshot_id),body if request.method=='POST' else None,tenant_id=tenant,actor_id=author)
    except SetupFailure as exc:raise HTTPException(exc.status,detail={'code':exc.code}) from None
    except KeyError:raise HTTPException(404,detail={'code':'SETUP_NOT_FOUND'}) from None
    except BootstrapConflictError as exc:raise HTTPException(409,detail={'code':exc.code}) from None
    return {'data':data}


@router.get('/story-brains/{novel_id}/setup')
def get_setup_snapshot(
    novel_id: uuid.UUID,
    tenant_id: str | None = Header(None, alias='X-Tenant-Id'),
    author_id: str | None = Header(None, alias='X-Author-Id'),
    request_id: str = Header(..., alias='X-Request-Id'),
    snapshot_id: uuid.UUID | None = Query(None),
    service: ManuscriptBootstrapService = Depends(get_bootstrap_service),
    request: Request = None,
    response: Response = None,
):
    if response is not None:
        response.headers['Cache-Control'] = 'no-store'
    try:
        tenant_id, author_id = setup_principal(request, service)
        data = SetupService(service).readback(str(novel_id), tenant_id=str(tenant_id), actor_id=author_id,
                                            snapshot_id=str(snapshot_id) if snapshot_id else None)
    except SetupFailure as exc:
        raise HTTPException(exc.status, detail={'code':exc.code}) from None
    except PermissionError:
        raise HTTPException(403, detail={'code':'TENANT_SCOPE_MISMATCH'}) from None
    except KeyError:
        raise HTTPException(404, detail={'code':'SETUP_NOT_FOUND'}) from None
    return {'data':data, 'meta':{'request_id':request_id, 'schema_version':1}}


# ── P2-07E: Post-M0 World Setup Rule Amendment Routes ────────────────────────

@router.post('/story-brains/{novel_id}/world-rules/{fact_id}/amendments', status_code=201)
def propose_world_rule_amendment(
    novel_id: uuid.UUID,
    fact_id: uuid.UUID,
    body: SetupRuleAmendmentProposalRequest,
    request: Request,
    response: Response,
    service: ManuscriptBootstrapService = Depends(get_bootstrap_service),
):
    response.headers['Cache-Control'] = 'no-store'
    tenant, author = setup_principal(request, service)
    try:
        data = SetupService(service).propose_amendment(
            novel_id, fact_id, body, tenant_id=tenant, actor_id=author
        )
    except SetupFailure as exc:
        raise HTTPException(exc.status, detail={'code': exc.code}) from None
    except KeyError:
        raise HTTPException(404, detail={'code': 'SETUP_NOT_FOUND'}) from None
    except BootstrapConflictError as exc:
        raise HTTPException(409, detail={'code': exc.code}) from exc
    return {'data': data}


@router.post('/story-brains/{novel_id}/world-rule-amendments/{proposal_id}/decision')
def decide_world_rule_amendment(
    novel_id: uuid.UUID,
    proposal_id: uuid.UUID,
    body: SetupRuleAmendmentDecisionRequest,
    request: Request,
    response: Response,
    service: ManuscriptBootstrapService = Depends(get_bootstrap_service),
):
    response.headers['Cache-Control'] = 'no-store'
    tenant, author = setup_principal(request, service)
    try:
        data = SetupService(service).decide_amendment(
            novel_id, proposal_id, body, tenant_id=tenant, actor_id=author
        )
    except SetupFailure as exc:
        raise HTTPException(exc.status, detail={'code': exc.code}) from None
    except KeyError:
        raise HTTPException(404, detail={'code': 'SETUP_NOT_FOUND'}) from None
    except BootstrapConflictError as exc:
        raise HTTPException(409, detail={'code': exc.code}) from exc
    return {'data': data}


@router.get('/story-brains/{novel_id}/world-rules/{fact_id}/amendments')
def get_world_rule_amendments(
    novel_id: uuid.UUID,
    fact_id: uuid.UUID,
    request: Request,
    response: Response,
    service: ManuscriptBootstrapService = Depends(get_bootstrap_service),
):
    response.headers['Cache-Control'] = 'no-store'
    tenant, author = setup_principal(request, service)
    try:
        data = SetupService(service).get_amendment_history(
            novel_id, fact_id, tenant_id=tenant, actor_id=author
        )
    except SetupFailure as exc:
        raise HTTPException(exc.status, detail={'code': exc.code}) from None
    except KeyError:
        raise HTTPException(404, detail={'code': 'SETUP_NOT_FOUND'}) from None
    except BootstrapConflictError as exc:
        raise HTTPException(409, detail={'code': exc.code}) from exc
    return {'data': data}



def authorized_bootstrap_job(service, job_id, request):
    # Worker lookup is privileged/internal; never serialize or stream a setup
    # result until the separate author-scoped repository query succeeds.
    identity_headers(request, service, optional=True)
    job = service.get_job(job_id)
    if (job.result or {}).get('contract_version') == 'setup-v1':
        if request is None or not request.headers.get('X-Author-Id'):
            raise HTTPException(404, detail={'code':'JOB_NOT_FOUND'})
        tenant, author = setup_principal(request, service)
        try:
            job = SetupService(service).get_job(job_id, tenant_id=tenant, actor_id=author)
        except KeyError:
            raise HTTPException(404, detail={'code':'JOB_NOT_FOUND'}) from None
    return job


@router.get("/jobs/{job_id}")
def get_job(
    job_id: str,
    request_id: str = Header(..., alias="X-Request-Id"),
    bootstrap_service: ManuscriptBootstrapService = Depends(get_bootstrap_service),
    writing_service: WritingService = Depends(get_writing_service),
    request: Request = None,
    response: Response = None,
):
    if response is not None:
        response.headers['Cache-Control'] = 'no-store'
    try:
        job = authorized_bootstrap_job(bootstrap_service, job_id, request)
        data = asdict(public_job(job))
        data["type"] = "bootstrap"
        data["progress"] = {
            "current": job.progress_current,
            "total": len(job.revisions),
            "unit": "chapter",
            "stage": job.stage,
        }
        return {"data": data, "meta": {"request_id": request_id, "schema_version": 1}}
    except HTTPException:
        raise
    except Exception:
        pass

    try:
        w_job = writing_service.get_generation(job_id)
        data = asdict(w_job)
        data["type"] = "writing_generation"
        data["progress"] = {
            "stage": w_job.stage,
            "status": w_job.status,
        }
        return {"data": data, "meta": {"request_id": request_id, "schema_version": 1}}
    except Exception as exc:
        raise HTTPException(404, detail={"code": "JOB_NOT_FOUND"}) from exc


@router.get("/jobs/{job_id}/events")
async def stream_job_events(
    job_id: str,
    writing_service: WritingService = Depends(get_writing_service),
    bootstrap_service: ManuscriptBootstrapService = Depends(get_bootstrap_service),
    request: Request = None,
):
    # Authorize before SSE headers/first byte, including waiting-review jobs.
    try:
        authorized_bootstrap_job(bootstrap_service, job_id, request)
    except KeyError:
        try:
            writing_service._repository.get_writing_job(job_id)
        except Exception:
            raise HTTPException(404, detail={'code':'JOB_NOT_FOUND'}) from None

    async def event_generator():
        for _ in range(60):
            try:
                w_job = writing_service.get_generation(job_id)
                payload = {
                    "job_id": w_job.job_id,
                    "type": "writing_generation",
                    "status": w_job.status,
                    "stage": w_job.stage,
                    "validation_status": w_job.validation_status,
                }
                yield f"event: update\ndata: {json.dumps(payload)}\n\n"
                if w_job.status in ("completed", "failed"):
                    yield f"event: done\ndata: {json.dumps(payload)}\n\n"
                    break
            except Exception:
                try:
                    b_job = authorized_bootstrap_job(bootstrap_service, job_id, request)
                    payload = {
                        "job_id": b_job.job_id,
                        "type": "bootstrap",
                        "status": b_job.status,
                        "stage": b_job.stage,
                    }
                    yield f"event: update\ndata: {json.dumps(payload)}\n\n"
                    if b_job.status in ("completed", "failed", "waiting_review"):
                        yield f"event: done\ndata: {json.dumps(payload)}\n\n"
                        break
                except Exception:
                    yield f"event: error\ndata: {json.dumps({'code': 'JOB_NOT_FOUND'})}\n\n"
                    break
            await asyncio.sleep(0.5)

    return StreamingResponse(event_generator(), media_type="text/event-stream", headers={"Cache-Control":"no-store"})


@router.post("/jobs/{job_id}/resume", status_code=202)
def resume_job(
    job_id: str,
    background_tasks: BackgroundTasks,
    request_id: str = Header(..., alias="X-Request-Id"),
    service: ManuscriptBootstrapService = Depends(get_bootstrap_service),
    request: Request = None,
):
    try:
        job = authorized_bootstrap_job(service, job_id, request)
        service.validate_resume(job)
    except BootstrapConflictError as exc:
        raise HTTPException(503 if exc.code == 'BOOTSTRAP_REQUIRES_POSTGRES' else 409, detail={'code': exc.code}) from exc
    except KeyError as exc:
        raise HTTPException(404, detail={"code": "JOB_NOT_FOUND"}) from exc
    if job.status not in {"waiting_review", "completed"}:
        background_tasks.add_task(service.resume, job_id)
    return {"data": {"job_id": job_id, "status": job.status}, "meta": {"request_id": request_id}}


@router.get("/story-brains/{brain_id}/review-queue")
def get_review_queue(
    brain_id: str,
    request_id: str = Header(..., alias="X-Request-Id"),
    service: ManuscriptBootstrapService = Depends(get_bootstrap_service),
):
    return {
        "data": service.review_queue(brain_id),
        "meta": {"request_id": request_id, "next_cursor": None},
    }


@router.post("/story-brains/{brain_id}/baseline/activate")
def activate_baseline(
    brain_id: str,
    payload: BaselineActivationRequest,
    request_id: str = Header(..., alias="X-Request-Id"),
    service: ManuscriptBootstrapService = Depends(get_bootstrap_service),
    request: Request = None,
):
    try:
        service._require_lifecycle()
        authorized_bootstrap_job(service, payload.job_id, request)
        result = service.activate_baseline(brain_id, payload.job_id)
    except BootstrapConflictError as exc:
        raise HTTPException(503 if exc.code == 'BOOTSTRAP_REQUIRES_POSTGRES' else 409, detail={'code': exc.code}) from exc
    except KeyError as exc:
        raise HTTPException(404, detail={"code": "JOB_NOT_FOUND"}) from exc
    except BaselineReviewRequiredError as exc:
        raise HTTPException(
            409,
            detail={
                "code": "BASELINE_REVIEW_REQUIRED",
                "pending_proposal_ids": exc.pending_proposal_ids,
            },
        ) from exc
    return {"data": result, "meta": {"request_id": request_id, "schema_version": 1}}


@router.post("/story-brains/{brain_id}/entities/merge")
def merge_entities(
    brain_id: str,
    payload: EntityMergeRequest,
    request_id: str = Header(..., alias="X-Request-Id"),
    service: NarrativeApplicationService = Depends(get_narrative_service),
):
    try:
        result = service.merge_entities(
            brain_id,
            payload.source_entity_id,
            payload.target_entity_id,
            payload.expected_brain_version,
        )
    except KeyError as exc:
        raise HTTPException(404, detail={"code": "ENTITY_NOT_FOUND"}) from exc
    except OptimisticLockError as exc:
        raise HTTPException(409, detail={"code": "BRAIN_VERSION_CONFLICT"}) from exc
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "INVALID_ENTITY_MERGE", "message": str(exc)}) from exc
    return {"data": result, "meta": {"request_id": request_id, "schema_version": 1}}


@router.post("/story-brains/{brain_id}/entities/{entity_id}/retire")
def retire_entity(
    brain_id: str,
    entity_id: str,
    payload: EntityRetireRequest,
    request_id: str = Header(..., alias="X-Request-Id"),
    service: NarrativeApplicationService = Depends(get_narrative_service),
):
    """Demo walkthrough 2026-11-18: an approved wrong entity (an idiom read as a place) can be removed."""
    try:
        result = service.retire_entity(brain_id, entity_id, payload.expected_brain_version, payload.reason)
    except KeyError as exc:
        raise HTTPException(404, detail={"code": "ENTITY_NOT_FOUND"}) from exc
    except OptimisticLockError as exc:
        raise HTTPException(409, detail={"code": "BRAIN_VERSION_CONFLICT"}) from exc
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "INVALID_ENTITY_RETIRE", "message": str(exc)}) from exc
    return {"data": result, "meta": {"request_id": request_id, "schema_version": 1}}


@router.post("/story-brains/{brain_id}/facts/{fact_id}/corrections")
def correct_fact(
    brain_id: str,
    fact_id: str,
    payload: FactCorrectionRequest,
    request_id: str = Header(..., alias="X-Request-Id"),
    service: NarrativeApplicationService = Depends(get_narrative_service),
):
    """Demo walkthrough 2026-11-18: an approved fact can be corrected or removed; history is kept."""
    try:
        result = service.correct_fact(brain_id, fact_id, payload.expected_brain_version,
                                      fact_value=payload.fact_value, retire=payload.retire, reason=payload.reason)
    except KeyError as exc:
        raise HTTPException(404, detail={"code": "FACT_NOT_FOUND"}) from exc
    except OptimisticLockError as exc:
        raise HTTPException(409, detail={"code": "BRAIN_VERSION_CONFLICT"}) from exc
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "INVALID_FACT_CORRECTION", "message": str(exc)}) from exc
    return {"data": result, "meta": {"request_id": request_id, "schema_version": 1}}


@router.get("/story-brains/{brain_id}/state")
def get_state(brain_id: str, service: NarrativeApplicationService = Depends(get_narrative_service)):
    return {"data": service.get_current_state(brain_id), "meta": {"schema_version": 1}}


@router.post("/story-brains/{brain_id}/projections/rebuild")
def rebuild_projection(brain_id: str, payload: ProposalDecisionRequest,
                       service: NarrativeApplicationService = Depends(get_narrative_service)):
    try:
        result = service.rebuild_projection(brain_id, payload.expected_brain_version)
    except KeyError as exc:
        raise HTTPException(404, detail={"code": "STORY_BRAIN_NOT_FOUND"}) from exc
    except OptimisticLockError as exc:
        raise HTTPException(409, detail={"code": "BRAIN_VERSION_CONFLICT"}) from exc
    except ProjectionError as exc:
        raise HTTPException(422, detail=_invalid_projection_detail(exc)) from exc
    return {"data": result, "meta": {"schema_version": 1}}


@router.post("/story-brains/{brain_id}/author-operation")
def author_operation(
    brain_id: str,
    request: Request,
    payload: dict[str, Any] = Body(...),
    service: NarrativeApplicationService = Depends(get_narrative_service),
):
    operation = payload.get("operation")
    if operation == "check_consistency":
        content = payload.get("content", "")
        # Reuse the immutable-source validator used by entity HITL. A finding
        # must never echo an unverified revision or invent historical provenance.
        from application.entity_hitl import revision_for
        analysis = get_revision_analysis_service(request)
        if analysis is None:
            raise HTTPException(503, detail={'code': 'CONSISTENCY_SOURCE_UNAVAILABLE'})
        try:
            source = {'tenant_id': str(uuid.UUID(request.headers['X-Tenant-Id'])),
                'novel_id': str(uuid.UUID(brain_id)), 'chapter_id': str(uuid.UUID(str(payload['chapter_id']))),
                'revision_id': str(uuid.UUID(str(payload['revision_id']))), 'content_hash': payload['content_hash']}
            revision = revision_for(analysis, source)
            if content != revision.content:
                raise ValueError('Content differs from the immutable revision')
        except PermissionError as exc:
            raise HTTPException(403, detail={'code': 'CONSISTENCY_SOURCE_FORBIDDEN'}) from exc
        except RevisionNotFoundError as exc:
            raise HTTPException(404, detail={'code': 'CONSISTENCY_REVISION_NOT_FOUND'}) from exc
        except (KeyError, ValueError, ContentHashMismatchError) as exc:
            raise HTTPException(422, detail={'code': 'INVALID_CONSISTENCY_SOURCE'}) from exc
        revision_id = revision.revision_id
        brain = service._repository.get_story_brain(brain_id, read_only=True)
        states = brain.current_state.get('entities', {})
        names = {}
        for entity in brain.entities:
            names.setdefault(entity.name.casefold(), []).append(entity)
        findings = []
        ambiguous = set()
        for entity in brain.entities:
            status_lower = str(states.get(entity.entity_id, {}).get('status', entity.status) or '').lower()
            identity = names[entity.name.casefold()]
            if len(identity) > 1:
                phrases = [f'{entity.name} {suffix}' for suffix in ('đã hy sinh', 'đã chết', 'tử trận', 'vẫn còn sống', 'xuất hiện', 'còn sống')]
                evidence = next((p for p in phrases if p in content), None)
                if evidence and entity.name.casefold() not in ambiguous:
                    ambiguous.add(entity.name.casefold())
                    ids = sorted(e.entity_id for e in identity if e.entity_id)
                    findings.append({'code': 'AMBIGUOUS_ENTITY_REFERENCE', 'candidate_entity_ids': ids,
                        'description': f'Danh tính chưa rõ: {entity.name} khớp nhiều UUID ({", ".join(ids)}); cần tác giả xác nhận.',
                        'evidence': evidence, 'revision_id': revision_id})
                continue
            if status_lower in {"alive", "active"}:
                phrases = [f"{entity.name} đã hy sinh", f"{entity.name} đã chết", f"{entity.name} tử trận"]
                for p in phrases:
                    if p in content:
                        findings.append({
                            "description": f"Mâu thuẫn thực thể: {entity.name} được ghi nhận còn sống trong Story Brain nhưng bản thảo nêu {p.lower()}",
                            "evidence": p,
                            "revision_id": revision_id,
                            "entity_id": entity.entity_id,
                        })
            elif status_lower in {"dead", "deceased"}:
                phrases = [f"{entity.name} vẫn còn sống", f"{entity.name} xuất hiện", f"{entity.name} còn sống"]
                for p in phrases:
                    if p in content:
                        findings.append({
                            "description": f"Mâu thuẫn thực thể: {entity.name} được ghi nhận đã chết trong Story Brain nhưng bản thảo nêu {p.lower()}",
                            "evidence": p,
                            "revision_id": revision_id,
                            "entity_id": entity.entity_id,
                        })
        # #146: check the chapter against the author-approved, effective world rules.
        rule_check = "no_rules"
        try:
            from domain.projection import resolve_effective_facts
            from services.rule_consistency import canon_facts_from_brain, check_canon, world_rules_from_facts
            effective = resolve_effective_facts(
                brain.facts, novel_id=str(brain_id), story_brain_id=brain.metadata.get('brain_id'),
                verified_amendment_edges=set(tuple(e) for e in brain.metadata.get('verified_amendment_edges', ())))
            rules = world_rules_from_facts(effective)
            canon_facts = canon_facts_from_brain(brain, effective)
            llm = getattr(analysis, '_llm_service', None)
            if (rules or canon_facts) and llm is not None:
                for item in check_canon(revision.content, rules, canon_facts, llm):
                    is_rule = item['kind'] == 'rule'
                    also = item.get('also', [])
                    fact_texts = '; '.join([item['rule_text'], *(other['rule_text'] for other in also)])
                    findings.append({
                        "code": "WORLD_RULE_VIOLATION" if is_rule else "CANON_FACT_CONFLICT",
                        "description": (f"Có thể vi phạm quy tắc thế giới: {item['rule_text']}" if is_rule
                            else f"Có thể mâu thuẫn với dữ kiện đã duyệt: {fact_texts}")
                            + (f" — {item['explanation']}" if item['explanation'] else ""),
                        "evidence": item["quote"],
                        "revision_id": revision_id,
                        **({"rule_fact_id": item["rule_id"]} if is_rule else {"canon_ref": item["rule_id"]}),
                        # BB1: every fact a merged finding conflicts with.
                        **({"canon_refs": [item["rule_id"], *(other["rule_id"] for other in also)]} if also else {}),
                    })
                rule_check = "checked"
            elif rules or canon_facts:
                rule_check = "unavailable"
        except Exception as exc:  # provider/quota/validation: say so instead of an empty "all clear"
            logger.warning("rule consistency check unavailable: %s", type(exc).__name__)
            rule_check = "unavailable"
        return {"data": {"findings": findings, "rule_check": rule_check}}

    if operation in ("suggest_events", "brainstorm"):
        from api.deps import get_brainstorm_service
        from api.brainstorm_schemas import BrainstormRequest

        tenant_header = request.headers.get("X-Tenant-Id")
        if not tenant_header:
            raise HTTPException(401, detail={"code": "BRAINSTORM_IDENTITY_REQUIRED"})
        try:
            tenant_id = str(uuid.UUID(tenant_header))
        except (ValueError, TypeError):
            raise HTTPException(422, detail={"code": "INVALID_SCOPE_HEADER"})

        author_header = request.headers.get("X-Author-Id")
        if not author_header:
            raise HTTPException(401, detail={"code": "BRAINSTORM_IDENTITY_REQUIRED", "message": "X-Author-Id header is required"})
        try:
            author_id = str(uuid.UUID(author_header))
            for name in ("X-User-Id", "X-Actor-Id"):
                other = request.headers.get(name)
                if other is not None and str(uuid.UUID(other)) != author_id:
                    raise HTTPException(403, detail={"code": "BRAINSTORM_IDENTITY_MISMATCH"})
        except ValueError:
            raise HTTPException(422, detail={"code": "INVALID_SCOPE_HEADER"})

        try:
            brain_uuid = str(uuid.UUID(brain_id))
        except (ValueError, TypeError):
            raise HTTPException(422, detail={"code": "INVALID_BRAIN_ID"})

        target_val = payload.get("target") or ("future_events" if operation == "suggest_events" else "all")
        if target_val not in ("all", "world_rules", "characters", "future_events"):
            target_val = "all"

        instruction_val = str(payload.get("instruction") or payload.get("direction") or "")
        idem_key = request.headers.get("Idempotency-Key") or payload.get("idempotency_key")
        exp_brain_v = payload.get("expected_brain_version")
        exp_plan_v = payload.get("expected_plan_version")
        cur_ch = payload.get("current_chapter")
        tar_ch = payload.get("target_chapter")
        priv_notes = str(payload.get("private_notes") or "")
        priv_notes_list = payload.get("private_author_notes") or []
        if isinstance(priv_notes_list, str):
            priv_notes_list = [priv_notes_list]

        b_req = BrainstormRequest(
            contract_version="brainstorm-v1",
            target=target_val,
            instruction=instruction_val,
            current_chapter=int(cur_ch) if cur_ch is not None else None,
            target_chapter=int(tar_ch) if tar_ch is not None else None,
            idempotency_key=str(idem_key) if idem_key else None,
            expected_brain_version=int(exp_brain_v) if exp_brain_v is not None else None,
            expected_plan_version=int(exp_plan_v) if exp_plan_v is not None else None,
            private_notes=priv_notes,
            private_author_notes=list(priv_notes_list),
        )

        override = request.app.dependency_overrides.get(get_brainstorm_service)
        if override:
            try:
                brainstorm_svc = override(request)
            except TypeError:
                brainstorm_svc = override()
        else:
            brainstorm_svc = get_brainstorm_service(request)
        result = brainstorm_svc.brainstorm(
            brain_uuid,
            b_req,
            tenant_id=tenant_id,
            actor_id=author_id,
        )
        return {"data": result.model_dump()}

    return {"data": {}}


@router.post("/story-brains/{brain_id}/brainstorm")
def brainstorm_endpoint(
    brain_id: str,
    request: Request,
    payload: BrainstormRequest = Body(...),
    service: NarrativeApplicationService = Depends(get_narrative_service),
    brainstorm_svc=Depends(get_brainstorm_service),
):

    tenant_header = request.headers.get("X-Tenant-Id")
    if not tenant_header:
        raise HTTPException(401, detail={"code": "BRAINSTORM_IDENTITY_REQUIRED"})
    try:
        tenant_id = str(uuid.UUID(tenant_header))
    except (ValueError, TypeError):
        raise HTTPException(422, detail={"code": "INVALID_SCOPE_HEADER"})

    author_header = request.headers.get("X-Author-Id")
    if not author_header:
        raise HTTPException(401, detail={"code": "BRAINSTORM_IDENTITY_REQUIRED", "message": "X-Author-Id header is required"})
    try:
        author_id = str(uuid.UUID(author_header))
        for name in ("X-User-Id", "X-Actor-Id"):
            other = request.headers.get(name)
            if other is not None and str(uuid.UUID(other)) != author_id:
                raise HTTPException(403, detail={"code": "BRAINSTORM_IDENTITY_MISMATCH"})
    except ValueError:
        raise HTTPException(422, detail={"code": "INVALID_SCOPE_HEADER"})

    try:
        brain_uuid = str(uuid.UUID(brain_id))
    except (ValueError, TypeError):
        raise HTTPException(422, detail={"code": "INVALID_BRAIN_ID"})

    if not payload.idempotency_key and request.headers.get("Idempotency-Key"):
        payload = payload.model_copy(update={"idempotency_key": request.headers["Idempotency-Key"]})

    brainstorm_svc = get_brainstorm_service(request)
    result = brainstorm_svc.brainstorm(
        brain_uuid,
        payload,
        tenant_id=tenant_id,
        actor_id=author_id,
    )
    return {"data": result.model_dump()}


@router.post("/story-brains/{brain_id}/events/{event_id}/corrections", status_code=201)
def propose_correction(brain_id: str, event_id: str, payload: EventCorrectionRequest,
                       service: NarrativeApplicationService = Depends(get_narrative_service)):
    try:
        proposals = service.propose_event_correction(brain_id, event_id,
            payload.replacement.model_dump(), [t.model_dump() for t in payload.transitions],
            payload.expected_brain_version)
    except KeyError as exc:
        raise HTTPException(404, detail={"code": "EVENT_NOT_FOUND"}) from exc
    except OptimisticLockError as exc:
        raise HTTPException(409, detail={"code": "BRAIN_VERSION_CONFLICT"}) from exc
    except ProjectionError as exc:
        raise HTTPException(422, detail={"code": "INVALID_CORRECTION", "message": str(exc)}) from exc
    return {"data": [asdict(p) for p in proposals], "meta": {"schema_version": 1}}


@router.post("/revisions/{revision_id}/analyses", status_code=202)
def analyze_revision(
    revision_id: str,
    payload: RevisionAnalysisRequest,
    tenant_id: str = Header(..., alias="X-Tenant-Id"),
    request_id: str = Header(..., alias="X-Request-Id"),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    retry_owner: str | None = Header(default=None, alias="X-Retry-Owner"),
    service: RevisionAnalysisService = Depends(get_revision_analysis_service),
):
    from contextlib import nullcontext
    from core.structured_call import no_provider_retry_scope
    try:
        from api.entity_hitl_routes import invoke
        # T1: the outbox retries the whole analysis later, so a provider outage fails fast here.
        with (no_provider_retry_scope() if retry_owner == "outbox" else nullcontext()):
            result = invoke(service.analyze,
                tenant_id=tenant_id,
                novel_id=payload.novel_id,
                chapter_id=payload.chapter_id,
                revision_id=revision_id,
                content_hash=payload.content_hash,
                operation=payload.operation,
                idempotency_key=idempotency_key,
                options=payload.options.model_dump(),
            )
    except RevisionNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "REVISION_NOT_FOUND"}) from exc
    except ContentHashMismatchError as exc:
        raise HTTPException(status_code=422, detail={"code": "CONTENT_HASH_MISMATCH"}) from exc
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail={"code": "IDEMPOTENCY_CONFLICT"}) from exc
    return {
        "data": {
            "job_id": result.analysis_run.run_id,
            "analysis_run_id": result.analysis_run.run_id,
            "status": result.status,
            "proposal_count": len(result.proposals),
            "deduplicated": result.deduplicated,
        },
        "meta": {"request_id": request_id, "schema_version": 1},
    }


@router.get("/story-brains/{brain_id}/proposals")
def list_proposals(
    brain_id: str,
    status: str | None = Query(default="pending"),
    proposal_type: str | None = Query(default=None, alias="type"),
    request_id: str = Header(..., alias="X-Request-Id"),
    service: NarrativeApplicationService = Depends(get_narrative_service),
):
    proposals = service.list_proposals(
        brain_id, status=status, proposal_type=proposal_type
    )
    return {
        "data": [asdict(item) for item in proposals if not any(e.get('setup_snapshot_id') for e in item.evidence)],
        "meta": {"request_id": request_id, "next_cursor": None},
    }


@router.post("/proposals/{proposal_id}/accept")
def accept_proposal(
    proposal_id: str,
    payload: ProposalDecisionRequest,
    background_tasks: BackgroundTasks,
    request_id: str = Header(..., alias="X-Request-Id"),
    service: NarrativeApplicationService = Depends(get_narrative_service),
    semantic_materializer = Depends(get_semantic_materializer),
):
    try:
        story_id, _ = service.resolve_proposal_novel(proposal_id)
        result = service.accept_proposal_by_id(
            proposal_id, payload.expected_brain_version
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail={"code": "PROPOSAL_NOT_FOUND"}) from exc
    except OptimisticLockError as exc:
        raise HTTPException(status_code=409, detail={"code": "BRAIN_VERSION_CONFLICT"}) from exc
    except ProjectionError as exc:
        raise HTTPException(422, detail=_invalid_projection_detail(exc)) from exc
    except ProposalAlreadyDecidedError as exc:
        raise HTTPException(status_code=409, detail={"code": "PROPOSAL_ALREADY_DECIDED"}) from exc
    if semantic_materializer is not None:
        background_tasks.add_task(
            refresh_semantic_memory_safely,
            semantic_materializer,
            story_id,
        )
    return {"data": result, "meta": {"request_id": request_id, "schema_version": 1}}


@router.post("/proposals/{proposal_id}/reject")
def reject_proposal(
    proposal_id: str,
    payload: ProposalRejectRequest,
    request_id: str = Header(..., alias="X-Request-Id"),
    service: NarrativeApplicationService = Depends(get_narrative_service),
):
    try:
        result = service.reject_proposal_by_id(proposal_id, payload.reason)
    except BootstrapConflictError as exc:
        raise HTTPException(409, detail={'code':exc.code}) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail={"code": "PROPOSAL_NOT_FOUND"}) from exc
    except ProjectionError as exc:
        raise HTTPException(422, detail=_invalid_projection_detail(exc)) from exc
    except ProposalAlreadyDecidedError as exc:
        raise HTTPException(status_code=409, detail={"code": "PROPOSAL_ALREADY_DECIDED"}) from exc
    return {
        "data": {"proposal_id": result.proposal_id, "status": result.status.value},
        "meta": {"request_id": request_id, "schema_version": 1},
    }


@router.post('/proposal-groups/{group_id}/reject')
def reject_proposal_group(
    group_id: uuid.UUID,
    payload: ProposalGroupRejectRequest,
    tenant_id: uuid.UUID = Header(..., alias='X-Tenant-Id'),
    author_id: uuid.UUID = Header(..., alias='X-Author-Id'),
    request_id: str = Header(..., alias='X-Request-Id'),
    service: NarrativeApplicationService = Depends(get_narrative_service),
):
    repository = service._repository
    if not callable(getattr(repository, 'reject_proposal_group', None)):
        raise HTTPException(503, detail={'code': 'GROUP_REJECTION_REQUIRES_POSTGRES'})
    if str(tenant_id) != str(repository._tenant_id):
        raise HTTPException(403, detail={'code': 'TENANT_SCOPE_MISMATCH'})
    try:
        result = service.reject_proposal_group_by_id(str(group_id), payload.expected_brain_version,
            reason=payload.reason, actor_id=str(author_id))
    except BootstrapConflictError as exc:
        raise HTTPException(409, detail={'code':exc.code}) from exc
    except KeyError as exc:
        raise HTTPException(404, detail={'code': 'PROPOSAL_GROUP_NOT_FOUND'}) from exc
    except OptimisticLockError as exc:
        raise HTTPException(409, detail={'code': 'BRAIN_VERSION_CONFLICT'}) from exc
    except ProposalAlreadyDecidedError as exc:
        raise HTTPException(409, detail={'code': 'PROPOSAL_ALREADY_DECIDED'}) from exc
    except ProjectionError as exc:
        raise HTTPException(422, detail=_invalid_projection_detail(exc)) from exc
    return {'data': result, 'meta': {'request_id': request_id, 'schema_version': 1}}


@router.post("/proposals/{proposal_id}/edit-and-accept")
def edit_and_accept_proposal(
    proposal_id: str,
    payload: ProposalEditAcceptRequest,
    background_tasks: BackgroundTasks,
    request_id: str = Header(..., alias="X-Request-Id"),
    service: NarrativeApplicationService = Depends(get_narrative_service),
    semantic_materializer = Depends(get_semantic_materializer),
):
    try:
        story_id, _ = service.resolve_proposal_novel(proposal_id)
        result = service.accept_proposal_by_id(
            proposal_id,
            payload.expected_brain_version,
            edited_payload=payload.edited_payload,
            reason=payload.reason,
        )
    except BootstrapConflictError as exc:
        raise HTTPException(409, detail={'code':exc.code}) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail={"code": "PROPOSAL_NOT_FOUND"}) from exc
    except OptimisticLockError as exc:
        raise HTTPException(status_code=409, detail={"code": "BRAIN_VERSION_CONFLICT"}) from exc
    except ProjectionError as exc:
        raise HTTPException(422, detail=_invalid_projection_detail(exc)) from exc
    except ProposalAlreadyDecidedError as exc:
        raise HTTPException(status_code=409, detail={"code": "PROPOSAL_ALREADY_DECIDED"}) from exc
    if semantic_materializer is not None:
        background_tasks.add_task(
            refresh_semantic_memory_safely,
            semantic_materializer,
            story_id,
        )
    return {"data": result, "meta": {"request_id": request_id, "schema_version": 1}}


@router.post("/proposal-groups/{group_id}/accept")
def accept_proposal_group(
    group_id: str,
    payload: ProposalGroupAcceptRequest,
    background_tasks: BackgroundTasks,
    request_id: str = Header(..., alias="X-Request-Id"),
    service: NarrativeApplicationService = Depends(get_narrative_service),
    semantic_materializer = Depends(get_semantic_materializer),
):
    try:
        story_id, _ = service.resolve_proposal_group_novel(group_id)
        result = service.accept_proposal_group_by_ids(
            group_id,
            payload.proposal_ids,
            payload.expected_brain_version,
            payload.reason,
            edited_payloads=payload.edited_payloads,
        )
    except BootstrapConflictError as exc:
        raise HTTPException(409, detail={'code':exc.code}) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail={"code": "PROPOSAL_NOT_FOUND"}) from exc
    except OptimisticLockError as exc:
        raise HTTPException(status_code=409, detail={"code": "BRAIN_VERSION_CONFLICT"}) from exc
    except ProjectionError as exc:
        raise HTTPException(422, detail=_invalid_projection_detail(exc)) from exc
    except ProposalAlreadyDecidedError as exc:
        raise HTTPException(status_code=409, detail={"code": "PROPOSAL_ALREADY_DECIDED"}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"code": "INVALID_PROPOSAL_GROUP"}) from exc
    if semantic_materializer is not None:
        background_tasks.add_task(
            refresh_semantic_memory_safely,
            semantic_materializer,
            story_id,
        )
    return {"data": result, "meta": {"request_id": request_id, "schema_version": 1}}


# ──────────────────────────────────────────────
#  Writing Loop Endpoints (P6)
# ──────────────────────────────────────────────

@router.get("/story-brains/{brain_id}/context-preview")
def preview_writing_context(
    brain_id: str,
    chapter_number: int | None = Query(None),
    character_name: str | None = Query(None),
    token_budget: int | None = Query(None),
    tenant_id: str = Header(..., alias="X-Tenant-Id"),
    request_id: str = Header(..., alias="X-Request-Id"),
    service: WritingService = Depends(get_writing_service),
    request: Request = None,
):
    active = service._repository.get_active_story_plan(brain_id)
    if active:
        legacy_scope(request,service._repository,novel_id=brain_id,plan_id=active.plan_id)
    try:
        package = service.preview_context(
            tenant_id=tenant_id,
            story_id=brain_id,
            chapter_number=chapter_number,
            character_name=character_name,
            token_budget=token_budget,
        )
    except ProjectionError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "INVALID_CANON_HISTORY",
                "reason": getattr(exc, "code", "FACT_LINEAGE_INVALID"),
            },
        ) from exc
    except ContextRoutingUnresolvedError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "CONTEXT_SCOPE_EXCEEDS_MAX_TIER",
                "message": str(exc),
                "details": dict(exc.details),
            },
        ) from exc
    except Exception as exc:
        raise HTTPException(status_code=404, detail={"code": "STORY_BRAIN_NOT_FOUND", "message": str(exc)}) from exc

    return {
        "data": asdict(package),
        "meta": {"request_id": request_id, "schema_version": 1},
    }


@router.post("/writing/generations", status_code=202)
def create_writing_generation(
    payload: WritingGenerationRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    tenant_id: str = Header(..., alias="X-Tenant-Id"),
    request_id: str = Header(..., alias="X-Request-Id"),
    service: WritingService = Depends(get_writing_service),
):
    actor_id = payload.actor_id
    if getattr(service._repository,'supports_plan_edit_v1',False):
        # Authenticated Gateway identity, never a caller-controlled body actor.
        actor_id = plan_principal(request,service._repository)
        if payload.actor_id is not None and payload.actor_id != actor_id:
            raise HTTPException(403,detail={'code':'WRITING_IDENTITY_MISMATCH'})
    try:
        selection_dict = payload.selection.model_dump()
        job = service.start_generation(
            tenant_id=tenant_id,
            novel_id=payload.novel_id,
            chapter_id=payload.chapter_id,
            revision_id=payload.revision_id,
            content_hash=payload.content_hash,
            operation=payload.operation,
            selection=selection_dict,
            instruction=payload.instruction,
            constraints=payload.constraints,
            style=payload.style,
            expected_brain_version=payload.expected_brain_version,
            chapter_number=payload.chapter_number,
            actor_id=actor_id,
            idempotency_key=payload.idempotency_key,
            process_inline=False,
        )
    except SelectionOutOfBoundsError as exc:
        raise HTTPException(422, detail={"code": "SELECTION_OUT_OF_BOUNDS", "message": str(exc)}) from exc
    except ContentHashMismatchError as exc:
        raise HTTPException(409, detail={"code": "CONTENT_HASH_MISMATCH", "message": str(exc)}) from exc
    except IdempotencyConflictError as exc:
        raise HTTPException(409, detail={"code": "IDEMPOTENCY_CONFLICT", "message": str(exc)}) from exc
    except OptimisticLockError as exc:
        raise HTTPException(409, detail={"code": "OPTIMISTIC_LOCK_CONFLICT", "message": str(exc)}) from exc
    except Exception as exc:
        raise HTTPException(400, detail={"code": "GENERATION_REQUEST_FAILED", "message": str(exc)}) from exc

    if job.status not in ("completed", "failed"):
        background_tasks.add_task(service.process_generation, job.job_id)

    return {
        "data": asdict(job),
        "meta": {"request_id": request_id, "schema_version": 1},
    }


@internal_router.post(
    "/story-brains/{novel_id}/semantic-memory/rebuild",
    status_code=202,
)
def rebuild_semantic_memory(
    novel_id: str,
    background_tasks: BackgroundTasks,
    semantic_materializer = Depends(get_semantic_materializer),
    repository = Depends(get_narrative_repository),
):
    """Queue a rebuild by novel id; Story Brain ids are not accepted."""
    if semantic_materializer is None:
        raise HTTPException(
            status_code=503,
            detail={"code": "SEMANTIC_MEMORY_DISABLED"},
        )
    try:
        repository.get_story_brain(novel_id, read_only=True)
    except (KeyError, ValueError) as exc:
        raise HTTPException(404, detail={"code": "STORY_BRAIN_NOT_FOUND"}) from exc
    background_tasks.add_task(
        refresh_semantic_memory_safely,
        semantic_materializer,
        novel_id,
    )
    return {
        "data": {
            "story_brain_id": novel_id,
            "novel_id": novel_id,
            "status": "queued",
        }
    }


# ──────────────────────────────────────────────
#  Internal Server-to-Server Writing API (Platform Trust Contract)
# ──────────────────────────────────────────────

@internal_router.get("/writing/generations/{generation_id}")
def get_internal_writing_generation(
    generation_id: str,
    request: Request,
    service: WritingService = Depends(get_writing_service),
):
    if getattr(service._repository,'supports_plan_edit_v1',False):
        # Privileged job lookup still requires real service credentials even in
        # a dev environment which disables generic router authentication.
        # Privileged lookup preserves P1 Accept Draft's user-tenant headers;
        # the Platform caller checks returned actor/tenant/chapter/revision.
        service_principal(request)
    try:
        job = service.get_generation(generation_id)
    except Exception as exc:
        raise HTTPException(404, detail={"code": "GENERATION_NOT_FOUND", "message": str(exc)}) from exc

    return {
        "data": {
            "job_id": job.job_id,
            "novel_id": job.novel_id,
            "chapter_id": job.chapter_id,
            "revision_id": job.revision_id,
            "content_hash": job.content_hash,
            "operation": job.operation,
            "draft": job.draft,
            "patch": asdict(job.patch) if job.patch else None,
            "validation_status": job.validation_status,
            "validations": [asdict(v) for v in job.validations],
            "status": job.status,
            "tenant_id": job.tenant_id,
            "actor_id": job.actor_id,
            "idempotency_key": job.idempotency_key,
            "brain_version_used": job.brain_version_used,
            "context_hash": job.context_hash,
            "chapter_number": job.chapter_number,
        }
    }


@internal_router.get("/proposals/{proposal_id}/novel")
def resolve_proposal_novel(
    proposal_id: str,
    service: NarrativeApplicationService = Depends(get_narrative_service),
):
    try:
        novel_id, proposal = service.resolve_proposal_novel(proposal_id)
        return {"data": {"novel_id": str(novel_id), "proposal_id": proposal.proposal_id}}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail={"code": "PROPOSAL_NOT_FOUND"}) from exc


@internal_router.get("/proposal-groups/{group_id}/novel")
def resolve_proposal_group_novel(
    group_id: str,
    service: NarrativeApplicationService = Depends(get_narrative_service),
):
    try:
        novel_id, proposals = service.resolve_proposal_group_novel(group_id)
        return {
            "data": {
                "novel_id": str(novel_id),
                "group_id": group_id,
                "proposal_ids": [p.proposal_id for p in proposals],
            }
        }
    except KeyError as exc:
        raise HTTPException(status_code=404, detail={"code": "PROPOSAL_GROUP_NOT_FOUND"}) from exc


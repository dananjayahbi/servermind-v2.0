"""Collaboration, sharing, on-call, reviews, and postmortems (COL-01..COL-10)."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Query

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(prefix="/collaboration", tags=["collaboration"])


@router.get("/comments")
async def list_comments(
    state: StateDep,
    _operator: OperatorDep,
    entity_type: str = Query(..., min_length=1),
    entity_id: str = Query(..., min_length=1),
    include_resolved: bool = Query(default=True),
) -> list[dict[str, Any]]:
    return state.collaboration.list_comments(
        entity_type=entity_type, entity_id=entity_id, include_resolved=include_resolved
    )


@router.post("/comments", status_code=201)
async def add_comment(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return state.collaboration.add_comment(payload)


@router.post("/comments/{comment_id}/resolve")
async def resolve_comment(
    state: StateDep, _operator: OperatorDep, comment_id: str
) -> dict[str, Any]:
    return state.collaboration.resolve_comment(comment_id)


@router.delete("/comments/{comment_id}")
async def delete_comment(
    state: StateDep, _operator: OperatorDep, comment_id: str
) -> dict[str, Any]:
    return state.collaboration.delete_comment(comment_id)


@router.get("/handoffs")
async def list_handoffs(
    state: StateDep, _operator: OperatorDep, status: str | None = Query(default=None)
) -> list[dict[str, Any]]:
    return state.collaboration.list_handoffs(status=status)


@router.post("/handoffs", status_code=201)
async def create_handoff(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return state.collaboration.create_handoff(payload)


@router.post("/handoffs/{handoff_id}/ack")
async def acknowledge_handoff(
    state: StateDep, _operator: OperatorDep, handoff_id: str
) -> dict[str, Any]:
    return state.collaboration.acknowledge_handoff(handoff_id)


@router.post("/presence")
async def heartbeat(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    return await asyncio.to_thread(state.collaboration.heartbeat, payload or {})


@router.get("/presence")
async def presence(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.collaboration.presence()


@router.get("/shares")
async def list_shares(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.collaboration.list_share_links()


@router.post("/shares", status_code=201)
async def create_share(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return state.collaboration.create_share_link(payload)


@router.post("/shares/{share_id}/revoke")
async def revoke_share(
    state: StateDep, _operator: OperatorDep, share_id: str
) -> dict[str, Any]:
    return state.collaboration.revoke_share(share_id)


@router.get("/shares/resolve/{token}")
async def resolve_share(state: StateDep, token: str) -> dict[str, Any]:
    return state.collaboration.resolve_share(token)


@router.get("/approval-votes/{approval_id}")
async def approval_votes(
    state: StateDep, _operator: OperatorDep, approval_id: str
) -> dict[str, Any]:
    return state.collaboration.approval_votes(approval_id)


@router.get("/oncall")
async def list_oncall(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.collaboration.list_schedules()


@router.post("/oncall", status_code=201)
async def create_oncall(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return state.collaboration.create_schedule(payload)


@router.get("/oncall/current")
async def current_oncall(
    state: StateDep, _operator: OperatorDep, schedule_id: str | None = Query(default=None)
) -> list[dict[str, Any]]:
    return state.collaboration.current_on_call(schedule_id)


@router.put("/oncall/{schedule_id}")
async def update_oncall(
    state: StateDep,
    _operator: OperatorDep,
    schedule_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return state.collaboration.update_schedule(schedule_id, payload)


@router.delete("/oncall/{schedule_id}")
async def delete_oncall(
    state: StateDep, _operator: OperatorDep, schedule_id: str
) -> dict[str, Any]:
    return state.collaboration.delete_schedule(schedule_id)


@router.get("/incidents")
async def list_incidents(
    state: StateDep, _operator: OperatorDep, status: str | None = Query(default=None)
) -> list[dict[str, Any]]:
    return state.collaboration.list_incidents(status=status)


@router.post("/incidents", status_code=201)
async def create_incident(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return state.collaboration.create_incident(payload)


@router.post("/incidents/{incident_id}/close")
async def close_incident(
    state: StateDep, _operator: OperatorDep, incident_id: str, payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    return state.collaboration.close_incident(
        incident_id, note=(payload or {}).get("note")
    )


@router.get("/teams")
async def list_teams(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.collaboration.list_teams()


@router.post("/teams", status_code=201)
async def create_team(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return state.collaboration.create_team(payload)


@router.put("/teams/{team_id}")
async def update_team(
    state: StateDep, _operator: OperatorDep, team_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    return state.collaboration.update_team(team_id, payload)


@router.delete("/teams/{team_id}")
async def delete_team(
    state: StateDep, _operator: OperatorDep, team_id: str
) -> dict[str, Any]:
    return state.collaboration.delete_team(team_id)


@router.get("/reviews")
async def list_reviews(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.collaboration.list_reviews()


@router.post("/reviews", status_code=201)
async def create_review(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return state.collaboration.create_review(payload)


@router.post("/reviews/{review_id}/sign-off")
async def sign_off_review(
    state: StateDep,
    _operator: OperatorDep,
    review_id: str,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return state.collaboration.sign_off_review(
        review_id, notes=(payload or {}).get("notes")
    )


@router.get("/postmortem-templates")
async def list_templates(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.collaboration.list_templates()


@router.post("/postmortem-templates", status_code=201)
async def create_template(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return state.collaboration.create_template(payload)


@router.get("/postmortems")
async def list_postmortems(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.collaboration.list_postmortems()


@router.post("/postmortems", status_code=201)
async def create_postmortem(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return state.collaboration.create_postmortem(payload)


@router.post("/postmortems/{postmortem_id}/sign-off")
async def sign_off_postmortem(
    state: StateDep, _operator: OperatorDep, postmortem_id: str
) -> dict[str, Any]:
    return state.collaboration.sign_off_postmortem(postmortem_id)

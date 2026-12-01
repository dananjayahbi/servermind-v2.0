"""Operator fleet management endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(tags=["fleet"])


class ImportPreview(BaseModel):
    source: str
    content: str
    filename: str | None = None


class ImportCommit(BaseModel):
    include_duplicates: bool = False
    create_groups: bool = True


class DiscoveryCreate(BaseModel):
    cidr: str
    ports: list[int] = [22]
    note: str | None = None


class DiscoveryPromote(BaseModel):
    addresses: list[str] | None = None
    username: str = "root"
    environment: str = "dev"
    tags: list[str] = ["discovered"]


class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str | None = None
    color: str = "teal"
    member_ids: list[str] = []
    tags: list[str] = []


class GroupUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    color: str | None = None
    member_ids: list[str] | None = None
    tags: list[str] | None = None


class GroupMembers(BaseModel):
    member_ids: list[str]


class BulkRequest(BaseModel):
    profile_ids: list[str]
    action: str
    params: dict[str, Any] = {}


class MaintenanceRequest(BaseModel):
    enabled: bool = True
    until: str | None = None
    note: str | None = None


class RunbookCreate(BaseModel):
    model_config = ConfigDict(extra="allow")

    title: str
    kind: str = "note"
    content: str = ""
    tags: list[str] = []
    sort_order: int = 0


class RunbookUpdate(BaseModel):
    model_config = ConfigDict(extra="allow")

    title: str | None = None
    kind: str | None = None
    content: str | None = None
    tags: list[str] | None = None
    sort_order: int | None = None


class BlueprintCreate(BaseModel):
    name: str
    description: str | None = None
    spec: dict[str, Any] = {}


class BlueprintUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    spec: dict[str, Any] | None = None


class BlueprintApply(BaseModel):
    blueprint_id: str
    dry_run: bool = True
    approved: bool = False


class EdgeCreate(BaseModel):
    source_profile_id: str
    target_profile_id: str
    kind: str = "depends_on"
    label: str | None = None
    meta: dict[str, Any] = {}


class InventoryCapture(BaseModel):
    kinds: list[str] = ["packages", "services"]


class DesiredStateInput(BaseModel):
    spec: dict[str, Any]


class AlertRuleCreate(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str
    metric: str = "cpu_percent"
    operator: str = ">"
    threshold: float = 90.0
    severity: str = "warning"
    scope: dict[str, Any] = {}
    sustained_samples: int = 1
    cooldown_sec: int = 1800
    enabled: bool = True


class AlertRuleUpdate(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str | None = None
    metric: str | None = None
    operator: str | None = None
    threshold: float | None = None
    severity: str | None = None
    scope: dict[str, Any] | None = None
    sustained_samples: int | None = None
    cooldown_sec: int | None = None
    enabled: bool | None = None


class CertificateRegister(BaseModel):
    profile_id: str | None = None
    name: str | None = None
    key_id: str = ""
    principals: list[str] = []
    certificate_path: str
    public_key_path: str | None = None
    serial: int | None = None
    valid_before: str | None = None
    meta: dict[str, Any] = {}


class CertificateIssue(BaseModel):
    ttl_sec: int | None = None
    principals: list[str] | None = None


class DecommissionStart(BaseModel):
    reason: str | None = None


class CredentialRotate(BaseModel):
    password: str | None = None
    sudo_password: str | None = None
    passphrase: str | None = None
    ppk_file_path: str | None = None
    expires_at: str | None = None


class AddressAck(BaseModel):
    note: str | None = None


@router.get("/fleet/overview")
async def fleet_overview(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.fleet.overview()


@router.get("/fleet/health")
async def fleet_health(
    state: StateDep, _operator: OperatorDep, environment: str | None = None
) -> dict[str, Any]:
    return state.fleet.fleet_health(environment=environment)


@router.get("/fleet/servers/{profile_id}/health")
async def server_health(
    profile_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.health_for_profile(profile_id)


@router.get("/fleet/groups")
async def list_groups(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.fleet.list_groups()


@router.post("/fleet/groups", status_code=201)
async def create_group(
    payload: GroupCreate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.create_group(payload.model_dump())


@router.put("/fleet/groups/{group_id}")
async def update_group(
    group_id: str, payload: GroupUpdate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.update_group(group_id, payload.model_dump(exclude_unset=True))


@router.delete("/fleet/groups/{group_id}", status_code=204)
async def delete_group(group_id: str, state: StateDep, _operator: OperatorDep) -> None:
    state.fleet.delete_group(group_id)


@router.put("/fleet/groups/{group_id}/members")
async def set_group_members(
    group_id: str, payload: GroupMembers, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.set_group_members(group_id, payload.member_ids)


@router.post("/fleet/bulk")
async def bulk_operation(
    payload: BulkRequest, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.bulk(
        profile_ids=payload.profile_ids, action=payload.action, params=payload.params
    )


@router.post("/fleet/imports/preview")
async def preview_import(
    payload: ImportPreview, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.preview_import(
        source=payload.source, content=payload.content, filename=payload.filename
    )


@router.get("/fleet/imports")
async def list_imports(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.fleet.list_imports()


@router.get("/fleet/imports/{import_id}")
async def get_import(
    import_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.get_import(import_id)


@router.post("/fleet/imports/{import_id}/commit")
async def commit_import(
    import_id: str, payload: ImportCommit, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.commit_import(
        import_id,
        include_duplicates=payload.include_duplicates,
        create_groups=payload.create_groups,
    )


@router.get("/fleet/discovery")
async def list_discoveries(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.fleet.list_discoveries()


@router.post("/fleet/discovery", status_code=201)
async def create_discovery(
    payload: DiscoveryCreate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.create_discovery(cidr=payload.cidr, ports=payload.ports, note=payload.note)


@router.post("/fleet/discovery/{discovery_id}/approve")
async def approve_discovery(
    discovery_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.approve_discovery(discovery_id)


@router.post("/fleet/discovery/{discovery_id}/run")
async def run_discovery(
    discovery_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.run_discovery(discovery_id)


@router.post("/fleet/discovery/{discovery_id}/promote")
async def promote_discovery(
    discovery_id: str, payload: DiscoveryPromote, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.promote_discovery(
        discovery_id,
        addresses=payload.addresses,
        username=payload.username,
        environment=payload.environment,
        tags=payload.tags,
    )


@router.post("/profiles/{profile_id}/preflight")
async def preflight(
    profile_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.preflight(profile_id)


@router.post("/profiles/{profile_id}/maintenance")
async def set_maintenance(
    profile_id: str, payload: MaintenanceRequest, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.set_maintenance(
        profile_id,
        enabled=payload.enabled,
        until=payload.until,
        note=payload.note,
    )


@router.post("/profiles/{profile_id}/credential/rotate")
async def rotate_credential(
    profile_id: str, payload: CredentialRotate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.rotate_credential(
        profile_id,
        payload.model_dump(exclude_none=True),
        expires_at=payload.expires_at,
    )


@router.get("/profiles/{profile_id}/runbooks")
async def list_runbooks(
    profile_id: str, state: StateDep, _operator: OperatorDep
) -> list[dict[str, Any]]:
    return state.fleet.list_runbooks(profile_id)


@router.post("/profiles/{profile_id}/runbooks", status_code=201)
async def create_runbook(
    profile_id: str, payload: RunbookCreate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.create_runbook(profile_id, payload.model_dump())


@router.put("/fleet/runbooks/{runbook_id}")
async def update_runbook(
    runbook_id: str, payload: RunbookUpdate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.update_runbook(runbook_id, payload.model_dump(exclude_unset=True))


@router.delete("/fleet/runbooks/{runbook_id}", status_code=204)
async def delete_runbook(
    runbook_id: str, state: StateDep, _operator: OperatorDep
) -> None:
    state.fleet.delete_runbook(runbook_id)


@router.get("/fleet/blueprints")
async def list_blueprints(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.fleet.list_blueprints()


@router.post("/fleet/blueprints", status_code=201)
async def create_blueprint(
    payload: BlueprintCreate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.create_blueprint(payload.model_dump())


@router.put("/fleet/blueprints/{blueprint_id}")
async def update_blueprint(
    blueprint_id: str, payload: BlueprintUpdate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.update_blueprint(blueprint_id, payload.model_dump(exclude_unset=True))


@router.delete("/fleet/blueprints/{blueprint_id}", status_code=204)
async def delete_blueprint(
    blueprint_id: str, state: StateDep, _operator: OperatorDep
) -> None:
    state.fleet.delete_blueprint(blueprint_id)


@router.post("/profiles/{profile_id}/blueprints/apply")
async def apply_blueprint(
    profile_id: str, payload: BlueprintApply, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.apply_blueprint(
        profile_id,
        payload.blueprint_id,
        dry_run=payload.dry_run,
        approved=payload.approved,
    )


@router.get("/fleet/topology")
async def topology(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.fleet.topology()


@router.get("/fleet/topology/{profile_id}/blast-radius")
async def blast_radius(
    profile_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.blast_radius(profile_id)


@router.post("/fleet/topology/edges", status_code=201)
async def create_edge(
    payload: EdgeCreate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.create_edge(payload.model_dump())


@router.delete("/fleet/topology/edges/{edge_id}", status_code=204)
async def delete_edge(edge_id: str, state: StateDep, _operator: OperatorDep) -> None:
    state.fleet.delete_edge(edge_id)


@router.post("/profiles/{profile_id}/inventory")
async def capture_inventory(
    profile_id: str, payload: InventoryCapture, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.capture_inventory(profile_id, kinds=payload.kinds)


@router.get("/profiles/{profile_id}/inventory")
async def list_inventory(
    profile_id: str,
    state: StateDep,
    _operator: OperatorDep,
    kind: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    return state.fleet.list_inventory(profile_id, kind=kind, limit=limit)


@router.get("/profiles/{profile_id}/inventory/latest")
async def latest_inventory(
    profile_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.latest_inventory(profile_id)


@router.put("/profiles/{profile_id}/desired-state")
async def set_desired_state(
    profile_id: str, payload: DesiredStateInput, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.set_desired_state(profile_id, payload.spec)


@router.get("/profiles/{profile_id}/desired-state")
async def get_desired_state(
    profile_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any] | None:
    return state.fleet.get_desired_state(profile_id)


@router.post("/profiles/{profile_id}/drift/check")
async def check_drift(
    profile_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.check_drift(profile_id)


@router.get("/fleet/alert-rules")
async def list_alert_rules(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.fleet.list_alert_rules()


@router.post("/fleet/alert-rules", status_code=201)
async def create_alert_rule(
    payload: AlertRuleCreate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.create_alert_rule(payload.model_dump())


@router.put("/fleet/alert-rules/{rule_id}")
async def update_alert_rule(
    rule_id: str, payload: AlertRuleUpdate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.update_alert_rule(rule_id, payload.model_dump(exclude_unset=True))


@router.delete("/fleet/alert-rules/{rule_id}", status_code=204)
async def delete_alert_rule(
    rule_id: str, state: StateDep, _operator: OperatorDep
) -> None:
    state.fleet.delete_alert_rule(rule_id)


@router.get("/fleet/alerts")
async def list_alerts(
    state: StateDep, _operator: OperatorDep, status: str = "open", limit: int = 100
) -> list[dict[str, Any]]:
    return state.fleet.list_alerts(status=status, limit=limit)


@router.post("/fleet/alerts/{alert_id}/acknowledge")
async def acknowledge_alert(
    alert_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.acknowledge_alert(alert_id)


@router.post("/fleet/metrics/snapshot")
async def snapshot_metrics(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.fleet.snapshot_metrics()


@router.get("/fleet/certificates")
async def list_certificates(
    state: StateDep, _operator: OperatorDep, profile_id: str | None = None
) -> list[dict[str, Any]]:
    return state.fleet.list_certificates(profile_id=profile_id)


@router.post("/fleet/certificates", status_code=201)
async def register_certificate(
    payload: CertificateRegister, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.register_certificate(payload.model_dump())


@router.post("/profiles/{profile_id}/certificate")
async def issue_certificate(
    profile_id: str, payload: CertificateIssue, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.issue_certificate(
        profile_id, ttl_sec=payload.ttl_sec, principals=payload.principals
    )


@router.post("/fleet/certificates/{certificate_id}/revoke")
async def revoke_certificate(
    certificate_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.revoke_certificate(certificate_id)


@router.get("/fleet/recordings")
async def list_recordings(
    state: StateDep, _operator: OperatorDep, actor_name: str | None = None, limit: int = 100
) -> list[dict[str, Any]]:
    return state.fleet.list_recordings(actor_name=actor_name, limit=limit)


@router.get("/fleet/recordings/{recording_id}")
async def get_recording(
    recording_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.get_recording(recording_id)


@router.post("/fleet/recordings/{recording_id}/close")
async def close_recording(
    recording_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.close_recording(recording_id)


@router.delete("/fleet/recordings/{recording_id}", status_code=204)
async def delete_recording(
    recording_id: str, state: StateDep, _operator: OperatorDep
) -> None:
    state.fleet.delete_recording(recording_id)


@router.get("/fleet/decommissions")
async def list_decommissions(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.fleet.list_decommissions()


@router.post("/profiles/{profile_id}/decommission", status_code=201)
async def start_decommission(
    profile_id: str, payload: DecommissionStart, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.start_decommission(profile_id, reason=payload.reason)


@router.post("/fleet/decommissions/{job_id}/advance")
async def advance_decommission(
    job_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.advance_decommission(job_id)


@router.post("/fleet/decommissions/{job_id}/cancel")
async def cancel_decommission(
    job_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.cancel_decommission(job_id)


@router.get("/fleet/host-keys")
async def list_host_keys(
    state: StateDep, _operator: OperatorDep, status: str | None = None
) -> list[dict[str, Any]]:
    return state.fleet.list_host_keys(status=status)


@router.post("/fleet/host-keys/{record_id}/approve")
async def approve_host_key(
    record_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.approve_host_key(record_id)


@router.post("/fleet/host-keys/{record_id}/reject")
async def reject_host_key(
    record_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.reject_host_key(record_id)


@router.get("/fleet/addresses")
async def list_addresses(
    state: StateDep, _operator: OperatorDep, changed_only: bool = True
) -> list[dict[str, Any]]:
    return state.fleet.list_address_changes(only_changed=changed_only)


@router.post("/fleet/addresses/check")
async def check_addresses(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.fleet.check_all_addresses()


@router.post("/profiles/{profile_id}/address/acknowledge")
async def acknowledge_address(
    profile_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.fleet.acknowledge_address_change(profile_id)

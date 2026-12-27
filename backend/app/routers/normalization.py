from __future__ import annotations

from datetime import datetime, timezone
from ipaddress import ip_address, ip_network
from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.dependencies import AdminOrAnalyst, AdminUser, CurrentUser, DatabaseSession
from app.models import (
    Analyst,
    AnalystExpertise,
    Asset,
    AssetNetworkAddress,
    AssetType,
    AssignmentRole,
    Department,
    Expertise,
    Severity,
    SlaPolicy,
)
from app.schemas.common import RequestModel
from app.services.permission_service import require_asset_access


router = APIRouter(tags=["Normalization & Lookup Entities"])


class LookupCreate(RequestModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=500)


class NetworkAddressCreate(RequestModel):
    ip_address: str = Field(min_length=3, max_length=45)
    interface_name: str = Field(default="eth0", min_length=1, max_length=64)
    is_primary: bool = True

    @field_validator("ip_address")
    @classmethod
    def validate_ip(cls, value: str) -> str:
        try:
            ip_address(value)
        except ValueError:
            try:
                ip_network(value, strict=False)
            except ValueError as err:
                raise ValueError("Must be a valid IPv4/IPv6 address or CIDR network.") from err
        return value


class AnalystSkillInput(RequestModel):
    expertise_id: int = Field(gt=0)
    proficiency_level: int | None = Field(default=None, ge=1, le=5)
    years_of_experience: int | None = Field(default=None, ge=0, le=60)


class AnalystExpertisePut(RequestModel):
    skills: list[AnalystSkillInput] = Field(min_length=1)


@router.get("/departments")
def list_departments(_: CurrentUser, db: DatabaseSession) -> list[dict[str, Any]]:
    rows = db.scalars(select(Department).order_by(Department.department_name)).all()
    return [
        {
            "department_id": d.department_id,
            "department_name": d.department_name,
            "description": d.description,
        }
        for d in rows
    ]


@router.post("/departments", status_code=status.HTTP_201_CREATED)
def create_department(
    payload: LookupCreate, _: AdminUser, db: DatabaseSession
) -> dict[str, Any]:
    dept = Department(
        department_name=payload.name.strip(),
        description=payload.description.strip() or f"{payload.name.strip()} department",
    )
    db.add(dept)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Department already exists.") from None
    db.refresh(dept)
    return {
        "department_id": dept.department_id,
        "department_name": dept.department_name,
        "description": dept.description,
    }


@router.get("/asset-types")
def list_asset_types(_: CurrentUser, db: DatabaseSession) -> list[dict[str, Any]]:
    rows = db.scalars(select(AssetType).order_by(AssetType.type_name)).all()
    return [
        {
            "asset_type_id": t.asset_type_id,
            "type_name": t.type_name,
            "description": t.description,
        }
        for t in rows
    ]


@router.post("/asset-types", status_code=status.HTTP_201_CREATED)
def create_asset_type(
    payload: LookupCreate, _: AdminOrAnalyst, db: DatabaseSession
) -> dict[str, Any]:
    item = AssetType(
        type_name=payload.name.strip(),
        description=payload.description.strip() or f"{payload.name.strip()} asset category",
    )
    db.add(item)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Asset type already exists.") from None
    db.refresh(item)
    return {
        "asset_type_id": item.asset_type_id,
        "type_name": item.type_name,
        "description": item.description,
    }


@router.get("/expertise")
def list_expertise(_: CurrentUser, db: DatabaseSession) -> list[dict[str, Any]]:
    rows = db.scalars(select(Expertise).order_by(Expertise.expertise_name)).all()
    return [
        {
            "expertise_id": e.expertise_id,
            "expertise_name": e.expertise_name,
            "description": e.description,
        }
        for e in rows
    ]


@router.post("/expertise", status_code=status.HTTP_201_CREATED)
def create_expertise(
    payload: LookupCreate, _: AdminUser, db: DatabaseSession
) -> dict[str, Any]:
    item = Expertise(
        expertise_name=payload.name.strip(),
        description=payload.description.strip() or f"{payload.name.strip()} specialization",
    )
    db.add(item)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Expertise already exists.") from None
    db.refresh(item)
    return {
        "expertise_id": item.expertise_id,
        "expertise_name": item.expertise_name,
        "description": item.description,
    }


@router.get("/assignment-roles")
def list_assignment_roles(_: CurrentUser, db: DatabaseSession) -> list[dict[str, Any]]:
    rows = db.scalars(select(AssignmentRole).order_by(AssignmentRole.role_id)).all()
    return [
        {
            "role_id": r.role_id,
            "role_name": r.role_name,
            "description": r.description,
        }
        for r in rows
    ]


@router.get("/sla-policies")
def list_sla_policies(_: CurrentUser, db: DatabaseSession) -> list[dict[str, Any]]:
    rows = db.execute(
        select(SlaPolicy, Severity.level)
        .join(Severity, Severity.severity_id == SlaPolicy.severity_id)
        .order_by(SlaPolicy.severity_id, SlaPolicy.version.desc())
    ).all()
    return [
        {
            "policy_id": p.policy_id,
            "severity_id": p.severity_id,
            "severity_level": level,
            "version": p.version,
            "response_hours": p.response_hours,
            "resolution_hours": p.resolution_hours,
            "effective_from": p.effective_from,
            "effective_until": p.effective_until,
            "is_active": p.effective_until is None,
        }
        for p, level in rows
    ]


@router.get("/assets/{asset_id}/network-addresses")
def list_asset_network_addresses(
    asset_id: int, current_user: AdminOrAnalyst, db: DatabaseSession
) -> list[dict[str, Any]]:
    if db.get(Asset, asset_id) is None:
        raise HTTPException(status_code=404, detail="Asset not found.")
    require_asset_access(db, asset_id, current_user)
    rows = db.scalars(
        select(AssetNetworkAddress)
        .where(AssetNetworkAddress.asset_id == asset_id)
        .order_by(AssetNetworkAddress.assigned_until.is_(None).desc(), AssetNetworkAddress.is_primary.desc(), AssetNetworkAddress.assigned_from.desc())
    ).all()
    return [
        {
            "address_id": a.address_id,
            "asset_id": a.asset_id,
            "ip_address": str(a.ip_address).split("/")[0],
            "interface_name": a.interface_name,
            "is_primary": a.is_primary,
            "assigned_from": a.assigned_from,
            "assigned_until": a.assigned_until,
        }
        for a in rows
    ]


@router.post("/assets/{asset_id}/network-addresses", status_code=status.HTTP_201_CREATED)
def add_asset_network_address(
    asset_id: int,
    payload: NetworkAddressCreate,
    current_user: AdminOrAnalyst,
    db: DatabaseSession,
) -> dict[str, Any]:
    if db.get(Asset, asset_id) is None:
        raise HTTPException(status_code=404, detail="Asset not found.")
    require_asset_access(db, asset_id, current_user)
    now = datetime.now(timezone.utc)
    if payload.is_primary:
        active_primaries = db.scalars(
            select(AssetNetworkAddress).where(
                AssetNetworkAddress.asset_id == asset_id,
                AssetNetworkAddress.is_primary.is_(True),
                AssetNetworkAddress.assigned_until.is_(None),
            )
        ).all()
        for prev in active_primaries:
            prev.assigned_until = now
    addr = AssetNetworkAddress(
        asset_id=asset_id,
        ip_address=payload.ip_address,
        interface_name=payload.interface_name.strip(),
        is_primary=payload.is_primary,
        assigned_from=now,
    )
    db.add(addr)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Active IP address conflict or duplicate primary interface.") from None
    db.refresh(addr)
    return {
        "address_id": addr.address_id,
        "asset_id": addr.asset_id,
        "ip_address": str(addr.ip_address).split("/")[0],
        "interface_name": addr.interface_name,
        "is_primary": addr.is_primary,
        "assigned_from": addr.assigned_from,
        "assigned_until": addr.assigned_until,
    }


@router.patch("/assets/{asset_id}/network-addresses/{address_id}/retire")
def retire_asset_network_address(
    asset_id: int, address_id: int, current_user: AdminOrAnalyst, db: DatabaseSession
) -> dict[str, Any]:
    if db.get(Asset, asset_id) is None:
        raise HTTPException(status_code=404, detail="Asset not found.")
    require_asset_access(db, asset_id, current_user)
    addr = db.get(AssetNetworkAddress, address_id)
    if addr is None or addr.asset_id != asset_id:
        raise HTTPException(status_code=404, detail="Network address not found.")
    if addr.assigned_until is None:
        addr.assigned_until = datetime.now(timezone.utc)
        db.commit()
        db.refresh(addr)
    return {
        "address_id": addr.address_id,
        "assigned_until": addr.assigned_until,
    }


@router.get("/analysts/{analyst_id}/expertise")
def get_analyst_expertise(
    analyst_id: int, _: CurrentUser, db: DatabaseSession
) -> list[dict[str, Any]]:
    if db.get(Analyst, analyst_id) is None:
        raise HTTPException(status_code=404, detail="Analyst not found.")
    rows = db.execute(
        select(AnalystExpertise, Expertise.expertise_name)
        .join(Expertise, Expertise.expertise_id == AnalystExpertise.expertise_id)
        .where(AnalystExpertise.analyst_id == analyst_id)
        .order_by(Expertise.expertise_name)
    ).all()
    return [
        {
            "analyst_id": ae.analyst_id,
            "expertise_id": ae.expertise_id,
            "expertise_name": name,
            "proficiency_level": ae.proficiency_level,
            "years_of_experience": ae.years_of_experience,
        }
        for ae, name in rows
    ]


@router.put("/analysts/{analyst_id}/expertise")
def replace_analyst_expertise(
    analyst_id: int,
    payload: AnalystExpertisePut,
    _: AdminUser,
    db: DatabaseSession,
) -> list[dict[str, Any]]:
    if db.get(Analyst, analyst_id) is None:
        raise HTTPException(status_code=404, detail="Analyst not found.")
    seen: set[int] = set()
    for s in payload.skills:
        if s.expertise_id in seen:
            raise HTTPException(status_code=409, detail="Duplicate expertise_id in analyst skill list.")
        seen.add(s.expertise_id)
        if db.get(Expertise, s.expertise_id) is None:
            raise HTTPException(status_code=404, detail=f"Expertise {s.expertise_id} not found.")
    existing = db.scalars(select(AnalystExpertise).where(AnalystExpertise.analyst_id == analyst_id)).all()
    for link in existing:
        db.delete(link)
    db.flush()
    for s in payload.skills:
        db.add(
            AnalystExpertise(
                analyst_id=analyst_id,
                expertise_id=s.expertise_id,
                proficiency_level=s.proficiency_level,
                years_of_experience=s.years_of_experience,
            )
        )
    db.commit()
    return get_analyst_expertise(analyst_id, _, db)

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum as SqlEnum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def enum_values(enum_class: type[Enum]) -> list[str]:
    return [str(member.value) for member in enum_class]


class Role(str, Enum):
    ADMIN = "ADMIN"
    ANALYST = "ANALYST"
    REPORTER = "REPORTER"


class IncidentStatus(str, Enum):
    OPEN = "Open"
    ASSIGNED = "Assigned"
    UNDER_INVESTIGATION = "Under Investigation"
    IN_PROGRESS = "In Progress"
    RESOLVED = "Resolved"
    CLOSED = "Closed"


class User(Base):
    __tablename__ = "users"

    user_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[Role] = mapped_column(
        SqlEnum(
            Role,
            name="role_enum",
            native_enum=False,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
        default=Role.REPORTER,
        index=True,
    )
    department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.department_id", ondelete="RESTRICT"),
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    department_rel: Mapped[Department | None] = relationship("Department", lazy="selectin")
    analyst_profile: Mapped[Analyst | None] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    reported_incidents: Mapped[list[Incident]] = relationship(
        back_populates="reporter", foreign_keys="Incident.reported_by"
    )
    actions: Mapped[list[Action]] = relationship(back_populates="performer")
    audit_logs: Mapped[list[AuditLog]] = relationship(back_populates="performer")

    @property
    def department(self) -> str | None:
        return self.department_rel.department_name if self.department_rel is not None else None


class Analyst(Base):
    __tablename__ = "analysts"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True
    )

    user: Mapped[User] = relationship(back_populates="analyst_profile")
    expertise_links: Mapped[list[AnalystExpertise]] = relationship(
        "AnalystExpertise",
        back_populates="analyst",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    assignments: Mapped[list[IncidentAssignment]] = relationship(
        back_populates="analyst"
    )

    @property
    def expertise(self) -> str:
        names = sorted(
            {
                link.expertise_rel.expertise_name
                for link in self.expertise_links
                if link.expertise_rel is not None
            }
        )
        return ", ".join(names) if names else "Generalist"

    @property
    def workload(self) -> int:
        return sum(
            1
            for a in self.assignments
            if a.ended_at is None
            and a.incident is not None
            and a.incident.status not in (IncidentStatus.RESOLVED, IncidentStatus.CLOSED)
        )


class IncidentType(Base):
    __tablename__ = "incident_types"

    type_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)

    incidents: Mapped[list[Incident]] = relationship(back_populates="incident_type")


class Severity(Base):
    __tablename__ = "severity"

    severity_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    level: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)

    incidents: Mapped[list[Incident]] = relationship(back_populates="severity")
    sla_policies: Mapped[list[SlaPolicy]] = relationship(
        "SlaPolicy", back_populates="severity", lazy="selectin"
    )

    def _active_policy(self) -> SlaPolicy | None:
        active = [p for p in self.sla_policies if p.effective_until is None]
        if not active:
            return max(self.sla_policies, key=lambda p: p.version, default=None)
        return max(active, key=lambda p: p.version)

    @property
    def response_sla_hours(self) -> int:
        policy = self._active_policy()
        return policy.response_hours if policy is not None else 24

    @property
    def resolution_sla_hours(self) -> int:
        policy = self._active_policy()
        return policy.resolution_hours if policy is not None else 72


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint(
            "resolved_date IS NULL OR resolved_date >= reported_date",
            name="resolved_after_reported",
        ),
        CheckConstraint(
            "status NOT IN ('Resolved', 'Closed') OR resolved_date IS NOT NULL",
            name="resolved_status_requires_date",
        ),
        Index("ix_incidents_status_reported_date", "status", "reported_date"),
        Index(
            "ix_incidents_title_trgm",
            "title",
            postgresql_using="gin",
            postgresql_ops={"title": "gin_trgm_ops"},
        ).ddl_if(dialect="postgresql"),
        Index(
            "ix_incidents_description_trgm",
            "description",
            postgresql_using="gin",
            postgresql_ops={"description": "gin_trgm_ops"},
        ).ddl_if(dialect="postgresql"),
    )

    incident_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    type_id: Mapped[int] = mapped_column(
        ForeignKey("incident_types.type_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    severity_id: Mapped[int] = mapped_column(
        ForeignKey("severity.severity_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    reported_by: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    status: Mapped[IncidentStatus] = mapped_column(
        SqlEnum(
            IncidentStatus,
            name="incident_status_enum",
            native_enum=False,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
        default=IncidentStatus.OPEN,
        index=True,
    )
    reported_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
        index=True,
    )
    first_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"),
        index=True,
    )
    sla_policy_id: Mapped[int] = mapped_column(
        ForeignKey("sla_policies.policy_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    reporter: Mapped[User] = relationship(
        back_populates="reported_incidents", foreign_keys=[reported_by]
    )
    incident_type: Mapped[IncidentType] = relationship(back_populates="incidents")
    severity: Mapped[Severity] = relationship(back_populates="incidents")
    sla_policy: Mapped[SlaPolicy | None] = relationship()
    asset_links: Mapped[list[IncidentAsset]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )
    assignments: Mapped[list[IncidentAssignment]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )
    actions: Mapped[list[Action]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )
    threat_actor_links: Mapped[list[IncidentThreatActor]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )
    status_history: Mapped[list[IncidentStatusHistory]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )
    audit_logs: Mapped[list[AuditLog]] = relationship(back_populates="incident")


class Asset(Base):
    __tablename__ = "assets"

    asset_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    asset_type_id: Mapped[int] = mapped_column(
        ForeignKey("asset_types.asset_type_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.department_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    asset_type_rel: Mapped[AssetType] = relationship("AssetType", lazy="selectin")
    department_rel: Mapped[Department] = relationship("Department", lazy="selectin")
    network_addresses: Mapped[list[AssetNetworkAddress]] = relationship(
        "AssetNetworkAddress",
        back_populates="asset",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    incident_links: Mapped[list[IncidentAsset]] = relationship(
        back_populates="asset", passive_deletes="all"
    )

    @property
    def type(self) -> str:
        return self.asset_type_rel.type_name if self.asset_type_rel is not None else "Unspecified"

    @property
    def department(self) -> str:
        return self.department_rel.department_name if self.department_rel is not None else "Unassigned"

    @property
    def ip_address(self) -> str | None:
        active = [a for a in self.network_addresses if a.assigned_until is None]
        primary = [a for a in active if a.is_primary]
        chosen = primary[0] if primary else (active[0] if active else None)
        return str(chosen.ip_address).split("/")[0] if chosen is not None else None


class IncidentAsset(Base):
    __tablename__ = "incident_assets"

    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.incident_id", ondelete="CASCADE"), primary_key=True
    )
    asset_id: Mapped[int] = mapped_column(
        ForeignKey("assets.asset_id", ondelete="RESTRICT"),
        primary_key=True,
        index=True,
    )
    impact_type: Mapped[str] = mapped_column(String(120), nullable=False)

    incident: Mapped[Incident] = relationship(back_populates="asset_links")
    asset: Mapped[Asset] = relationship(back_populates="incident_links")


class IncidentAssignment(Base):
    __tablename__ = "incident_assignment"
    __table_args__ = (
        Index(
            "uq_incident_assignment_active_analyst",
            "incident_id",
            "analyst_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
            sqlite_where=text("ended_at IS NULL"),
        ),
        CheckConstraint(
            "(ended_at IS NULL AND ended_by IS NULL) OR "
            "(ended_at IS NOT NULL AND ended_by IS NOT NULL AND ended_at >= assigned_date)",
            name="assignment_valid_end",
        ),
        Index("ix_assignment_incident_date", "incident_id", "assigned_date"),
    )

    assignment_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.incident_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    analyst_id: Mapped[int] = mapped_column(
        ForeignKey("analysts.user_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    assigned_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    role_id: Mapped[int] = mapped_column(
        ForeignKey("assignment_roles.role_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT", name="fk_assignment_ended_by"),
        index=True,
    )

    incident: Mapped[Incident] = relationship(back_populates="assignments")
    analyst: Mapped[Analyst] = relationship(back_populates="assignments")
    role_rel: Mapped[AssignmentRole] = relationship("AssignmentRole", lazy="selectin")

    @property
    def role(self) -> str:
        return self.role_rel.role_name if self.role_rel is not None else "Primary Analyst"


class Action(Base):
    __tablename__ = "actions"
    __table_args__ = (Index("ix_actions_incident_date", "incident_id", "action_date"),)

    action_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.incident_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    performed_by: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    action_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    incident: Mapped[Incident] = relationship(back_populates="actions")
    performer: Mapped[User] = relationship(back_populates="actions")


class ThreatActor(Base):
    __tablename__ = "threat_actors"

    actor_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    alias: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)

    incident_links: Mapped[list[IncidentThreatActor]] = relationship(
        back_populates="threat_actor", passive_deletes="all"
    )


class IncidentThreatActor(Base):
    __tablename__ = "incident_threat_actors"

    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.incident_id", ondelete="CASCADE"), primary_key=True
    )
    actor_id: Mapped[int] = mapped_column(
        ForeignKey("threat_actors.actor_id", ondelete="RESTRICT"),
        primary_key=True,
        index=True,
    )

    incident: Mapped[Incident] = relationship(back_populates="threat_actor_links")
    threat_actor: Mapped[ThreatActor] = relationship(back_populates="incident_links")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_timestamp_id", "timestamp", "log_id"),)

    log_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.incident_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    performed_by: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    action_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    action_data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
        index=True,
    )

    incident: Mapped[Incident] = relationship(back_populates="audit_logs")
    performer: Mapped[User] = relationship(back_populates="audit_logs")


class IncidentStatusHistory(Base):
    __tablename__ = "incident_status_history"
    __table_args__ = (
        Index("ix_status_history_incident_changed", "incident_id", "changed_at"),
    )

    history_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.incident_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    old_status: Mapped[IncidentStatus | None] = mapped_column(
        SqlEnum(
            IncidentStatus,
            name="incident_status_enum",
            native_enum=False,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=True,
    )
    new_status: Mapped[IncidentStatus] = mapped_column(
        SqlEnum(
            IncidentStatus,
            name="incident_status_enum",
            native_enum=False,
            create_constraint=True,
            values_callable=enum_values,
        ),
        nullable=False,
    )
    changed_by: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    reason: Mapped[str | None] = mapped_column(Text)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    incident: Mapped[Incident] = relationship(back_populates="status_history")
    changer: Mapped[User] = relationship()


class Department(Base):
    __tablename__ = "departments"
    __table_args__ = (UniqueConstraint("department_name", name="uq_departments_name"),)

    department_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    department_name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )


class Expertise(Base):
    __tablename__ = "expertise"
    __table_args__ = (UniqueConstraint("expertise_name", name="uq_expertise_name"),)

    expertise_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    expertise_name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )


class AnalystExpertise(Base):
    __tablename__ = "analyst_expertise"
    __table_args__ = (
        CheckConstraint(
            "proficiency_level IS NULL OR (proficiency_level BETWEEN 1 AND 5)",
            name="proficiency_range",
        ),
        CheckConstraint(
            "years_of_experience IS NULL OR years_of_experience >= 0",
            name="experience_nonnegative",
        ),
    )

    analyst_id: Mapped[int] = mapped_column(
        ForeignKey("analysts.user_id", ondelete="CASCADE"), primary_key=True
    )
    expertise_id: Mapped[int] = mapped_column(
        ForeignKey("expertise.expertise_id", ondelete="RESTRICT"),
        primary_key=True,
        index=True,
    )
    proficiency_level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    years_of_experience: Mapped[int | None] = mapped_column(Integer, nullable=True)

    analyst: Mapped[Analyst] = relationship("Analyst", back_populates="expertise_links")
    expertise_rel: Mapped[Expertise] = relationship("Expertise", lazy="selectin")


class AssetType(Base):
    __tablename__ = "asset_types"
    __table_args__ = (UniqueConstraint("type_name", name="uq_asset_types_name"),)

    asset_type_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    type_name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )


class AssignmentRole(Base):
    __tablename__ = "assignment_roles"
    __table_args__ = (UniqueConstraint("role_name", name="uq_assignment_roles_name"),)

    role_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    role_name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )


class SlaPolicy(Base):
    __tablename__ = "sla_policies"
    __table_args__ = (
        UniqueConstraint("severity_id", "version", name="uq_sla_policy_severity_version"),
        CheckConstraint("version > 0", name="sla_version_positive"),
        CheckConstraint("response_hours > 0", name="sla_policy_response_positive"),
        CheckConstraint("resolution_hours >= response_hours", name="sla_policy_resolution_valid"),
        CheckConstraint(
            "effective_until IS NULL OR effective_until > effective_from",
            name="sla_policy_effective_window_valid",
        ),
        Index(
            "uq_sla_policy_one_active_per_severity",
            "severity_id",
            unique=True,
            postgresql_where=text("effective_until IS NULL"),
            sqlite_where=text("effective_until IS NULL"),
        ),
    )

    policy_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    severity_id: Mapped[int] = mapped_column(
        ForeignKey("severity.severity_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    response_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    resolution_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    effective_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    effective_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"),
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )


    severity: Mapped[Severity] = relationship("Severity", back_populates="sla_policies")


class AssetNetworkAddress(Base):
    __tablename__ = "asset_network_addresses"
    __table_args__ = (
        CheckConstraint(
            "assigned_until IS NULL OR assigned_until >= assigned_from",
            name="asset_ip_window_valid",
        ),
        Index(
            "uq_asset_primary_active_ip",
            "asset_id",
            unique=True,
            postgresql_where=text("is_primary = true AND assigned_until IS NULL"),
            sqlite_where=text("is_primary = true AND assigned_until IS NULL"),
        ),
        Index(
            "uq_active_network_ip",
            "ip_address",
            unique=True,
            postgresql_where=text("assigned_until IS NULL"),
            sqlite_where=text("assigned_until IS NULL"),
        ),
    )

    address_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    asset_id: Mapped[int] = mapped_column(
        ForeignKey("assets.asset_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    ip_address: Mapped[str] = mapped_column(
        String(45).with_variant(INET(), "postgresql"),
        nullable=False,
    )
    interface_name: Mapped[str] = mapped_column(
        String(64), nullable=False, default="eth0", server_default="eth0"
    )
    is_primary: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    assigned_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    assigned_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    asset: Mapped[Asset] = relationship("Asset", back_populates="network_addresses")


class AuditCheckpoint(Base):
    __tablename__ = "audit_checkpoints"

    checkpoint_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_log_id: Mapped[int] = mapped_column(
        ForeignKey("audit_logs.log_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    records_count: Mapped[int] = mapped_column(Integer, nullable=False)
    chain_head_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    checkpoint_signature: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"),
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )


class EventOutbox(Base):
    __tablename__ = "event_outbox"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'PROCESSED', 'FAILED')",
            name="outbox_status_valid",
        ),
        CheckConstraint("retry_count >= 0", name="outbox_retry_nonnegative"),
        Index(
            "ix_outbox_pending_ready",
            "next_retry_at",
            "event_id",
            postgresql_where=text("status = 'PENDING'"),
            sqlite_where=text("status = 'PENDING'"),
        ),
    )

    event_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    aggregate_type: Mapped[str] = mapped_column(String(80), nullable=False)
    aggregate_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="PENDING", server_default="PENDING", index=True
    )
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    next_retry_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)

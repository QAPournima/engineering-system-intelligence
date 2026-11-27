from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Environment(Base):
    __tablename__ = "environments"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    connected: Mapped[bool] = mapped_column(Boolean, default=False)


class Team(Base):
    __tablename__ = "teams"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True, nullable=False)


class Repository(Base):
    __tablename__ = "repositories"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    url: Mapped[str] = mapped_column(String, default="")
    team_id: Mapped[str | None] = mapped_column(ForeignKey("teams.id"))
    default_branch: Mapped[str] = mapped_column(String, default="main")
    team: Mapped[Team | None] = relationship()


class Service(Base):
    __tablename__ = "services"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    environment_id: Mapped[str] = mapped_column(ForeignKey("environments.id"), nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    service_type: Mapped[str] = mapped_column(String, nullable=False)
    repository_id: Mapped[str | None] = mapped_column(ForeignKey("repositories.id"))
    team_id: Mapped[str | None] = mapped_column(ForeignKey("teams.id"))
    technical_owner: Mapped[str] = mapped_column(String, default="")
    base_url: Mapped[str] = mapped_column(String, default="")
    tech_stack: Mapped[str] = mapped_column(String, default="")
    version: Mapped[str] = mapped_column(String, default="")
    health_status: Mapped[str] = mapped_column(String, default="unknown")
    health_source: Mapped[str] = mapped_column(String, default="not_checked")
    ownership_source: Mapped[str] = mapped_column(String, default="manual")
    sample: Mapped[bool] = mapped_column(Boolean, default=False)
    position_x: Mapped[float] = mapped_column(Float, default=0)
    position_y: Mapped[float] = mapped_column(Float, default=0)
    repository: Mapped[Repository | None] = relationship()
    team: Mapped[Team | None] = relationship()
    endpoints: Mapped[list["ApiEndpoint"]] = relationship(back_populates="service", cascade="all, delete-orphan")
    checks: Mapped[list["HealthDefinition"]] = relationship(back_populates="service", cascade="all, delete-orphan")


class ServiceLink(Base):
    __tablename__ = "service_links"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    environment_id: Mapped[str] = mapped_column(ForeignKey("environments.id"), nullable=False)
    source_id: Mapped[str] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False)
    target_id: Mapped[str] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    source: Mapped[Service] = relationship(foreign_keys=[source_id])
    target: Mapped[Service] = relationship(foreign_keys=[target_id])


class ApiEndpoint(Base):
    __tablename__ = "api_endpoints"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    service_id: Mapped[str] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False)
    method: Mapped[str] = mapped_column(String, nullable=False)
    path: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    auth: Mapped[str] = mapped_column(String, default="")
    sample: Mapped[bool] = mapped_column(Boolean, default=False)
    service: Mapped[Service] = relationship(back_populates="endpoints")


class HealthDefinition(Base):
    __tablename__ = "health_definitions"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    service_id: Mapped[str] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    target: Mapped[str] = mapped_column(String, default="")
    service: Mapped[Service] = relationship(back_populates="checks")
    results: Mapped[list["HealthResult"]] = relationship(back_populates="definition", cascade="all, delete-orphan")


class HealthResult(Base):
    __tablename__ = "health_results"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    definition_id: Mapped[str] = mapped_column(ForeignKey("health_definitions.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer)
    response_ms: Mapped[int | None] = mapped_column(Integer)
    detail: Mapped[str] = mapped_column(Text, default="")
    checked_at: Mapped[str] = mapped_column(String, nullable=False)
    definition: Mapped[HealthDefinition] = relationship(back_populates="results")


class Deployment(Base):
    __tablename__ = "deployments"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    service_id: Mapped[str] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False)
    environment_id: Mapped[str] = mapped_column(ForeignKey("environments.id"), nullable=False)
    commit_sha: Mapped[str] = mapped_column(String, nullable=False)
    repository_id: Mapped[str | None] = mapped_column(ForeignKey("repositories.id"))
    deployed_at: Mapped[str | None] = mapped_column(String)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)

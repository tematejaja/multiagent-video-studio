"""State management for API endpoints (in-memory state plane simulation)."""

import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

from domain.common import JobStatus
from domain.project import Project, ProjectConfig
from timeline.commit_service import TimelineCommitService


class ProjectStore:
    """In-memory repository of projects and their timeline commit services."""

    _projects: dict[str, Project] = {}
    _services: dict[str, TimelineCommitService] = {}
    _storage_root: Path = Path(tempfile.gettempdir()) / "studio_api_media"

    @classmethod
    def setup(cls, storage_root: Path | None = None) -> None:
        """Configure storage root and clear existing projects."""
        if storage_root is not None:
            cls._storage_root = storage_root
        cls._storage_root.mkdir(parents=True, exist_ok=True)
        cls._projects.clear()
        cls._services.clear()

    @classmethod
    def create_project(cls, title: str, config: ProjectConfig | None = None) -> Project:
        """Create a new project and initialize its timeline."""
        cls._storage_root.mkdir(parents=True, exist_ok=True)
        project_id = str(uuid.uuid4())
        now_iso = datetime.now(UTC).isoformat()
        cfg = config or ProjectConfig()

        project = Project(
            project_id=project_id,
            title=title,
            status=JobStatus.PENDING,
            created_at=now_iso,
            updated_at=now_iso,
            config=cfg,
            active_timeline_version=1,
            asset_ids=[],
        )

        service = TimelineCommitService(storage_root=cls._storage_root)
        service.init_project_timeline(
            project_id=project_id,
            commit_message=f"Initialized timeline v1 for project '{title}'",
        )

        cls._projects[project_id] = project
        cls._services[project_id] = service
        return project

    @classmethod
    def get_project(cls, project_id: str) -> Project | None:
        """Retrieve a project by ID."""
        return cls._projects.get(project_id)

    @classmethod
    def get_service(cls, project_id: str) -> TimelineCommitService | None:
        """Retrieve the timeline commit service for a project."""
        return cls._services.get(project_id)

    @classmethod
    def update_project(cls, project: Project) -> None:
        """Update a project in the store."""
        project.updated_at = datetime.now(UTC).isoformat()
        cls._projects[project.project_id] = project

    @classmethod
    def list_projects(cls) -> list[Project]:
        """List all projects."""
        return list(cls._projects.values())

    @classmethod
    def clear(cls) -> None:
        """Clear all projects and services from memory."""
        cls._projects.clear()
        cls._services.clear()

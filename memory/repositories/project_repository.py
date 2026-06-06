from memory.models import Project, Session


class ProjectRepository:
    """Data access for project and session namespaces."""

    def get_or_create_project(self, name: str) -> Project:
        project, _ = Project.objects.get_or_create(name=name)
        return project

    def get_or_create_session(
        self,
        *,
        project: Project,
        session_id: str | None,
        user_id: str | None = None,
    ) -> Session | None:
        if not session_id:
            return None

        session, created = Session.objects.get_or_create(
            id=session_id,
            defaults={"project": project, "user_id": user_id},
        )
        if not created and user_id and session.user_id != user_id:
            session.user_id = user_id
            session.save(update_fields=["user_id", "updated_at"])
        return session

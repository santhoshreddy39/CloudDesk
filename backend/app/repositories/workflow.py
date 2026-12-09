from app.models.entities import (
    ApprovalRequest,
    Escalation,
    ResolutionAction,
    WorkflowEvent,
    WorkflowRun,
)
from app.repositories.base import BaseRepository
from sqlalchemy import select


class WorkflowRunRepository(BaseRepository[WorkflowRun]):
    model = WorkflowRun

    async def get_by_workflow_id(self, workflow_id: str) -> WorkflowRun | None:
        result = await self.session.scalars(
            select(WorkflowRun).where(WorkflowRun.workflow_id == workflow_id)
        )
        return result.first()

    async def get_latest_for_ticket(self, ticket_id: str) -> WorkflowRun | None:
        result = await self.session.scalars(
            select(WorkflowRun)
            .where(WorkflowRun.ticket_id == ticket_id)
            .order_by(WorkflowRun.started_at.desc(), WorkflowRun.id)
            .limit(1)
        )
        return result.first()


class WorkflowEventRepository(BaseRepository[WorkflowEvent]):
    model = WorkflowEvent

    async def list_for_workflow(
        self,
        workflow_id: str,
        *,
        offset: int = 0,
        limit: int = 500,
    ) -> list[WorkflowEvent]:
        self._validate_pagination(offset, limit)
        result = await self.session.scalars(
            select(WorkflowEvent)
            .where(WorkflowEvent.workflow_id == workflow_id)
            .order_by(WorkflowEvent.created_at, WorkflowEvent.id)
            .offset(offset)
            .limit(limit)
        )
        return list(result.all())


class ResolutionActionRepository(BaseRepository[ResolutionAction]):
    model = ResolutionAction

    async def list_for_ticket(self, ticket_id: str) -> list[ResolutionAction]:
        result = await self.session.scalars(
            select(ResolutionAction)
            .where(ResolutionAction.ticket_id == ticket_id)
            .order_by(ResolutionAction.created_at, ResolutionAction.id)
        )
        return list(result.all())


class ApprovalRequestRepository(BaseRepository[ApprovalRequest]):
    model = ApprovalRequest

    async def list_for_ticket(
        self,
        ticket_id: str,
        *,
        status: str | None = None,
    ) -> list[ApprovalRequest]:
        statement = select(ApprovalRequest).where(
            ApprovalRequest.ticket_id == ticket_id
        )
        if status is not None:
            statement = statement.where(ApprovalRequest.status == status)
        result = await self.session.scalars(
            statement.order_by(ApprovalRequest.created_at.desc(), ApprovalRequest.id)
        )
        return list(result.all())


class EscalationRepository(BaseRepository[Escalation]):
    model = Escalation

    async def list_for_ticket(self, ticket_id: str) -> list[Escalation]:
        result = await self.session.scalars(
            select(Escalation)
            .where(Escalation.ticket_id == ticket_id)
            .order_by(Escalation.created_at.desc(), Escalation.id)
        )
        return list(result.all())

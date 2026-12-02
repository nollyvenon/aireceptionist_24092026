import logging
from datetime import datetime, timedelta
from uuid import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models.models import Call, Appointment, Contact
from app.services.ai_service import AIService
from app.services.clock import utc_now
from app.services.provider_errors import ProviderNotConfiguredError

logger = logging.getLogger(__name__)


class CallService:
    def __init__(self, db: AsyncSession, tenant_id: UUID, ai_service: AIService | None = None):
        """ai_service is the workspace's own OpenAI client. Transcript analysis needs it, so a missing client is an error."""
        self.db = db
        self.tenant_id = tenant_id
        self.ai_service = ai_service

    def _ai(self) -> AIService:
        if self.ai_service is None:
            raise ProviderNotConfiguredError("OpenAI is not connected for this workspace. Add it under Settings > Providers.")
        return self.ai_service

    async def create_call(
        self,
        from_number: str,
        to_number: str,
        phone_number_id: UUID,
        call_sid: str = None
    ) -> Call:
        """Create a new call record"""
        call = Call(
            tenant_id=self.tenant_id,
            phone_number_id=phone_number_id,
            from_number=from_number,
            to_number=to_number,
            direction="inbound",
            status="incoming",
            call_sid=call_sid,
            started_at=utc_now()
        )
        self.db.add(call)
        await self.db.commit()
        await self.db.refresh(call)
        logger.info(f"Created call {call.id}")
        return call

    async def update_call(
        self,
        call_id: UUID,
        **kwargs
    ) -> Call:
        """Update call record"""
        result = await self.db.execute(
            select(Call).where(Call.id == call_id, Call.tenant_id == self.tenant_id)
        )
        call = result.scalar_one_or_none()

        if not call:
            raise ValueError("Call not found")

        for key, value in kwargs.items():
            if hasattr(call, key):
                setattr(call, key, value)

        await self.db.commit()
        await self.db.refresh(call)
        return call

    async def end_call(self, call_id: UUID, recording_url: str = None) -> Call:
        """End a call"""
        result = await self.db.execute(
            select(Call).where(Call.id == call_id, Call.tenant_id == self.tenant_id)
        )
        call = result.scalar_one_or_none()

        if not call:
            raise ValueError("Call not found")

        call.status = "completed"
        call.ended_at = utc_now()
        if call.started_at:
            call.duration_seconds = int((call.ended_at - call.started_at).total_seconds())
        if recording_url:
            call.recording_url = recording_url

        await self.db.commit()
        await self.db.refresh(call)
        logger.info(f"Ended call {call.id}")
        return call

    async def process_transcript(self, call_id: UUID, transcript: str) -> Call:
        """Process transcript for a call"""
        result = await self.db.execute(
            select(Call).where(Call.id == call_id, Call.tenant_id == self.tenant_id)
        )
        call = result.scalar_one_or_none()

        if not call:
            raise ValueError("Call not found")

        # Store transcript
        call.transcript = transcript

        # Extract intent
        intent_data = self._ai().extract_intent(transcript)
        call.intent = intent_data.get("intent")
        call.entities = intent_data.get("entities", {})

        # Detect sentiment
        sentiment_data = self._ai().detect_sentiment(transcript)
        call.sentiment = sentiment_data.get("sentiment")

        # Generate summary
        summary = self._ai().generate_call_summary(transcript)
        call.summary = summary

        await self.db.commit()
        await self.db.refresh(call)
        return call

    async def qualify_lead_from_call(self, call_id: UUID) -> Call:
        """Qualify lead based on call"""
        result = await self.db.execute(
            select(Call).where(Call.id == call_id, Call.tenant_id == self.tenant_id)
        )
        call = result.scalar_one_or_none()

        if not call or not call.transcript:
            raise ValueError("Call or transcript not found")

        # Qualify lead
        qualification = self._ai().qualify_lead(call.transcript)
        call.lead_score = qualification.get("lead_score", 0)
        call.call_outcome = qualification.get("qualification_status")

        await self.db.commit()
        await self.db.refresh(call)
        return call

    async def link_to_contact(self, call_id: UUID, contact_id: UUID) -> Call:
        """Link call to contact"""
        result = await self.db.execute(
            select(Call).where(Call.id == call_id, Call.tenant_id == self.tenant_id)
        )
        call = result.scalar_one_or_none()

        if not call:
            raise ValueError("Call not found")

        # Verify contact exists
        contact_result = await self.db.execute(
            select(Contact).where(Contact.id == contact_id, Contact.tenant_id == self.tenant_id)
        )
        if not contact_result.scalar_one_or_none():
            raise ValueError("Contact not found")

        call.contact_id = contact_id
        await self.db.commit()
        await self.db.refresh(call)
        return call

    async def create_appointment_from_call(
        self,
        call_id: UUID,
        appointment_time: datetime,
        contact_id: UUID
    ) -> Appointment:
        """Create appointment from call"""
        result = await self.db.execute(
            select(Call).where(Call.id == call_id, Call.tenant_id == self.tenant_id)
        )
        call = result.scalar_one_or_none()

        if not call:
            raise ValueError("Call not found")

        # Create appointment
        appointment = Appointment(
            tenant_id=self.tenant_id,
            contact_id=contact_id,
            title="Appointment from Call",
            start_time=appointment_time,
            end_time=appointment_time + timedelta(hours=1),  # 1 hour default, in the same wall-clock time
            status="scheduled"
        )

        self.db.add(appointment)
        call.appointment_scheduled = True
        await self.db.commit()
        await self.db.refresh(appointment)
        logger.info(f"Created appointment {appointment.id} from call {call.id}")
        return appointment

    async def get_call_analytics(self, days: int = 30) -> dict:
        """Get call analytics"""
        from sqlalchemy import func

        start_date = utc_now() - timedelta(days=days)

        result = await self.db.execute(
            select(func.count(Call.id)).where(
                Call.tenant_id == self.tenant_id,
                Call.started_at >= start_date
            )
        )
        total_calls = result.scalar() or 0

        result = await self.db.execute(
            select(func.count(Call.id)).where(
                Call.tenant_id == self.tenant_id,
                Call.status == "completed",
                Call.started_at >= start_date
            )
        )
        completed_calls = result.scalar() or 0

        result = await self.db.execute(
            select(func.avg(Call.duration_seconds)).where(
                Call.tenant_id == self.tenant_id,
                Call.started_at >= start_date
            )
        )
        avg_duration = result.scalar() or 0

        return {
            "total_calls": total_calls,
            "completed_calls": completed_calls,
            "missed_calls": total_calls - completed_calls,
            "answer_rate": (completed_calls / total_calls * 100) if total_calls > 0 else 0,
            "average_duration": int(avg_duration),
        }

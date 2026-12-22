"""Analytics service for business metrics and reporting"""

from sqlalchemy import case, func
from sqlalchemy.orm import Session
from uuid import UUID
from typing import Any, Dict, List
from datetime import datetime, timedelta

from app.models.appointment import Appointment
from app.models.customer import Customer
from app.models.payment import Payment, PaymentStatus
from app.models.activity import Activity
from app.models.user import User
from app.models.ai_conversation import AIConversation, ConversationMessage
from app.models.appointment import AppointmentStatus

class AnalyticsService:
    @staticmethod
    def get_dashboard_metrics(
        db: Session,
        organization_id: UUID,
        days: int = 30
    ) -> Dict[str, Any]:
        """Get dashboard metrics"""
        start_date = datetime.utcnow() - timedelta(days=days)

        # Count metrics
        total_customers = db.query(Customer).filter(
            Customer.organization_id == organization_id
        ).count()

        recent_appointments = db.query(Appointment).filter(
            Appointment.organization_id == organization_id,
            Appointment.created_at >= start_date
        ).count()

        total_revenue = db.query(Payment).filter(
            Payment.organization_id == organization_id,
            Payment.status == "completed",
            Payment.created_at >= start_date
        ).with_entities(func.sum(Payment.amount_cents)).scalar() or 0

        return {
            "total_customers": total_customers,
            "recent_appointments": recent_appointments,
            "total_revenue": total_revenue / 100,  # Convert cents to dollars
            "period_days": days,
            "timestamp": datetime.utcnow().isoformat()
        }

    @staticmethod
    def get_revenue_analytics(
        db: Session,
        organization_id: UUID,
        days: int = 30
    ) -> Dict[str, Any]:
        """Get revenue analytics"""
        start_date = datetime.utcnow() - timedelta(days=days)

        payments = db.query(Payment).filter(
            Payment.organization_id == organization_id,
            Payment.status == "completed",
            Payment.created_at >= start_date
        ).all()

        total_revenue = sum(p.amount_cents for p in payments) / 100
        payment_count = len(payments)
        avg_payment = total_revenue / payment_count if payment_count > 0 else 0

        return {
            "total_revenue": total_revenue,
            "payment_count": payment_count,
            "average_payment": avg_payment,
            "period_days": days
        }

    @staticmethod
    def get_appointment_analytics(
        db: Session,
        organization_id: UUID,
        days: int = 30
    ) -> Dict[str, Any]:
        """Get appointment analytics"""
        start_date = datetime.utcnow() - timedelta(days=days)

        appointments = db.query(Appointment).filter(
            Appointment.organization_id == organization_id,
            Appointment.created_at >= start_date
        ).all()

        confirmed = len([a for a in appointments if a.status == "confirmed"])
        pending = len([a for a in appointments if a.status == "pending"])
        cancelled = len([a for a in appointments if a.status == "cancelled"])

        return {
            "total_appointments": len(appointments),
            "confirmed": confirmed,
            "pending": pending,
            "cancelled": cancelled,
            "period_days": days
        }

    @staticmethod
    def get_customer_analytics(
        db: Session,
        organization_id: UUID,
        days: int = 30
    ) -> Dict[str, Any]:
        """Get customer analytics"""
        start_date = datetime.utcnow() - timedelta(days=days)

        new_customers = db.query(Customer).filter(
            Customer.organization_id == organization_id,
            Customer.created_at >= start_date
        ).count()

        total_customers = db.query(Customer).filter(
            Customer.organization_id == organization_id
        ).count()

        return {
            "new_customers": new_customers,
            "total_customers": total_customers,
            "period_days": days
        }

    @staticmethod
    def get_conversion_funnel(
        db: Session,
        organization_id: UUID
    ) -> Dict[str, Any]:
        """Get conversion funnel data"""
        total_customers = db.query(Customer).filter(
            Customer.organization_id == organization_id
        ).count()

        booked_customers = db.query(Customer).filter(
            Customer.organization_id == organization_id
        ).join(Appointment).distinct().count()

        paid_customers = db.query(Customer).filter(
            Customer.organization_id == organization_id
        ).join(Payment).distinct().count()

        return {
            "total_leads": total_customers,
            "booked": booked_customers,
            "paid": paid_customers,
            "booking_rate": (booked_customers / total_customers * 100) if total_customers > 0 else 0,
            "payment_rate": (paid_customers / booked_customers * 100) if booked_customers > 0 else 0
        }

    @staticmethod
    def get_forecast(
        db: Session,
        organization_id: UUID,
        days: int = 30
    ) -> Dict[str, Any]:
        """Get revenue forecast"""
        # Simple forecast based on historical average
        start_date = datetime.utcnow() - timedelta(days=days * 2)

        historical_payments = db.query(Payment).filter(
            Payment.organization_id == organization_id,
            Payment.status == "completed",
            Payment.created_at >= start_date
        ).all()

        daily_average = (
            (sum(p.amount_cents for p in historical_payments) / 100) / (days * 2)
            if historical_payments else 0
        )
        forecasted_revenue = daily_average * days

        return {
            "forecasted_revenue": forecasted_revenue,
            "daily_average": daily_average,
            "period_days": days
        }

    @staticmethod
    def export_report(
        db: Session,
        organization_id: UUID,
        report_type: str = "summary",
        days: int = 30
    ) -> Dict[str, Any]:
        """Export report data"""
        dashboard = AnalyticsService.get_dashboard_metrics(db, organization_id, days)
        revenue = AnalyticsService.get_revenue_analytics(db, organization_id, days)
        appointments = AnalyticsService.get_appointment_analytics(db, organization_id, days)
        customers = AnalyticsService.get_customer_analytics(db, organization_id, days)

        return {
            "report_type": report_type,
            "generated_at": datetime.utcnow().isoformat(),
            "period_days": days,
            "dashboard": dashboard,
            "revenue": revenue,
            "appointments": appointments,
            "customers": customers
        }

    @staticmethod
    def get_top_customers(db: Session, organization_id: UUID, days: int = 30, limit: int = 10) -> List[Dict[str, Any]]:
        """Customers ranked by succeeded payment total within the window"""
        since = datetime.utcnow() - timedelta(days=days)
        rows = db.query(
            Customer.id,
            Customer.first_name,
            Customer.last_name,
            Customer.email,
            func.sum(Payment.amount_cents).label("total_cents"),
            func.count(Payment.id).label("payment_count"),
        ).join(Payment, Payment.customer_id == Customer.id).filter(
            Payment.organization_id == organization_id,
            Payment.status == PaymentStatus.SUCCEEDED,
            Payment.created_at >= since,
        ).group_by(
            Customer.id, Customer.first_name, Customer.last_name, Customer.email
        ).order_by(func.sum(Payment.amount_cents).desc()).limit(limit).all()
        return [
            {
                "customer_id": str(r.id),
                "name": f"{r.first_name} {r.last_name}".strip(),
                "email": r.email,
                "total_cents": int(r.total_cents or 0),
                "payment_count": int(r.payment_count or 0),
            }
            for r in rows
        ]

    @staticmethod
    def get_staff_utilization(db: Session, organization_id: UUID, days: int = 30) -> List[Dict[str, Any]]:
        """Appointments assigned to each staff member within the window, with how many completed"""
        since = datetime.utcnow() - timedelta(days=days)
        rows = db.query(
            User.id,
            User.first_name,
            User.last_name,
            func.count(Appointment.id).label("appointments"),
            func.sum(
                case((Appointment.status == AppointmentStatus.COMPLETED, 1), else_=0)
            ).label("completed"),
        ).join(Appointment, Appointment.assigned_to_id == User.id).filter(
            Appointment.organization_id == organization_id,
            Appointment.created_at >= since,
        ).group_by(User.id, User.first_name, User.last_name).order_by(
            func.count(Appointment.id).desc()
        ).all()
        return [
            {
                "user_id": str(r.id),
                "name": f"{r.first_name} {r.last_name}".strip(),
                "appointments": int(r.appointments or 0),
                "completed": int(r.completed or 0),
            }
            for r in rows
        ]

    REPORT_METRICS = ("revenue", "appointments", "customers", "activities")

    @staticmethod
    def create_custom_report(db: Session, organization_id: UUID, metrics: List[str], days: int = 30) -> Dict[str, Any]:
        """Compute the requested metrics for the window. Unknown metric names raise ValueError."""
        unknown = [m for m in metrics if m not in AnalyticsService.REPORT_METRICS]
        if unknown:
            raise ValueError(f"Unknown metrics: {', '.join(unknown)}")
        since = datetime.utcnow() - timedelta(days=days)
        result: Dict[str, Any] = {"days": days, "metrics": {}}
        for metric in dict.fromkeys(metrics):
            if metric == "revenue":
                value = db.query(func.coalesce(func.sum(Payment.amount_cents), 0)).filter(
                    Payment.organization_id == organization_id,
                    Payment.status == PaymentStatus.SUCCEEDED,
                    Payment.created_at >= since,
                ).scalar()
            elif metric == "appointments":
                value = db.query(Appointment).filter(
                    Appointment.organization_id == organization_id,
                    Appointment.created_at >= since,
                ).count()
            elif metric == "customers":
                value = db.query(Customer).filter(
                    Customer.organization_id == organization_id,
                    Customer.created_at >= since,
                ).count()
            else:
                value = db.query(Activity).filter(
                    Activity.organization_id == organization_id,
                    Activity.created_at >= since,
                ).count()
            result["metrics"][metric] = int(value or 0)
        return result

    @staticmethod
    def get_ai_performance(db: Session, organization_id: UUID, days: int = 30) -> Dict[str, Any]:
        """AI receptionist conversation outcomes within the window"""
        since = datetime.utcnow() - timedelta(days=days)
        conversations = db.query(AIConversation).filter(
            AIConversation.organization_id == organization_id,
            AIConversation.started_at >= since,
        ).all()
        total = len(conversations)
        ids = [c.id for c in conversations]
        message_count = 0
        if ids:
            message_count = db.query(func.count(ConversationMessage.id)).filter(
                ConversationMessage.conversation_id.in_(ids)
            ).scalar() or 0
        transferred = sum(1 for c in conversations if (c.extra_data or {}).get("handoff"))
        completed = sum(1 for c in conversations if c.status.value == "completed")
        return {
            "days": days,
            "conversations": total,
            "completed": completed,
            "transferred_to_human": transferred,
            "transfer_rate": round(transferred / total, 4) if total else 0.0,
            "average_messages_per_conversation": round(message_count / total, 2) if total else 0.0,
        }

    @staticmethod
    def get_activity_logs(db: Session, organization_id: UUID, days: int = 30) -> Dict[str, Any]:
        """Activity counts by type within the window"""
        since = datetime.utcnow() - timedelta(days=days)
        rows = db.query(Activity.activity_type, func.count(Activity.id)).filter(
            Activity.organization_id == organization_id,
            Activity.created_at >= since,
        ).group_by(Activity.activity_type).all()
        by_type = {(t.value if hasattr(t, "value") else str(t)): int(c) for t, c in rows}
        return {"days": days, "total": sum(by_type.values()), "by_type": by_type}

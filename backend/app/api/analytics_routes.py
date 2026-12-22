"""Analytics and reporting routes"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from app.services.analytics_service import AnalyticsService
from app.middleware.auth import get_current_user

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])

# Reporting windows accepted by the revenue endpoint, expressed in days
PERIOD_DAYS = {"week": 7, "month": 30, "quarter": 90, "year": 365}


def _period_days(period: str) -> int:
    try:
        return PERIOD_DAYS[period]
    except KeyError as exc:
        allowed = ", ".join(PERIOD_DAYS)
        raise HTTPException(status_code=422, detail=f"period must be one of: {allowed}") from exc


# Dashboard metrics
@router.get("/dashboard")
async def get_dashboard_metrics(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get dashboard overview metrics"""
    try:
        return AnalyticsService.get_dashboard_metrics(db, current_user.organization_id)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# Revenue analytics
@router.get("/revenue")
async def get_revenue_analytics(
    period: str = "month",
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get revenue metrics for the selected period"""
    days = _period_days(period)
    try:
        return AnalyticsService.get_revenue_analytics(db, current_user.organization_id, days)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# Appointment analytics
@router.get("/appointments")
async def get_appointment_analytics(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get appointment statistics"""
    try:
        return AnalyticsService.get_appointment_analytics(db, current_user.organization_id)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# Customer analytics
@router.get("/customers")
async def get_customer_analytics(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get customer insights"""
    try:
        return AnalyticsService.get_customer_analytics(db, current_user.organization_id)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# Top customers
@router.get("/top-customers")
async def get_top_customers(
    days: int = 30,
    limit: int = 10,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Customers ranked by succeeded payments in the window"""
    if days < 1 or days > 365 or limit < 1 or limit > 100:
        raise HTTPException(status_code=422, detail="days must be 1-365 and limit 1-100")
    try:
        return AnalyticsService.get_top_customers(db, current_user.organization_id, days, limit)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# Staff utilization
@router.get("/staff-utilization")
async def get_staff_utilization(
    days: int = 30,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Appointments assigned to each staff member in the window"""
    if days < 1 or days > 365:
        raise HTTPException(status_code=422, detail="days must be between 1 and 365")
    try:
        return AnalyticsService.get_staff_utilization(db, current_user.organization_id, days)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# Conversion funnel
@router.get("/funnel")
async def get_conversion_funnel(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get conversion funnel metrics"""
    try:
        return AnalyticsService.get_conversion_funnel(db, current_user.organization_id)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# Forecasting: the service projects from the trailing history window, so months maps to days
@router.get("/forecast/{months}")
async def get_forecast(
    months: int = 3,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Forecast future metrics"""
    if months < 1 or months > 12:
        raise HTTPException(status_code=422, detail="months must be between 1 and 12")
    try:
        return AnalyticsService.get_forecast(db, current_user.organization_id, months * 30)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# Export report
@router.post("/export")
async def export_report(
    report_config: dict,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Build an analytics report and return its data"""
    days = report_config.get("days", 30)
    if not isinstance(days, int) or days < 1 or days > 365:
        raise HTTPException(status_code=422, detail="days must be an integer between 1 and 365")
    try:
        return AnalyticsService.export_report(
            db,
            current_user.organization_id,
            report_type=report_config.get("report_type", "summary"),
            days=days,
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# Custom report
@router.post("/custom")
async def create_custom_report(
    report_data: dict,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Compute the requested metrics for a window. Metrics: revenue, appointments, customers, activities."""
    metrics = report_data.get("metrics")
    if "period" in report_data:
        days = _period_days(report_data["period"])
    else:
        days = report_data.get("days", 30)
    if not isinstance(metrics, list) or not metrics or not all(isinstance(m, str) for m in metrics):
        raise HTTPException(status_code=422, detail="metrics must be a non-empty list of metric names")
    if not isinstance(days, int) or isinstance(days, bool) or days < 1 or days > 365:
        raise HTTPException(status_code=422, detail="days must be an integer between 1 and 365")
    try:
        return AnalyticsService.create_custom_report(db, current_user.organization_id, metrics, days)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

@router.get("/ai-performance")
async def get_ai_performance(
    days: int = 30,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get AI receptionist performance metrics"""
    if days < 1 or days > 365:
        raise HTTPException(status_code=422, detail="days must be between 1 and 365")
    try:
        return AnalyticsService.get_ai_performance(db, current_user.organization_id, days)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/activity-logs")
async def get_activity_logs(
    days: int = 30,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Activity counts by type in the window"""
    if days < 1 or days > 365:
        raise HTTPException(status_code=422, detail="days must be between 1 and 365")
    try:
        return AnalyticsService.get_activity_logs(db, current_user.organization_id, days)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

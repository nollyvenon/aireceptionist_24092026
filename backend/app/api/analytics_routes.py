"""Analytics and reporting routes"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from app.services.analytics_service import AnalyticsService
from app.middleware.auth import get_current_user

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])
# Instance kept for the routes whose service methods are not implemented yet
analytics_service = AnalyticsService()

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
    limit: int = 10,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get top customers by revenue"""
    try:
        customers = await analytics_service.get_top_customers(
            organization_id=current_user.organization_id,
            limit=limit,
            db=db
        )
        return customers
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# Staff utilization
@router.get("/staff-utilization")
async def get_staff_utilization(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get staff utilization rates"""
    try:
        utilization = await analytics_service.get_staff_utilization(
            organization_id=current_user.organization_id,
            db=db
        )
        return utilization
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
    """Create custom analytics report"""
    try:
        report = await analytics_service.create_custom_report(
            organization_id=current_user.organization_id,
            name=report_data.get("name"),
            metrics=report_data.get("metrics"),
            dimensions=report_data.get("dimensions"),
            filters=report_data.get("filters"),
            db=db
        )
        return report
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# AI performance
@router.get("/ai-performance")
async def get_ai_performance(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get AI receptionist performance metrics"""
    try:
        performance = await analytics_service.get_ai_performance(
            organization_id=current_user.organization_id,
            db=db
        )
        return performance
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

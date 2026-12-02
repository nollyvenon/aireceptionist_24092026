from fastapi import APIRouter
from app.api.v1.auth import router as auth_router
from app.api.v1.calls import router as calls_router
from app.api.v1.contacts import router as contacts_router
from app.api.v1.appointments import router as appointments_router
from app.api.v1.agents import router as agents_router
from app.api.v1.phone_numbers import router as phone_numbers_router
from app.api.v1.knowledge_base import router as knowledge_base_router
from app.api.v1.analytics import router as analytics_router
from app.api.v1.billing import router as billing_router
from app.api.v1.providers import router as providers_router
from app.api.v1.receptionist import router as receptionist_router
from app.api.v1.consents import router as consents_router
from app.api.v1.telephony import router as telephony_router
from app.api.v1.account import router as account_router
from app.api.v1.users import router as users_router

router = APIRouter(prefix="/api/v1")

router.include_router(auth_router)
router.include_router(account_router)
router.include_router(users_router)
router.include_router(calls_router)
router.include_router(contacts_router)
router.include_router(appointments_router)
router.include_router(agents_router)
router.include_router(phone_numbers_router)
router.include_router(knowledge_base_router)
router.include_router(analytics_router)
router.include_router(billing_router)
router.include_router(providers_router)
router.include_router(receptionist_router)
router.include_router(consents_router)
router.include_router(telephony_router)

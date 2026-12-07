from fastapi import APIRouter
from app.api.v1.auth import router as auth_router
from app.api.v1.calls import router as calls_router
from app.api.v1.contacts import router as contacts_router
from app.api.v1.contact_tools import router as contact_tools_router
from app.api.v1.companies import router as companies_router
from app.api.v1.leads import router as leads_router
from app.api.v1.pipelines import router as pipelines_router
from app.api.v1.deals import router as deals_router
from app.api.v1.tasks import router as tasks_router
from app.api.v1.activities import router as activities_router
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
from app.api.v1.workspace import router as workspace_router
from app.api.v1.conversations import router as conversations_router
from app.api.v1.campaigns import router as campaigns_router
from app.api.v1.messaging_webhooks import router as messaging_webhooks_router
from app.api.v1.messaging_email import router as messaging_email_router
from app.api.v1.message_templates import router as message_templates_router
from app.api.v1.integrations import router as integrations_router
from app.api.v1.platform_admin import router as platform_admin_router
from app.api.v1.features import router as features_router
from app.api.v1.automations import router as automations_router
from app.api.v1.copilot import router as copilot_router
from app.api.v1.devices import router as devices_router

router = APIRouter(prefix="/api/v1")

router.include_router(auth_router)
router.include_router(account_router)
router.include_router(users_router)
router.include_router(workspace_router)
router.include_router(calls_router)
# contact_tools must be registered before contacts: its literal paths (/import, /export.csv, /duplicates) must not match /{contact_id}.
router.include_router(contact_tools_router)
router.include_router(contacts_router)
router.include_router(companies_router)
router.include_router(leads_router)
router.include_router(pipelines_router)
router.include_router(deals_router)
router.include_router(tasks_router)
router.include_router(activities_router)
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
router.include_router(conversations_router)
router.include_router(campaigns_router)
router.include_router(messaging_webhooks_router)
router.include_router(messaging_email_router)
router.include_router(message_templates_router)
router.include_router(integrations_router)
router.include_router(platform_admin_router)
router.include_router(features_router)
router.include_router(automations_router)
router.include_router(copilot_router)
router.include_router(devices_router)

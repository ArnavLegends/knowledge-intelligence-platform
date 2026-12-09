"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1.agents import router as agents_router
from app.api.v1.analytics import router as analytics_router
from app.api.v1.capabilities import router as capabilities_router
from app.api.v1.conversations import router as conversations_router
from app.api.v1.documents import router as documents_router
from app.api.v1.endpoints.rag import router as rag_router
from app.api.v1.endpoints.retrieval import router as retrieval_router
from app.api.v1.feedback import router as feedback_router
from app.api.v1.ingestion import router as ingestion_router
from app.api.v1.llm import router as llm_router
from app.api.v1.workspaces import router as workspaces_router

api_v1_router = APIRouter()

api_v1_router.include_router(workspaces_router)
api_v1_router.include_router(llm_router)
api_v1_router.include_router(documents_router)
api_v1_router.include_router(ingestion_router)
api_v1_router.include_router(retrieval_router, prefix="/retrieval", tags=["retrieval"])
api_v1_router.include_router(rag_router, prefix="/rag", tags=["rag"])
api_v1_router.include_router(agents_router)
api_v1_router.include_router(analytics_router)
api_v1_router.include_router(capabilities_router)
api_v1_router.include_router(conversations_router)
api_v1_router.include_router(feedback_router)

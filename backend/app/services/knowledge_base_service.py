import logging
from typing import List, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from uuid import UUID
import json

from app.models.models import KnowledgeBaseDoc
from app.services.ai_service import AIService

logger = logging.getLogger(__name__)

ai_service = AIService()


class KnowledgeBaseService:
    def __init__(self, db: AsyncSession, tenant_id: UUID):
        self.db = db
        self.tenant_id = tenant_id

    async def add_document(
        self,
        title: str,
        content: str,
        document_type: str,
        source_url: str = None,
        ai_agent_id: UUID = None,
        tags: List[str] = None
    ) -> KnowledgeBaseDoc:
        """Add document to knowledge base"""
        try:
            # Create embeddings for content
            embedding = ai_service.create_embeddings(content)

            # Chunk content (simple chunking for now)
            chunks = self._chunk_text(content)
            chunk_embeddings = ai_service.create_embeddings_batch(chunks)

            doc = KnowledgeBaseDoc(
                tenant_id=self.tenant_id,
                ai_agent_id=ai_agent_id,
                title=title,
                content=content,
                source_url=source_url,
                document_type=document_type,
                tags=tags or [],
                chunks={
                    "texts": chunks,
                    "count": len(chunks)
                },
                embeddings={
                    "document": embedding,
                    "chunks": chunk_embeddings,
                },
                is_indexed=True,
            )

            self.db.add(doc)
            await self.db.commit()
            await self.db.refresh(doc)

            logger.info(f"Added KB document: {doc.id}")
            return doc

        except Exception as e:
            logger.error(f"Error adding KB document: {e}")
            await self.db.rollback()
            raise

    async def search(self, query: str, top_k: int = 3) -> List[dict]:
        """Search knowledge base using semantic similarity"""
        try:
            # Get query embedding
            query_embedding = ai_service.create_embeddings(query)

            # Fetch all documents for this tenant
            result = await self.db.execute(
                select(KnowledgeBaseDoc).where(
                    KnowledgeBaseDoc.tenant_id == self.tenant_id,
                    KnowledgeBaseDoc.is_indexed == True
                )
            )
            docs = result.scalars().all()

            if not docs:
                return []

            # Calculate similarity scores (simplified cosine similarity)
            results = []
            for doc in docs:
                if not doc.embeddings or "document" not in doc.embeddings:
                    continue

                doc_embedding = doc.embeddings["document"]
                similarity = self._cosine_similarity(query_embedding, doc_embedding)

                results.append({
                    "doc_id": doc.id,
                    "title": doc.title,
                    "content": doc.content,
                    "source_url": doc.source_url,
                    "document_type": doc.document_type,
                    "similarity": similarity,
                    "tags": doc.tags,
                })

            # Sort by similarity and return top_k
            results.sort(key=lambda x: x["similarity"], reverse=True)
            return results[:top_k]

        except Exception as e:
            logger.error(f"Error searching KB: {e}")
            return []

    async def get_context_for_prompt(self, query: str, context_count: int = 3) -> str:
        """Get context from KB for AI prompt"""
        try:
            search_results = await self.search(query, top_k=context_count)

            if not search_results:
                return ""

            context_parts = []
            for result in search_results:
                context_parts.append(f"Document: {result['title']}\n{result['content']}")

            return "\n---\n".join(context_parts)

        except Exception as e:
            logger.error(f"Error getting KB context: {e}")
            return ""

    async def update_document(
        self,
        doc_id: UUID,
        title: str = None,
        content: str = None,
        **kwargs
    ) -> KnowledgeBaseDoc:
        """Update KB document"""
        try:
            result = await self.db.execute(
                select(KnowledgeBaseDoc).where(
                    KnowledgeBaseDoc.id == doc_id,
                    KnowledgeBaseDoc.tenant_id == self.tenant_id
                )
            )
            doc = result.scalar_one_or_none()

            if not doc:
                raise ValueError("Document not found")

            if title:
                doc.title = title
            if content:
                doc.content = content
                # Re-embed content
                embedding = ai_service.create_embeddings(content)
                chunks = self._chunk_text(content)
                chunk_embeddings = ai_service.create_embeddings_batch(chunks)
                doc.embeddings = {
                    "document": embedding,
                    "chunks": chunk_embeddings,
                }
                doc.chunks = {
                    "texts": chunks,
                    "count": len(chunks)
                }

            for key, value in kwargs.items():
                if hasattr(doc, key):
                    setattr(doc, key, value)

            await self.db.commit()
            await self.db.refresh(doc)
            return doc

        except Exception as e:
            logger.error(f"Error updating KB document: {e}")
            await self.db.rollback()
            raise

    async def delete_document(self, doc_id: UUID) -> bool:
        """Delete KB document"""
        try:
            result = await self.db.execute(
                select(KnowledgeBaseDoc).where(
                    KnowledgeBaseDoc.id == doc_id,
                    KnowledgeBaseDoc.tenant_id == self.tenant_id
                )
            )
            doc = result.scalar_one_or_none()

            if not doc:
                return False

            await self.db.delete(doc)
            await self.db.commit()
            return True

        except Exception as e:
            logger.error(f"Error deleting KB document: {e}")
            await self.db.rollback()
            return False

    def _chunk_text(self, text: str, chunk_size: int = 500, overlap: int = 100) -> List[str]:
        """Split text into overlapping chunks"""
        chunks = []
        start = 0

        while start < len(text):
            end = start + chunk_size
            chunks.append(text[start:end])
            start = end - overlap

        return [c for c in chunks if c.strip()]

    def _cosine_similarity(self, vec1: List[float], vec2: List[float]) -> float:
        """Calculate cosine similarity between two vectors"""
        if len(vec1) != len(vec2):
            return 0.0

        dot_product = sum(a * b for a, b in zip(vec1, vec2))
        magnitude1 = sum(a * a for a in vec1) ** 0.5
        magnitude2 = sum(b * b for b in vec2) ** 0.5

        if magnitude1 == 0 or magnitude2 == 0:
            return 0.0

        return dot_product / (magnitude1 * magnitude2)

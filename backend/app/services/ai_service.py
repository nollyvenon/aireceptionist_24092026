from openai import OpenAI
from app.config import settings
from app.services.provider_errors import ProviderNotConfiguredError
import logging
from typing import Optional, List

logger = logging.getLogger(__name__)


class AIService:
    def __init__(self, api_key: Optional[str] = None, client: Optional[OpenAI] = None):
        """Run on the workspace's own OpenAI key. Calls refuse to run without one."""
        self.model = settings.OPENAI_MODEL
        self.embedding_model = settings.OPENAI_EMBEDDING_MODEL
        if client is not None:
            self.client = client
        else:
            self.client = OpenAI(api_key=api_key) if api_key else None

    def _require_client(self) -> OpenAI:
        # Checked before each call's try block, so a missing key is never masked by a fallback.
        if self.client is None:
            raise ProviderNotConfiguredError(
                "OpenAI is not connected. Add its API key under Settings > Providers."
            )
        return self.client

    def generate_response(
        self,
        messages: List[dict],
        system_prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 2000
    ) -> str:
        """Generate AI response using OpenAI GPT"""
        client = self._require_client()
        try:
            response = client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    *messages
                ],
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return response.choices[0].message.content
        except Exception as e:
            logger.error(f"Error generating response: {e}")
            raise

    def transcribe_audio(self, audio_file_path: str) -> dict:
        """Transcribe audio using Whisper API"""
        client = self._require_client()
        try:
            with open(audio_file_path, "rb") as audio_file:
                transcript = client.audio.transcriptions.create(
                    model="whisper-1",
                    file=audio_file,
                    language="en"
                )
            return {
                "text": transcript.text,
                "language": "en",
            }
        except Exception as e:
            logger.error(f"Error transcribing audio: {e}")
            raise

    def create_embeddings(self, text: str) -> List[float]:
        """Create embeddings for text"""
        client = self._require_client()
        try:
            response = client.embeddings.create(
                model=self.embedding_model,
                input=text,
            )
            return response.data[0].embedding
        except Exception as e:
            logger.error(f"Error creating embeddings: {e}")
            raise

    def create_embeddings_batch(self, texts: List[str]) -> List[List[float]]:
        """Create embeddings for multiple texts"""
        client = self._require_client()
        try:
            response = client.embeddings.create(
                model=self.embedding_model,
                input=texts,
            )
            embeddings = [item.embedding for item in response.data]
            return embeddings
        except Exception as e:
            logger.error(f"Error creating batch embeddings: {e}")
            raise

    def extract_intent(self, text: str) -> dict:
        """Extract intent from user message"""
        client = self._require_client()
        try:
            prompt = f"""Analyze the following customer message and extract:
1. Intent (book_appointment, ask_question, complaint, etc.)
2. Entities (names, numbers, dates, etc.)
3. Sentiment (positive, neutral, negative)

Message: {text}

Respond in JSON format."""

            response = client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
                max_tokens=500,
            )

            import json
            return json.loads(response.choices[0].message.content)
        except Exception as e:
            logger.error(f"Error extracting intent: {e}")
            return {"intent": "unknown", "entities": {}, "sentiment": "neutral"}

    def generate_call_summary(self, transcript: str) -> str:
        """Generate summary of call transcript"""
        client = self._require_client()
        try:
            prompt = f"""Summarize the following call transcript in 2-3 sentences:

Transcript:
{transcript}

Summary:"""

            response = client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.5,
                max_tokens=200,
            )
            return response.choices[0].message.content
        except Exception as e:
            logger.error(f"Error generating summary: {e}")
            return ""

    def detect_sentiment(self, text: str) -> dict:
        """Detect sentiment of text"""
        client = self._require_client()
        try:
            prompt = f"""Analyze the sentiment of this text and provide:
1. Sentiment (positive, negative, neutral)
2. Confidence score (0-1)
3. Reasoning

Text: {text}"""

            response = client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                max_tokens=200,
            )

            import json
            return json.loads(response.choices[0].message.content)
        except Exception as e:
            logger.error(f"Error detecting sentiment: {e}")
            return {"sentiment": "neutral", "confidence": 0.0}

    def qualify_lead(self, conversation: str, scoring_criteria: Optional[dict] = None) -> dict:
        """Score and qualify a lead based on conversation"""
        client = self._require_client()
        try:
            criteria_text = ""
            if scoring_criteria:
                criteria_text = f"Use these scoring criteria: {scoring_criteria}"

            prompt = f"""Based on the following conversation, provide lead qualification:
1. Lead Score (0-100)
2. Qualification Status (qualified, unqualified, maybe)
3. Recommended Next Action
4. Key Insights

Conversation:
{conversation}

{criteria_text}"""

            response = client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.4,
                max_tokens=400,
            )

            import json
            return json.loads(response.choices[0].message.content)
        except Exception as e:
            logger.error(f"Error qualifying lead: {e}")
            return {
                "lead_score": 0,
                "qualification_status": "maybe",
                "next_action": "review_manually"
            }

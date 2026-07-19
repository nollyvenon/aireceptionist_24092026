import httpx
from app.config import settings
import logging
import asyncio
from pathlib import Path

logger = logging.getLogger(__name__)


class TTSService:
    def __init__(self):
        self.api_key = settings.ELEVENLABS_API_KEY
        self.base_url = "https://api.elevenlabs.io/v1"
        self.headers = {
            "xi-api-key": self.api_key,
        }

    async def synthesize(
        self,
        text: str,
        voice_id: str = settings.ELEVENLABS_VOICE_ID,
        output_path: str = None
    ) -> str:
        """Synthesize text to speech"""
        try:
            if not text:
                return None

            async with httpx.AsyncClient() as client:
                response = await client.post(
                    f"{self.base_url}/text-to-speech/{voice_id}",
                    headers=self.headers,
                    json={
                        "text": text,
                        "model_id": "eleven_monolingual_v1",
                        "voice_settings": {
                            "stability": 0.5,
                            "similarity_boost": 0.75,
                        }
                    }
                )

                if response.status_code != 200:
                    logger.error(f"TTS error: {response.text}")
                    raise Exception(f"TTS failed with status {response.status_code}")

                audio_data = response.content

                if output_path:
                    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
                    with open(output_path, "wb") as f:
                        f.write(audio_data)
                    return output_path

                return audio_data

        except Exception as e:
            logger.error(f"Error synthesizing speech: {e}")
            raise

    async def get_voices(self) -> list:
        """Get available voices"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{self.base_url}/voices",
                    headers=self.headers
                )
                return response.json()["voices"]
        except Exception as e:
            logger.error(f"Error getting voices: {e}")
            return []

    async def stream_audio(
        self,
        text: str,
        voice_id: str = settings.ELEVENLABS_VOICE_ID
    ):
        """Stream audio for real-time playback"""
        try:
            async with httpx.AsyncClient() as client:
                async with client.stream(
                    "POST",
                    f"{self.base_url}/text-to-speech/{voice_id}/stream",
                    headers=self.headers,
                    json={
                        "text": text,
                        "model_id": "eleven_monolingual_v1",
                        "voice_settings": {
                            "stability": 0.5,
                            "similarity_boost": 0.75,
                        }
                    }
                ) as response:
                    async for chunk in response.aiter_bytes():
                        yield chunk

        except Exception as e:
            logger.error(f"Error streaming audio: {e}")
            raise

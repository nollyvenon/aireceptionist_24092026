import httpx
from app.config import settings
from app.services.provider_errors import ProviderNotConfiguredError
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


class TTSService:
    def __init__(self, api_key: str = "", transport: httpx.AsyncBaseTransport | None = None):
        """Run on the workspace's own ElevenLabs key. Calls refuse to run without one."""
        self.api_key = api_key
        self.base_url = "https://api.elevenlabs.io/v1"
        self._transport = transport

    def _headers(self) -> dict:
        if not self.api_key:
            raise ProviderNotConfiguredError(
                "ElevenLabs is not connected. Add its API key under Settings > Providers."
            )
        return {"xi-api-key": self.api_key}

    def _http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=self._transport)

    async def synthesize(
        self,
        text: str,
        voice_id: str = settings.ELEVENLABS_VOICE_ID,
        output_path: str = None
    ) -> str:
        """Synthesize text to speech"""
        if not text:
            return None
        headers = self._headers()
        try:
            async with self._http() as client:
                response = await client.post(
                    f"{self.base_url}/text-to-speech/{voice_id}",
                    headers=headers,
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
        headers = self._headers()
        try:
            async with self._http() as client:
                response = await client.get(
                    f"{self.base_url}/voices",
                    headers=headers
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
        headers = self._headers()
        try:
            async with self._http() as client:
                async with client.stream(
                    "POST",
                    f"{self.base_url}/text-to-speech/{voice_id}/stream",
                    headers=headers,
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

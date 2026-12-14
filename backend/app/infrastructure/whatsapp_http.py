from __future__ import annotations

import asyncio
from io import BytesIO
from typing import Any

import httpx
from PIL import Image

from app.domain.chart_reply import ChartReply
from app.domain.image_reply import ImageReply
from app.domain.models import OutgoingMessage
from app.domain.whatsapp import (
    WhatsAppAttachment,
    WhatsAppInbound,
    WhatsAppMessageType,
    WhatsAppSettings,
    WhatsAppUpdateBatch,
)
from app.infrastructure.chart_renderer import render_chart

MAX_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_TYPES = {"JPEG": "image/jpeg", "PNG": "image/png"}


class WhatsAppTransportError(RuntimeError):
    """Safe provider failure; never contains request headers or response bodies."""


class HttpWhatsAppClient:
    def __init__(self, settings: WhatsAppSettings, client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings
        self._client = client or httpx.AsyncClient(
            base_url=settings.base_url,
            headers={"Authorization": f"Bearer {settings.token.get_secret_value()}"},
            timeout=httpx.Timeout(40.0, connect=10.0),
        )

    async def updates(self, offset: int | None, timeout: int) -> WhatsAppUpdateBatch | None:
        params: dict[str, int] = {"limit": 50, "timeout": timeout}
        if offset is not None:
            params["offset"] = offset
        response = await self._request("GET", "/updates", params=params)
        if response.status_code == 204:
            return None
        data = response.json()
        try:
            value = data["entry"][0]["changes"][0]["value"]
            messages = [self._inbound(item) for item in value.get("messages", [])]
            return WhatsAppUpdateBatch(messages=messages, next_offset=data["next_offset"])
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise WhatsAppTransportError("WhatsApp devolvió una actualización no válida") from error

    async def download_image(self, media_id: str) -> bytes:
        from urllib.parse import quote

        response = await self._request("GET", "/media/" + quote(media_id, safe=""))
        metadata = response.json()
        url = httpx.URL(metadata["url"])
        allowed = ("whatsapp.net", "whatsapp.com", "fbcdn.net")
        if (url.scheme != "https" or url.userinfo or url.port not in (None, 443)
                or not any(url.host == host or url.host.endswith("." + host) for host in allowed)):
            raise ValueError("Origen de imagen no permitido")
        if int(metadata.get("file_size", 0)) > 10 * 1024 * 1024:
            raise ValueError("Imagen demasiado grande")
        try:
            async with self._client.stream("GET", url, follow_redirects=False) as download:
                if download.status_code != 200:
                    raise ValueError("No pude descargar la imagen de WhatsApp")
                data = bytearray()
                async for chunk in download.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > 10 * 1024 * 1024:
                        raise ValueError("Imagen demasiado grande")
                return bytes(data)
        except httpx.HTTPError:
            raise ValueError("No pude descargar la imagen de WhatsApp") from None

    async def mark_read(self, message_id: str, typing: bool = False) -> None:
        payload: dict[str, object] = {
            "messaging_product": "whatsapp",
            "status": "read",
            "message_id": message_id,
        }
        if typing:
            payload["typing_indicator"] = {"type": "text"}
        await self._request("POST", "/statuses", json=payload)

    async def send_text(
        self, recipient_id: str, message: OutgoingMessage, reply_to: str | None = None
    ) -> str:
        payload: dict[str, object] = {
            "messaging_product": "whatsapp",
            "to": recipient_id,
            "type": "text",
            "text": {"body": message.content[:4096]},
        }
        if reply_to:
            payload["context"] = {"message_id": reply_to}
        response = await self._request("POST", "/messages", json=payload)
        try:
            return str(response.json()["messages"][0]["id"])
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise WhatsAppTransportError(
                "WhatsApp devolvió una respuesta de envío no válida"
            ) from error

    async def send_image(self, recipient_id: str, image: ImageReply | ChartReply) -> None:
        if isinstance(image, ChartReply):
            try:
                data = await asyncio.to_thread(render_chart, image)
            except (ValueError, RuntimeError, OSError):
                raise WhatsAppTransportError("No se pudo generar el gráfico") from None
            mime, extension = "image/png", "png"
        else:
            data, mime, extension = await self._fetch_reply_image(image)
        uploaded = await self._request(
            "POST", "/media",
            data={"messaging_product": "whatsapp", "type": mime},
            files={"file": (f"image.{extension}", data, mime)},
        )
        try:
            media_id = uploaded.json()["id"]
            if not isinstance(media_id, str) or not media_id:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise WhatsAppTransportError(
                "WhatsApp no devolvió el identificador de imagen"
            ) from None
        payload = {"id": media_id}
        if image.caption:
            payload["caption"] = image.caption
        await self._request("POST", "/messages", json={
            "messaging_product": "whatsapp",
            "to": recipient_id,
            "type": "image",
            "image": payload,
        })

    async def send_voice_attachment(self, recipient_id: str, audio: bytes) -> None:
        filename = "artemis.ogg"
        mime = "audio/ogg"
        uploaded = await self._request(
            "POST", "/media",
            data={"messaging_product": "whatsapp", "type": mime},
            files={"file": (filename, audio, mime)},
        )
        try:
            media_id = uploaded.json()["id"]
            if not isinstance(media_id, str) or not media_id:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise WhatsAppTransportError("WhatsApp no devolvió el identificador de audio") from None
        response = await self._request("POST", "/messages", json={
            "messaging_product": "whatsapp", "to": recipient_id, "type": "audio",
            "audio": {"id": media_id},
        })
        try:
            message_id = response.json()["messages"][0]["id"]
            if not isinstance(message_id, str) or not message_id:
                raise ValueError
        except (KeyError, IndexError, TypeError, ValueError):
            raise WhatsAppTransportError("No pude verificar el envío del audio") from None

    async def _fetch_reply_image(self, image: ImageReply) -> tuple[bytes, str, str]:
        # The public download uses its own client, so WhatsApp credentials never leave Meta.
        data = bytearray()
        try:
            async with (
                httpx.AsyncClient(
                    trust_env=False, timeout=8.0,
                    headers={
                        "User-Agent": "ArtemisWhatsApp/1.0 (https://github.com/ronnie-alfaro/Artemis)",
                    },
                ) as public,
                public.stream("GET", image.url, follow_redirects=False) as response,
            ):
                response.raise_for_status()
                async for chunk in response.aiter_bytes(chunk_size=65536):
                    if len(data) + len(chunk) > MAX_IMAGE_BYTES:
                        raise ValueError("La imagen supera los 5 MB")
                    data.extend(chunk)
            with Image.open(BytesIO(data), formats=list(IMAGE_TYPES)) as decoded:
                if decoded.format is None or decoded.width * decoded.height > 20_000_000:
                    raise ValueError("Dimensiones de imagen no admitidas")
                mime, extension = IMAGE_TYPES[decoded.format], decoded.format.lower()
                decoded.verify()
        except (httpx.HTTPError, OSError, ValueError, Image.DecompressionBombError):
            raise WhatsAppTransportError("No se pudo preparar la imagen pública") from None
        return bytes(data), mime, extension

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            response = await self._client.request(method, path, **kwargs)
        except httpx.HTTPError as error:
            raise WhatsAppTransportError("WhatsApp no está disponible") from error
        if response.status_code >= 400:
            # Do not reflect potentially sensitive provider detail.
            raise WhatsAppTransportError(
                f"La solicitud a WhatsApp falló con HTTP {response.status_code}"
            )
        return response

    @staticmethod
    def _inbound(value: dict[str, Any]) -> WhatsAppInbound:
        message_type = WhatsAppMessageType(value["type"])
        attachment: list[WhatsAppAttachment] = []
        if message_type not in {WhatsAppMessageType.TEXT, WhatsAppMessageType.REACTION}:
            media = value[message_type.value]
            attachment = [
                WhatsAppAttachment(
                    id=media["id"],
                    mime_type=media.get("mime_type"),
                    sha256_base64=media.get("sha256"),
                    caption=media.get("caption"),
                    filename=media.get("filename"),
                    voice=media.get("voice"),
                )
            ]
        return WhatsAppInbound(
            id=value["id"],
            sender_id=value["from"],
            timestamp=value["timestamp"],
            type=message_type,
            text=value.get("text", {}).get("body"),
            reaction_emoji=value.get("reaction", {}).get("emoji"),
            reaction_message_id=value.get("reaction", {}).get("message_id"),
            attachments=attachment,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

from __future__ import annotations

import httpx
from pydantic import BaseModel, Field, field_validator

IMAGE_REPLY_CAPABILITY = "whatsapp.send_image"
IMAGE_HOSTS = ("upload.wikimedia.org", "image.tmdb.org", "earthquake.usgs.gov")
IMAGE_REPLY_SKILL = {
    "capability": IMAGE_REPLY_CAPABILITY,
    "description": "Adjunta una imagen a la respuesta de WhatsApp, para cualquier tema.",
    "help": (
        'Usa un comando JSON {"url":"https://…","caption":"Descripción breve"}. '
        "Usa una URL directa de imagen PNG o JPEG que el usuario proporcionó o que aparece "
        "en un resultado de habilidad. No inventes URLs. Dominios admitidos: "
        + ", ".join(IMAGE_HOSTS)
        + ". El pie de foto se muestra con la imagen y puede contener la respuesta."
    ),
}


class ImageReply(BaseModel):
    url: str = Field(max_length=2048)
    caption: str = Field(default="", max_length=1024)

    @field_validator("url")
    @classmethod
    def validate_source(cls, value: str) -> str:
        try:
            parsed = httpx.URL(value)
        except (httpx.InvalidURL, ValueError):
            raise ValueError("URL de imagen inválida") from None
        if (
            not value.isascii() or any(char <= " " or char in "\\\"\x7f" for char in value)
            or parsed.scheme != "https" or parsed.host not in IMAGE_HOSTS
            or parsed.userinfo or parsed.port not in (None, 443)
        ):
            raise ValueError("Origen de imagen no permitido")
        return str(parsed.copy_with(fragment=None))

"""Image generation tool backed by the configured LLM provider."""

import base64
import json
import time
from pathlib import Path
from typing import Any

import httpx

from nanobot.agent.tools.base import Tool
from nanobot.providers.base import LLMProvider


class ImageGenerationTool(Tool):
    """Generate images from text prompts."""

    def __init__(
        self,
        provider: LLMProvider,
        workspace: Path,
        default_model: str = "gemini-3.1-flash-image",
        timeout: float = 60.0,
    ):
        self._provider = provider
        self._workspace = workspace
        self._default_model = default_model
        self._timeout = timeout

    @property
    def name(self) -> str:
        return "generate_image"

    @property
    def description(self) -> str:
        return (
            "Generate image(s) from a text prompt. "
            "Use this when the user asks to draw, create, or render an image."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "Image prompt with clear subject/style details",
                    "minLength": 1,
                },
                "size": {
                    "type": "string",
                    "description": "Optional output size, e.g. 1024x1024",
                },
                "n": {
                    "type": "integer",
                    "description": "Number of images to generate",
                    "minimum": 1,
                    "maximum": 4,
                },
                "model": {
                    "type": "string",
                    "description": "Optional image model (default: gemini-3.1-flash-image)",
                },
                "format": {
                    "type": "string",
                    "description": "Image format: png or jpg",
                    "enum": ["png", "jpg"],
                },
            },
            "required": ["prompt"],
        }

    async def execute(
        self,
        prompt: str,
        size: str = "1024x1024",
        n: int = 1,
        model: str | None = None,
        format: str = "png",
        **kwargs: Any,
    ) -> str:
        model_name = model or self._default_model
        desired_ext = "jpg" if format.lower() == "jpg" else "png"
        try:
            result = await self._provider.generate_image(
                prompt=prompt,
                model=model_name,
                size=size,
                n=n,
                output_format=desired_ext,
            )
        except Exception as e:
            return f"Error: Failed to generate image: {e}"

        if not result.urls and not result.b64_images:
            return "Error: Image model returned no images."

        save_dir = self._workspace / "media" / "generated"
        save_dir.mkdir(parents=True, exist_ok=True)

        saved_paths: list[str] = []
        failed_saves: list[str] = []
        stamp = int(time.time())

        for idx, b64_data in enumerate(result.b64_images, 1):
            try:
                raw = base64.b64decode(b64_data, validate=False)
                ext = self._detect_ext(raw, fallback=desired_ext)
                out = save_dir / f"img_{stamp}_{idx}.{ext}"
                out.write_bytes(raw)
                saved_paths.append(str(out))
            except Exception as e:
                failed_saves.append(f"b64#{idx}: {e}")

        if not saved_paths and result.urls:
            for idx, url in enumerate(result.urls, 1):
                try:
                    if url.startswith("data:") and "," in url:
                        _, b64_data = url.split(",", 1)
                        raw = base64.b64decode(b64_data, validate=False)
                    else:
                        raw = await self._download_image(url)
                    ext = self._detect_ext(raw, fallback=desired_ext)
                    out = save_dir / f"img_{stamp}_url_{idx}.{ext}"
                    out.write_bytes(raw)
                    saved_paths.append(str(out))
                except Exception as e:
                    failed_saves.append(f"url#{idx}: {e}")

        payload = {
            "ok": len(saved_paths) > 0,
            "model": result.model or model_name,
            "prompt": prompt,
            "revised_prompt": result.revised_prompt,
            "saved_paths": saved_paths,
            "urls": result.urls,
            "errors": failed_saves,
            "format_requested": desired_ext,
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    async def _download_image(self, url: str) -> bytes:
        """Download remote image URL and return bytes."""
        async with httpx.AsyncClient(timeout=self._timeout, follow_redirects=True) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            return resp.content

    @staticmethod
    def _detect_ext(raw: bytes, fallback: str = "png") -> str:
        """Detect image extension from magic bytes."""
        if raw.startswith(b"\x89PNG\r\n\x1a\n"):
            return "png"
        if raw.startswith(b"\xff\xd8\xff"):
            return "jpg"
        return fallback

"""AI-assisted grid configuration endpoints."""

import json
from typing import Any, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.auth import get_current_user
from app.core.config import settings
from app.models import User

router = APIRouter(prefix="/ai/grid-configurator", tags=["ai"])

GEMINI_MODEL = "gemini-2.5-flash"
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
SYSTEM_INSTRUCTION = """You modify the supplied AG Grid configuration in response to the user's natural-language request. Users may request any valid change to this grid configuration; do not limit changes to the settings currently shown in the visual editor.
Return a JSON object with exactly these top-level fields:
message (a concise user-facing explanation), updated_config (the complete grid configuration), and changes (an array of concise change descriptions).
The updated_config shape is {\"dataSource\": string, \"columnDefs\": array of column-definition objects, \"options\": object}. The supplied current configuration is the source of truth and is the grid object itself (not wrapped in a \"grid\" property). It may include any AG Grid column definitions, grid options, and additional JSON configuration properties.
Support requests to change any valid column or grid option, such as editing, sorting, filtering, pinning, sizing, grouping, selection, pagination, sidebars, row behavior, or export behavior. Users may also ask to add, remove, reorder, or rename columns, or change the data source. Treat examples as illustrative, not as a limit on supported settings.
Apply the newest request to the current configuration and use earlier conversation only as context. Return the complete updated configuration, preserving all properties and values that the user did not ask to change, including unknown/custom JSON properties. When the user explicitly asks to remove a column, omit it from columnDefs; when asked to disable a boolean feature, set it to false. Do not invent column fields or change the data source unless requested.
Return only JSON-compatible data. Never generate executable JavaScript, functions, callbacks, code snippets, or HTML. If the request is ambiguous, ask a concise clarification in message and leave updated_config unchanged. If a requested setting cannot be represented as JSON grid configuration, leave it unchanged and explain why in message."""


class GridConfiguration(BaseModel):
    """JSON grid configuration compatible with the frontend GridPageConfiguration."""

    dataSource: str
    columnDefs: list[dict[str, Any]]
    options: dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(extra="allow")


class ConversationTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=10_000)


class GridChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=10_000)
    current_config: GridConfiguration
    conversation_history: list[ConversationTurn] = Field(default_factory=list, max_length=40)


class GridChatResponse(BaseModel):
    message: str = Field(min_length=1)
    updated_config: GridConfiguration
    changes: list[str]


def _merge_objects(current: Any, updated: Any) -> Any:
    if not isinstance(current, dict) or not isinstance(updated, dict):
        return updated

    merged = current.copy()
    for key, value in updated.items():
        merged[key] = _merge_objects(current.get(key), value)
    return merged


def _merge_grid_configuration(
    current: dict[str, Any],
    updated: dict[str, Any],
) -> dict[str, Any]:
    merged = _merge_objects(current, updated)
    current_columns = current.get("columnDefs", [])
    updated_columns = updated["columnDefs"]
    columns_by_field = {
        column["field"]: column
        for column in current_columns
        if isinstance(column.get("field"), str)
    }
    merged_columns = []
    for index, column in enumerate(updated_columns):
        current_column = columns_by_field.get(column.get("field"))
        if current_column is None and index < len(current_columns):
            current_column = current_columns[index]
        merged_columns.append(_merge_objects(current_column or {}, column))
    merged["columnDefs"] = merged_columns
    return merged


async def _request_gemini(request: GridChatRequest) -> str:
    contents = [
        {
            "role": "model" if turn.role == "assistant" else "user",
            "parts": [{"text": turn.content}],
        }
        for turn in request.conversation_history
    ]
    current_config = request.current_config.model_dump(exclude_unset=True)
    contents.append({
        "role": "user",
        "parts": [{
            "text": (
                f"User request:\n{request.message}\n\n"
                "Current grid configuration (JSON):\n"
                f"{json.dumps(current_config, ensure_ascii=True, allow_nan=False)}"
            ),
        }],
    })

    async with httpx.AsyncClient(timeout=45.0) as client:
        response = await client.post(
            GEMINI_URL,
            params={"key": settings.gemini_api_key},
            json={
                "systemInstruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
                "contents": contents,
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "temperature": 0.2,
                },
            },
        )
    response.raise_for_status()
    payload = response.json()
    parts = payload["candidates"][0]["content"]["parts"]
    text = "".join(part.get("text", "") for part in parts)
    if not text:
        raise ValueError("Gemini returned no response text")
    return text


@router.post("/chat", response_model=GridChatResponse)
async def chat_grid_configuration(
    request: GridChatRequest,
    _: User = Depends(get_current_user),
) -> GridChatResponse:
    """Request a validated grid configuration update without persisting it."""
    if not settings.gemini_api_key:
        raise HTTPException(
            status_code=503,
            detail="AI grid configuration is not configured on the server",
        )

    try:
        generated = GridChatResponse.model_validate_json(await _request_gemini(request))
        merged_config = _merge_grid_configuration(
            request.current_config.model_dump(exclude_unset=True),
            generated.updated_config.model_dump(exclude_unset=True),
        )
        generated.updated_config = GridConfiguration.model_validate(merged_config)
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, ValidationError):
        raise HTTPException(
            status_code=502,
            detail="The AI service returned an invalid response",
        ) from None

    return generated

"""AI-assisted grid configuration endpoints."""

import json
import logging
from typing import Any, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.auth import get_current_user
from app.core.config import settings
from app.models import User

router = APIRouter(prefix="/ai/grid-configurator", tags=["ai"])
logger = logging.getLogger(__name__)

GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models"
SYSTEM_INSTRUCTION = """You modify the supplied AG Grid configuration in response to the user's natural-language request. Users may request any valid change to this grid configuration; do not limit changes to the settings currently shown in the visual editor.
Return a JSON object with exactly these top-level fields:
message (a concise explanation of the actual changes), updated_config (the complete grid configuration after applying the request), and changes (an array of specific changes actually present in updated_config).
The supplied current configuration is the source of truth and is the grid object itself (not wrapped in a \"grid\" property). It may include any AG Grid column definitions, grid options, and additional JSON configuration properties. Return dataSource, the complete ordered columnDefs array, and the complete options object in updated_config, even when the request only changes one setting.
Interpret the latest user message as an instruction to modify the configuration, not as a question to answer with advice. Determine the exact configuration path or paths needed for the request, apply those changes, and verify that the final values in updated_config reflect the request. Use conversation history only to resolve references such as \"that column\"; current_config takes precedence over stale configuration shown in earlier turns.
Grid-level options belong under options; column-specific settings belong on their matching column definition. For example, pagination changes options.pagination; page size changes options.paginationPageSize; defaults for all columns change options.defaultColDef; row selection changes options.rowSelection; row grouping changes columnDefs[].rowGroup and, when needed, options.rowGroupPanelShow; sorting/filtering/resizing defaults change options.defaultColDef.sortable/filter/resizable. Do not change column definitions for a request that only changes a grid-level option.
For requests such as \"make columns sortable/filterable/resizable\", set the corresponding options.defaultColDef boolean. For pagination, set options.pagination and any requested options.paginationPageSize. For row selection, set options.rowSelection.mode and the requested click-selection behavior. For grouping a named column, set rowGroup on that column and enable the group panel only when requested or needed. For enabling/disabling the sidebar, set options.sideBar to the appropriate configuration or false. For column-specific changes, modify only the requested column properties.
Add a new column as a new columnDefs entry with only the requested field, header, and settings; place it at the requested position and do not copy settings from a neighboring column. Remove only explicitly requested columns. Preserve every unrelated setting and custom JSON property. Set explicitly disabled booleans to false; do not omit them or leave them unchanged.
Never claim that a change was made unless the corresponding configuration value is updated. If the user asks a question or the request cannot be applied, explain briefly and leave the complete configuration unchanged. Return only JSON-compatible data. Never generate executable JavaScript, functions, callbacks, code snippets, or HTML."""

GEMINI_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "message": {"type": "STRING"},
        "updated_config": {
            "type": "OBJECT",
            "properties": {
                "dataSource": {"type": "STRING"},
                "columnDefs": {
                    "type": "ARRAY",
                    "items": {"type": "OBJECT", "additionalProperties": True},
                },
                "options": {"type": "OBJECT", "additionalProperties": True},
            },
            "required": ["dataSource", "columnDefs", "options"],
            "additionalProperties": True,
        },
        "changes": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
    "required": ["message", "updated_config", "changes"],
    "additionalProperties": False,
}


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


class GeneratedGridConfiguration(BaseModel):
    """Gemini may return only the fields changed by the user's request."""

    dataSource: str | None = None
    columnDefs: list[dict[str, Any]] | None = None
    options: dict[str, Any] | None = None

    model_config = ConfigDict(extra="allow")


class GeneratedGridChatResponse(BaseModel):
    message: str = Field(min_length=1)
    updated_config: GeneratedGridConfiguration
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
    updated_columns = updated.get("columnDefs")
    if isinstance(updated_columns, list):
        columns_by_field = {
            column["field"]: column
            for column in current_columns
            if isinstance(column.get("field"), str)
        }
        merged["columnDefs"] = [
            _merge_objects(columns_by_field.get(column.get("field"), {}), column)
            for column in updated_columns
        ]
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
            f"{GEMINI_API_URL}/{settings.gemini_model}:generateContent",
            params={"key": settings.gemini_api_key},
            json={
                "systemInstruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
                "contents": contents,
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "responseJsonSchema": GEMINI_RESPONSE_SCHEMA,
                    "temperature": 0.2,
                },
            },
        )
    response.raise_for_status()
    payload = response.json()
    candidates = payload.get("candidates") if isinstance(payload, dict) else None
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("Gemini response did not contain a candidate")
    candidate = candidates[0]
    if not isinstance(candidate, dict):
        raise ValueError("Gemini response candidate was invalid")
    content = candidate.get("content")
    parts = content.get("parts") if isinstance(content, dict) else None
    if not isinstance(parts, list) or not all(isinstance(part, dict) for part in parts):
        raise ValueError("Gemini response did not contain text parts")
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
        generated = GeneratedGridChatResponse.model_validate_json(
            await _request_gemini(request)
        )
        merged_config = _merge_grid_configuration(
            request.current_config.model_dump(exclude_unset=True),
            generated.updated_config.model_dump(exclude_unset=True),
        )
        return GridChatResponse(
            message=generated.message,
            updated_config=GridConfiguration.model_validate(merged_config),
            changes=generated.changes,
        )
    except httpx.HTTPStatusError as error:
        logger.warning("Gemini request failed with HTTP status %s", error.response.status_code)
        raise HTTPException(
            status_code=502,
            detail=(
                f"Gemini model '{settings.gemini_model}' returned HTTP "
                f"{error.response.status_code}. Check GEMINI_MODEL and confirm "
                "the configured model is available for this API key."
            ),
        ) from None
    except httpx.RequestError as error:
        logger.warning("Gemini request failed: %s", type(error).__name__)
        raise HTTPException(
            status_code=502,
            detail="Could not connect to Gemini or the request timed out.",
        ) from None
    except ValidationError as error:
        logger.warning("Gemini response failed validation (%s errors)", len(error.errors()))
        raise HTTPException(
            status_code=502,
            detail="Gemini returned a response with an invalid grid configuration.",
        ) from None
    except (ValueError, KeyError, IndexError, TypeError) as error:
        logger.warning("Gemini response could not be parsed: %s", type(error).__name__)
        raise HTTPException(
            status_code=502,
            detail="Gemini returned an invalid or incomplete response.",
        ) from None

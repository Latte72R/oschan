from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.prompts import (
    CLASSIFIER_PROMPT,
    SYSTEM_PROMPT,
    build_classifier_input,
    build_user_prompt,
)
from backend.rag import LocalKnowledgeBase


LM_STUDIO_BASE_URL = os.getenv("LM_STUDIO_BASE_URL", "http://100.111.96.48:1234")
LM_STUDIO_MODEL = os.getenv("LM_STUDIO_MODEL", "gpt-oss-20b")
ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"
KNOWLEDGE_DIR = Path(__file__).resolve().parent / "knowledge"

app = FastAPI(title="OSちゃん")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/assets", StaticFiles(directory=FRONTEND_DIR), name="assets")

knowledge_base = LocalKnowledgeBase(KNOWLEDGE_DIR)


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=30)


class ChatResponse(BaseModel):
    reply: str
    sources: list[str]
    mode: str


async def fetch_lm_studio_models() -> list[str]:
    candidate_paths = [
        "/v1/models",
        "/api/v1/models",
    ]

    for path in candidate_paths:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(f"{LM_STUDIO_BASE_URL}{path}")
                response.raise_for_status()
        except httpx.HTTPError:
            continue

        data = response.json()
        models = data.get("data")
        if isinstance(models, list):
            discovered = [item.get("id", "") for item in models if item.get("id")]
            if discovered:
                return discovered

        models = data.get("models")
        if isinstance(models, list):
            discovered = [item.get("key", "") for item in models if item.get("key")]
            loaded = []
            unloaded = []
            for item in models:
                key = item.get("key", "")
                if not key:
                    continue
                if item.get("loaded_instances"):
                    loaded.append(key)
                else:
                    unloaded.append(key)
            discovered = loaded + [key for key in unloaded if key not in loaded]
        if discovered:
            return discovered

    return []


def flatten_messages_for_legacy_chat(messages: list[dict[str, str]]) -> tuple[str, str]:
    system_parts: list[str] = []
    dialogue_parts: list[str] = []

    for message in messages:
        role = message["role"]
        content = message["content"].strip()
        if not content:
            continue
        if role == "system":
            system_parts.append(content)
            continue
        speaker = "ユーザー" if role == "user" else "OSちゃん"
        dialogue_parts.append(f"{speaker}: {content}")

    system_prompt = "\n\n".join(system_parts).strip()
    transcript = "\n".join(dialogue_parts).strip()
    legacy_input = (
        f"{transcript}\nOSちゃん:"
        if transcript
        else "OSちゃんとして自然な日本語で応答してください。"
    )
    return system_prompt, legacy_input


def extract_reply_text(data: dict) -> str:
    choices = data.get("choices")
    if isinstance(choices, list) and choices:
        message = choices[0].get("message", {})
        content = message.get("content")
        if isinstance(content, str) and content.strip():
            return content.strip()

    for key in ("response", "text", "content", "output"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()

    output = data.get("output")
    if isinstance(output, list):
        for item in output:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "message":
                content = item.get("content")
                if isinstance(content, str) and content.strip():
                    return content.strip()
        for item in output:
            if not isinstance(item, dict):
                continue
            content = item.get("content")
            if isinstance(content, str) and content.strip():
                return content.strip()

    message = data.get("message")
    if isinstance(message, dict):
        content = message.get("content")
        if isinstance(content, str) and content.strip():
            return content.strip()

    raise HTTPException(
        status_code=502,
        detail="LM Studio から想定外のレスポンスが返りました。",
    )


async def post_json(path: str, payload: dict) -> dict:
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{LM_STUDIO_BASE_URL}{path}",
                json=payload,
            )
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise exc
    return response.json()


async def call_lm_studio(
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.7,
) -> str:
    model_name = LM_STUDIO_MODEL
    if not model_name:
        discovered_models = await fetch_lm_studio_models()
        if discovered_models:
            model_name = discovered_models[0]
    if not model_name:
        raise HTTPException(
            status_code=502,
            detail="LM Studio のモデル名を決定できませんでした。",
        )

    openai_payload = {
        "model": model_name,
        "messages": messages,
        "temperature": temperature,
    }
    system_prompt, legacy_input = flatten_messages_for_legacy_chat(messages)
    legacy_payload = {
        "model": model_name,
        "system_prompt": system_prompt,
        "input": legacy_input,
    }

    last_error: httpx.HTTPError | None = None
    for path, payload in (
        ("/v1/chat/completions", openai_payload),
        ("/api/v1/chat", legacy_payload),
    ):
        try:
            data = await post_json(path, payload)
            return extract_reply_text(data)
        except httpx.HTTPError as exc:
            last_error = exc
            continue

    raise HTTPException(
        status_code=502,
        detail=f"LM Studio への接続に失敗しました: {last_error}",
    ) from last_error


async def classify_conversation_mode(user_messages: list[ChatMessage]) -> str:
    latest_user_message = next(
        (message.content for message in reversed(user_messages) if message.role == "user"),
        "",
    )
    recent_messages = [
        (message.role, message.content)
        for message in user_messages[-6:]
        if message.role in {"user", "assistant"}
    ]
    classifier_messages = [
        {"role": "system", "content": CLASSIFIER_PROMPT},
        {
            "role": "user",
            "content": build_classifier_input(recent_messages, latest_user_message),
        },
    ]
    raw_label = await call_lm_studio(classifier_messages, temperature=0.0)
    normalized = raw_label.strip().lower()
    if "os-focus" in normalized:
        return "os-focus"
    if "direct" in normalized:
        return "direct"
    return "bridge"


async def build_model_messages(
    user_messages: list[ChatMessage],
) -> tuple[list[dict[str, str]], list[str], str]:
    latest_user_message = next(
        (message.content for message in reversed(user_messages) if message.role == "user"),
        "",
    )
    conversation_mode = await classify_conversation_mode(user_messages)
    retrieved_context = knowledge_base.format_context(latest_user_message)
    prompt_messages: list[dict[str, str]] = [{"role": "system", "content": SYSTEM_PROMPT}]
    for message in user_messages[-12:]:
        if message.role == "system":
            continue
        prompt_messages.append({"role": message.role, "content": message.content})
    prompt_messages.append(
        {
            "role": "system",
            "content": build_user_prompt(
                latest_user_message,
                retrieved_context,
                conversation_mode,
            ),
        }
    )

    sources = []
    for chunk in knowledge_base.search(latest_user_message):
        source_label = f"{chunk.source} / {chunk.heading}"
        if source_label not in sources:
            sources.append(source_label)
    return prompt_messages, sources, conversation_mode


@app.get("/api/health")
async def health() -> dict[str, str]:
    models = await fetch_lm_studio_models()
    return {
        "status": "ok",
        "lm_studio_status": "reachable" if models else "unreachable",
        "lm_studio_base_url": LM_STUDIO_BASE_URL,
        "model": LM_STUDIO_MODEL,
        "discovered_model": models[0] if models else "",
    }


@app.post("/api/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    messages, sources, mode = await build_model_messages(request.messages)
    reply = await call_lm_studio(messages)
    return ChatResponse(reply=reply, sources=sources, mode=mode)


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")

from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from rag import answer_question, cypher_query, get_configured_api_key, get_configured_driver


app = FastAPI(title="MOMo Chatbot API")


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    context: dict[str, Any] | None = None


class ChatResponse(BaseModel):
    answer: str


@app.get("/health")
def health() -> dict[str, str]:
    try:
        get_configured_api_key()
        driver = get_configured_driver()
        cypher_query(driver, "RETURN 1 AS ok")
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return {"status": "ok"}


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    try:
        result = answer_question(request.message)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return ChatResponse(answer=result["answer"])

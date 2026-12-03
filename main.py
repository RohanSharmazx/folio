import json
import traceback
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from config import MAX_ITERATIONS
from graph import research_graph

app = FastAPI()

app.mount("/static", StaticFiles(directory="static"), name="static")

templates = Jinja2Templates(directory="templates")


# Home Page
@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="index.html"
    )


# Request Model
class ResearchRequest(BaseModel):
    question: str


def _initial_state(question: str) -> dict:
    return {
        "question": question,
        "search_query": "",
        "search_results": [],
        "report": "",
        "feedback": "",
        "needs_more_research": False,
        "iteration_count": 0,
    }


def format_sse(event: str, payload: dict) -> str:
    """Serialize an SSE event frame."""
    return f"event: {event}\ndata: {json.dumps(payload)}\n\n"


def iter_research_sse(question: str, graph=research_graph, max_iterations: int = MAX_ITERATIONS):
    """Stream node-level LangGraph updates as SSE frames."""
    iteration = 0
    latest_sources = []
    latest_report = ""

    try:
        for update in graph.stream(_initial_state(question), stream_mode="updates"):
            if "planner" in update:
                node_state = update["planner"]
                iteration = node_state.get("iteration_count", iteration + 1)
                yield format_sse(
                    "step",
                    {
                        "node": "planner",
                        "iteration": iteration,
                        "max_iterations": max_iterations,
                        "search_query": node_state.get("search_query", ""),
                    },
                )
            if "search" in update:
                raw_results = update["search"].get("search_results") or []
                latest_sources = [
                    {
                        "title": src.get("title") or "Untitled source",
                        "url": src.get("url") or "",
                        "score": src.get("score"),
                    }
                    for src in raw_results
                ]
                yield format_sse(
                    "step",
                    {
                        "node": "search",
                        "iteration": iteration,
                        "sources": latest_sources,
                    },
                )
            if "writer" in update:
                latest_report = update["writer"].get("report", "")
                yield format_sse(
                    "step",
                    {
                        "node": "writer",
                        "iteration": iteration,
                        "report": latest_report,
                    },
                )
            if "evaluator" in update:
                node_state = update["evaluator"]
                yield format_sse(
                    "step",
                    {
                        "node": "evaluator",
                        "iteration": iteration,
                        "needs_more_research": bool(node_state.get("needs_more_research", False)),
                        "feedback": node_state.get("feedback", ""),
                    },
                )

        yield format_sse(
            "done",
            {
                "report": latest_report,
                "sources": latest_sources,
                "iterations": iteration,
            },
        )
    except Exception:
        traceback.print_exc()
        yield format_sse(
            "error",
            {"message": "Research failed on server. Please try again."},
        )


# Research API
@app.post("/research")
async def research(data: ResearchRequest):

    result = research_graph.invoke(_initial_state(data.question))

    sources = []

    for source in result["search_results"]:

        sources.append({
            "title": source["title"],
            "url": source["url"]
        })

    return {

        "report": result["report"],

        "sources": sources

    }


@app.post("/research/stream")
async def research_stream(data: ResearchRequest):
    question = data.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question must not be empty.")

    return StreamingResponse(
        iter_research_sse(question),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
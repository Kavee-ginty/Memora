"""Bounded LangGraph execution. PostgreSQL job transactions own all checkpoints."""

from collections.abc import Callable
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

type Step = Literal["extract", "verify", "stop"]


class Cursor(TypedDict):
    step: Step


def run_ingestion(
    *, restore: Callable[[], Step], extract: Callable[[], None], resume: Callable[[], None]
) -> None:
    # Only the routing decision enters graph state. Domain inputs stay inside the worker.
    def restore_checkpoint(state: Cursor) -> Cursor:
        return {"step": restore()}

    def process(state: Cursor) -> dict:
        extract()
        return {}

    def after_confirmation(state: Cursor) -> dict:
        resume()
        return {}

    graph = StateGraph(Cursor)
    graph.add_node("restore", restore_checkpoint)
    graph.add_node("extract", process)
    graph.add_node("verify", after_confirmation)
    graph.add_edge(START, "restore")
    graph.add_conditional_edges(
        "restore",
        lambda state: state["step"],
        {"extract": "extract", "verify": "verify", "stop": END},
    )
    graph.add_edge("extract", END)
    graph.add_edge("verify", END)
    with tracing_context(enabled=False):
        graph.compile(name="ingestion_v1").invoke({"step": "stop"})

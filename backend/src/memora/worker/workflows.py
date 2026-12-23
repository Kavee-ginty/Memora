"""Bounded LangGraph execution. PostgreSQL job transactions own all checkpoints."""

from collections.abc import Callable
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

type Step = Literal["extract", "verify", "stop"]


class Cursor(TypedDict):
    step: Step


def run_ingestion(
    *,
    restore: Callable[[], Step],
    extract: Callable[[], None],
    resume: Callable[[], None],
    normalize: Callable[[], None] | None = None,
    map: Callable[[], None] | None = None,
    ground: Callable[[], None] | None = None,
    persist: Callable[[], None] | None = None,
) -> None:
    # Only the routing decision enters graph state. Domain inputs stay inside the worker.
    def restore_checkpoint(state: Cursor) -> Cursor:
        return {"step": restore()}

    def run_extract(state: Cursor) -> dict:
        extract()
        return {}

    def run_normalize(state: Cursor) -> dict:
        if normalize is not None:
            normalize()
        return {}

    def run_map(state: Cursor) -> dict:
        if map is not None:
            map()
        return {}

    def run_ground(state: Cursor) -> dict:
        if ground is not None:
            ground()
        return {}

    def run_persist(state: Cursor) -> dict:
        if persist is not None:
            persist()
        return {}

    def after_confirmation(state: Cursor) -> dict:
        resume()
        return {}

    graph = StateGraph(Cursor)
    graph.add_node("restore", restore_checkpoint)
    graph.add_node("extract", run_extract)
    graph.add_node("normalize", run_normalize)
    graph.add_node("map", run_map)
    graph.add_node("ground", run_ground)
    graph.add_node("persist", run_persist)
    graph.add_node("verify", after_confirmation)
    graph.add_edge(START, "restore")
    graph.add_conditional_edges(
        "restore",
        lambda state: state["step"],
        {"extract": "extract", "verify": "verify", "stop": END},
    )
    graph.add_edge("extract", "normalize")
    graph.add_edge("normalize", "map")
    graph.add_edge("map", "ground")
    graph.add_edge("ground", "persist")
    graph.add_edge("persist", END)
    graph.add_edge("verify", END)
    with tracing_context(enabled=False):
        graph.compile(name="ingestion_v1").invoke({"step": "stop"})

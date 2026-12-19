"""Render the network plan with Graphviz (dot with Cairo PNG support)."""

import itertools
import re
import subprocess
import textwrap
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs" / "project-management" / "Memora_Development_Network_Plan.md"
OUTPUT = PLAN.with_name("Memora_Development_Network_Diagram.png")


def network():
    plan = PLAN.read_text(encoding="utf-8")
    graph = plan.split("```mermaid")[1].split("```")[0]
    labels = dict(re.findall(r'\["(T\d+) (.*?) \(\d+\)"\]', graph))
    edges = re.findall(r"(T\d+)(?:\[.*?\])? --> (T\d+)", graph)
    rows = {}
    for line in plan.split("## 5 CPM task table")[1].split("## 6 ")[0].splitlines():
        if line.startswith("| T"):
            cells = [v.strip(" *") for v in line.strip("|").split("|")]
            rows[cells[0]] = cells

    expected = {(p, k) for k, row in rows.items() for p in re.findall(r"T\d+", row[3])}
    if (
        labels.keys() != rows.keys()
        or set(edges) != expected
        or len(edges) != len(expected)
    ):
        raise ValueError("Mermaid and CPM dependencies disagree")
    critical = {k for k, row in rows.items() if row[8] == "0"}
    tight = {
        (p, k) for p, k in edges if {p, k} <= critical and rows[p][5] == rows[k][4]
    }
    paths = [
        re.findall(r"T\d+", line) for line in plan.splitlines() if "T01 ->" in line
    ]
    duration = int(rows["T31"][5])
    if tight != {(p, k) for path in paths for p, k in itertools.pairwise(path)} or any(
        sum(int(rows[k][2]) for k in path) != duration for path in paths
    ):
        raise ValueError("Critical paths disagree with CPM timings")

    yield "digraph Memora {"
    yield 'graph [rankdir=LR, bgcolor="#FAFCFE", pad=0.35, newrank=true, outputorder=edgesfirst, nodesep=0.28, ranksep=0.64,'
    yield 'fontname="Arial", fontcolor="#13293D", labelloc=t, labeljust=l,'
    yield 'label=<<B><FONT POINT-SIZE="29">Memora development network</FONT></B><BR ALIGN="LEFT"/>'
    yield f'<FONT POINT-SIZE="16">PERT / CPM   &#183;   {len(rows)} tasks   &#183;   {duration} focused workdays   &#183;   {len(paths)} critical paths</FONT><BR ALIGN="LEFT"/>'
    yield '<BR ALIGN="LEFT"/><FONT COLOR="#BD3037"><B>Critical path</B></FONT>     <FONT COLOR="#397AA5">Parallel work</FONT>     <FONT COLOR="#207352">Pilot launch</FONT>     &#183;     Arrows show prerequisites. Durations are in workdays.<BR ALIGN="LEFT"/><BR/>>]'
    yield 'node [shape=box, style="rounded,filled", fontname="Arial", fontsize=12, width=1.65, height=0.86, margin="0.09,0.07", fontcolor="#13293D"]'
    yield 'edge [arrowsize=0.65, color="#91A6B9", penwidth=1.0]'
    for k, row in rows.items():
        border, fill = (
            ("#BD3037", "#FFF0EE") if k in critical else ("#397AA5", "#EAF5FF")
        )
        if k == "T31":
            border, fill = "#207352", "#E4F6EC"
        name = "<BR/>".join(textwrap.wrap(escape(labels[k]), 19))
        yield (
            f'{k} [color="{border}", fillcolor="{fill}", penwidth={2.4 if k in critical else 1.2}, '
            f'label=<<FONT COLOR="{border}" POINT-SIZE="14"><B>{k}</B></FONT>'
            f" &#183; {row[2]}d<BR/>{name}>]"
        )
    yield 'subgraph cluster_ai { label=<<B>AI PIPELINE</B>>; style="rounded,filled"; margin=20; color="#BDCFDD"; fillcolor="#F0F5F9";'
    yield " ".join(k for k in rows if "T32" <= k <= "T42")
    yield "}"
    for p, k in edges:
        attrs = (
            '[color="#BD3037", penwidth=2.8, weight=25, arrowsize=0.85]'
            if (p, k) in tight
            else ""
        )
        yield f"{p} -> {k} {attrs}"
    yield "}"


def build():
    subprocess.run(
        ["dot", "-Tpng:cairo", "-Gdpi=180", "-o", str(OUTPUT)],
        input="\n".join(network()).encode(),
        check=True,
    )
    print(OUTPUT)


if __name__ == "__main__":
    build()

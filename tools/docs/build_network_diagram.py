"""Render the network plan with Graphviz (neato with Cairo PNG support)."""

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

    # Align the fork, its join and the release sequence on adjacent cards.
    bands = [
        [3, 7, 10, 14, 16, 18, 19, 21],
        [2, 6, 5, 11, 15, 22, 17, 20],
        [1, 4, 8, 12, 13, 23, 9, 25],
        [24, 34, 32, 35, 36, 37],
        [41, 39, 33, 40, 38, 42],
        [31, 30, 29, 28, 26, 27],
    ]
    labels["T25"] = "API and auth tests"
    positions = {}
    width = 2040
    yield "digraph Memora {"
    yield 'graph [bgcolor="#F6F9FC", pad=0.35, outputorder=edgesfirst, splines=line, notranslate=true]'
    yield 'node [shape=box, style="rounded,filled", fontname="Arial", fontcolor="#13293D", fixedsize=true, margin=0]'

    def caption(key, x, y, w, label):
        yield f'{key} [shape=plain, style="", fixedsize=false, pos="{x + w / 2},{-y}!", label=<<TABLE BORDER="0" CELLBORDER="0" WIDTH="{w}" CELLPADDING="0"><TR><TD ALIGN="LEFT">{label}</TD></TR></TABLE>>]'

    yield from caption(
        "title",
        0,
        25,
        1190,
        '<FONT POINT-SIZE="40"><B>Memora development network</B></FONT>',
    )
    yield from caption(
        "stats",
        1450,
        25,
        588,
        f'<FONT POINT-SIZE="25"><B>{len(rows)} tasks   &#183;   {duration} workdays   &#183;   {len(paths)} critical paths</B></FONT>',
    )
    yield from caption(
        "guide",
        0,
        78,
        width,
        '<FONT POINT-SIZE="19"><FONT COLOR="#B52138"><B>Critical path</B></FONT>      <FONT COLOR="#16649A"><B>Parallel work</B></FONT>      <FONT COLOR="#087453"><B>Pilot launch</B></FONT>          IDs below each task list all prerequisites. Arrows show local links and both full critical paths.</FONT>',
    )
    for index, heading, y in [
        (1, "Foundation, learning and mobile", 132),
        (2, "Physics content and AI pipeline", 704),
        (3, "Quality assurance and release", 1122),
    ]:
        yield from caption(
            f"section{index}",
            0,
            y,
            width,
            f'<FONT POINT-SIZE="24" COLOR="#185F79"><B>0{index}   /   {heading}</B></FONT>',
        )
    for i, band in enumerate(bands):
        pitch = (width + 40) / len(band)
        for j, number in enumerate(band):
            k = f"T{number:02}"
            x = (j + 0.5) * pitch - 20
            y = [240, 410, 580, 812, 997, 1232][i]
            positions[k] = (x, i, j)
            border, fill = (
                ("#BF2841", "#FFF1F2") if k in critical else ("#3675A3", "#EAF4FE")
            )
            if k == "T31":
                border, fill = "#087453", "#E2F7ED"
            row = rows[k]
            name = "<BR/>".join(textwrap.wrap(escape(labels[k]), 17 if i < 3 else 23))
            deps = re.findall(r"T\d+", row[3])
            parts = ["  ".join(deps[s : s + 5]) for s in range(0, len(deps), 5)]
            footer = "<BR/>".join(parts) or "Start"
            card = (
                '<TABLE BORDER="0" CELLBORDER="0" CELLSPACING="0" CELLPADDING="0">'
                f'<TR><TD HEIGHT="30"><FONT COLOR="{border}" POINT-SIZE="23"><B>{k}</B></FONT>   <FONT POINT-SIZE="17">{row[2]}d</FONT></TD></TR>'
                f'<TR><TD HEIGHT="57"><FONT POINT-SIZE="{20 if i < 3 else 22}"><B>{name}</B></FONT></TD></TR>'
                f'<TR><TD HEIGHT="{40 if i >= 3 else 26}"><FONT POINT-SIZE="17" COLOR="#324F65">{footer}</FONT></TD></TR></TABLE>'
            )
            yield f'{k} [pos="{x},{-y}!", width={(pitch - 40) / 72}, height={130 / 72 if i < 3 else 146 / 72}, color="{border}", fillcolor="{fill}", penwidth={3 if k in critical else 1.6}, label=<{card}>]'
    if len(positions) != sum(map(len, bands)) or positions.keys() != rows.keys():
        raise ValueError("Every task must have one card")
    # Route only neighboring links. A critical diagonal owns its gap.
    diagonals = set()
    for p, k in sorted(edges, key=lambda edge: edge not in tight):
        x, i, j = positions[p]
        u, a, b = positions[k]
        diagonal = (
            abs(i - a) == 1 and abs(j - b) == 1 and len(bands[i]) == len(bands[a])
        )
        gap = (min(i, a), min(j, b))
        nearby = (i == a and abs(j - b) == 1) or (abs(i - a) == 1 and abs(x - u) < 65)
        if diagonal and gap not in diagonals:
            diagonals.add(gap)
            nearby = True
        if (p, k) in tight:
            yield f'{p} -> {k} [color="#BF2841", penwidth=4.6, arrowsize=1.25]'
        elif nearby:
            yield f'{p} -> {k} [color="#49799D", penwidth=2.8, arrowsize=1.05]'
    yield "}"


def build():
    subprocess.run(
        ["neato", "-n2", "-Tpng:cairo", "-Gdpi=210", "-o", str(OUTPUT)],
        input="\n".join(network()).encode(),
        check=True,
    )
    print(OUTPUT)


if __name__ == "__main__":
    build()

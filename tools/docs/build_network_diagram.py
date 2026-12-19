"""Render the network plan with a headless Chromium browser."""

import itertools
import os
import re
import shutil
import subprocess
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs" / "project-management" / "Memora_Development_Network_Plan.md"
OUTPUT = PLAN.with_name("Memora_Development_Network_Diagram.png")


def network(plan):

    graph = plan.split("```mermaid")[1].split("```")[0]
    labels = dict(re.findall(r'\["(T\d+[AB]?) (.*?) \(\d+\)"\]', graph))
    edges = re.findall(r"(T\d+[AB]?)(?:\[.*?\])? --> (T\d+[AB]?)", graph)
    rows = {}
    for line in plan.split("## 5 CPM task table")[1].split("## 6 ")[0].splitlines():
        if line.startswith("| T"):
            cells = [v.strip(" *") for v in line.strip("|").split("|")]
            rows[cells[0]] = cells

    expected = {
        (p, k) for k, row in rows.items() for p in re.findall(r"T\d+[AB]?", row[3])
    }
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
        re.findall(r"T\d+[AB]?", line) for line in plan.splitlines() if "T01 ->" in line
    ]
    duration = int(rows["T31"][5])
    if tight != {(p, k) for path in paths for p, k in itertools.pairwise(path)} or any(
        sum(int(rows[k][2]) for k in path) != duration for path in paths
    ):
        raise ValueError("Critical paths disagree with CPM timings")

    return labels, rows, critical, tight


# Display order within each phase. A task can span multiple CPM entries.
PHASES = [
    ("Foundation", "#0f766e #f0fdfa #cbfaf1 #115853", [[1, 2, 3, 4, 5, 6, 7, 8]]),
    (
        "Feature delivery",
        "#2553c6 #f0f6ff #dceafe #203f8c",
        [[9, 11, 13, 15, 17, 19, 21], [10, 12, 14, 16, 18, 20]],
    ),
    (
        "AI pipeline",
        "#7340bc #f8f5ff #eee5ff #572895",
        [[32, 33, 34, 37, 39, 40], [41, 35, 36, 38, 42]],
    ),
    (
        "Hardening & release",
        "#b5630b #fffbeb #fff1c2 #803e0e",
        [[22, 23, 24, 25, 27], [26, 28, 29, 30, 31]],
    ),
]
RED = "#b91c24 #fff2f2 #ffe1e1 #951820"
GREEN = "#188048 #ecfdf3 #d9fbe5 #126537"
WIDTH, HEIGHT = 2440, 1424
TABLE = PLAN.with_name("Memora_Development_Task_Table.md")
SHORT_NAMES = {
    "T03": "Flutter design system",
    "T04": "DB migrations & seeds",
    "T05": "OpenAPI & client",
    "T06": "Identity & sessions",
    "T07": "Mobile auth & routes",
    "T08": "Curriculum graph",
    "T12": "Questions & grading",
    "T15": "Progress & reef API",
    "T17": "Profile & notifications",
    "T20": "Privacy export & deletion",
    "T22": "Offline sync & retries",
    "T23": "Security & monitoring",
    "T25": "API & authorization QA",
    "T26": "End-to-end integration",
    "T27": "Accessibility & visual QA",
    "T28": "Load & failure tests",
    "T32": "OpenRouter gateway",
    "T34": "Document parsing & OCR",
    "T37": "Ingestion & verification",
    "T40": "Grounded explanations",
    "T41": "LangSmith evaluation",
    "T42": "AI integration tests",
}


def box(x, y, w, h, fill, stroke="none", border=0, radius=8):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{fill}" stroke="{stroke}" stroke-width="{border}"/>'


def text(x, y, value, size, color="#101b2d", weight=500, anchor="start", mono=False):
    font = "Consolas, monospace" if mono else "Segoe UI, Arial, sans-serif"
    return (
        f'<text x="{x}" y="{y}" font-family="{font}" fill="{color}" font-size="{size}" '
        f'font-weight="{weight}" text-anchor="{anchor}">{escape(value)}</text>'
    )


def arrow(x, y, length, vertical=False):
    color = "#b91c24" if vertical else "#495c70"
    return (
        f'<g transform="translate({x} {y}) rotate({90 if vertical else 0})">'
        f'<path d="M0 0H{length - 12}" stroke="{color}" stroke-width="4"/>'
        f'<path d="M{length} 0l-15 -8v16Z" fill="{color}"/></g>'
    )


def card(row, label, area, phase, palette, x, y, w, h):
    key, _, days, deps, start, end, _, _, slack = row
    launch = key == "T31"
    border, fill, tint, ink = (
        GREEN if launch else RED if slack == "0" else palette
    ).split()
    badge, bw = (
        ("PILOT MILESTONE", 150)
        if launch
        else ("CRITICAL PATH", 134)
        if slack == "0"
        else (f"PHASE {phase}", 86)
    )
    a = x + 14
    yield f'<g data-task="{key}">'
    yield box(x, y, w, h, fill, border, 3 if slack == "0" else 1.6, 9)
    yield text(a, y + 27, key, 17, weight=750, mono=True)
    yield text(a + 46 + 12 * (len(key) - 3), y + 27, label, 17, weight=730)
    yield text(a, y + (58 if h > 140 else 50), f"{area}  ·  {days}d", 16, "#3b4e64")
    req = deps.split(", ")
    for m in range(0, len(req), 5):
        prefix = "      " if m else "Deps  "
        yield text(
            a,
            y + (84 if h > 140 else 72) + 4 * m,
            prefix + " ".join(req[m : m + 5]),
            14.5,
            "#354964",
            mono=True,
        )
    yield box(a, y + h - 35, bw, 24, tint, border, int(slack == "0"), 4)
    yield text(a + bw / 2, y + h - 18, badge, 13, ink, 750, "middle")
    yield text(x + w - 14, y + h - 18, f"Day {start}–{end}", 14, ink, 600, "end")
    yield "</g>"


def diagram(plan, table):
    labels, rows, critical, tight = network(plan)
    areas = {}
    for line in (
        table.split("## 3 Master tracking table")[1].split("## 4 ")[0].splitlines()
    ):
        if line.startswith("| T"):
            cells = [v.strip() for v in line.strip("|").split("|")]
            areas[cells[0]] = cells[7]
    # Keep early integration in the parallel column if the plan splits T26.
    split = "T26A" in rows
    counts = [sum(map(len, cols)) for _, _, cols in PHASES]
    summary = [
        (f"{sum(counts)} Tasks", f"T01 – {max(areas)}", PHASES[0][1]),
        (f"{len(PHASES)} Phases", "  ·  ".join(map(str, counts)), PHASES[1][1]),
        (f"{rows['T31'][5]} Days", "CPM BASELINE", RED),
        (f"{len(critical)} Critical", "ZERO FLOAT", GREEN),
    ]
    yield '<!doctype html><meta charset="utf-8"><style>body{margin:0}svg{display:block;width:100%}text{white-space:pre}</style>'
    yield f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}">'
    yield box(0, 0, WIDTH, HEIGHT, "#f7f9fc")
    yield text(40, 70, "Memora Development Task Diagram", 44, weight=750)
    subtitle = (
        "T26 splits into core integration and AI regression."
        if split
        else "Red cards mark the critical paths to pilot launch."
    )
    yield text(
        42, 116, f"{sum(counts)} tasks across four phases. {subtitle}", 23, "#3b4e64"
    )
    for i, (name, desc, palette) in enumerate(summary):
        x = 1516 + i * 224
        border, fill, _, ink = palette.split()
        yield box(x, 32, 208, 92, fill, border, 1.8, 12)
        yield text(x + 104, 71, name, 28, ink, 750, "middle")
        yield text(x + 104, 102, desc, 16, ink, 650, "middle")

    x = 40
    seen = set()
    for i, (name, palette, columns) in enumerate(PHASES):
        border, _, tint, ink = palette.split()
        width = 636 if i else 320
        if i:
            yield arrow(x - 42, 736, 40)
        yield box(x, 164, width, 1144, "white", "#c4d0dc", 2, 14)
        yield box(x + 1, 165, width - 2, 66, tint, radius=13)
        yield box(x + 1, 197, width - 2, 34, tint, radius=0)
        yield text(
            x + 18, 206, f"PHASE {i + 1} · {name.upper()}", 23 if i else 18, ink, 750
        )
        yield text(
            x + width - 16,
            206,
            f"{counts[i]} tasks",
            18 if i else 15,
            border,
            700,
            "end",
        )
        for j, column in enumerate(columns):
            keys = [f"T{n:02}" for n in column]
            if split and "T26" in keys:
                keys[keys.index("T26")] = "T26B"
            if split and "T25" in keys:
                keys.insert(keys.index("T25") + 1, "T26A")
            gap = {8: 12, 7: 16, 6: 24, 5: 48}[len(keys)]
            height = (1040 + gap) / len(keys) - gap
            left = x + 16 + j * 312
            cw = 292 if i else 288
            for index, key in enumerate(keys):
                if key in seen:
                    raise ValueError(f"Duplicate card {key}")
                seen.add(key)
                y = 248 + index * (height + gap)
                if index and (keys[index - 1], key) in tight and gap >= 24:
                    yield arrow(left + cw / 2, y - gap + 3, gap - 6, True)
                yield from card(
                    rows[key],
                    SHORT_NAMES.get(key, labels[key]),
                    areas[key[:3]],
                    i + 1,
                    palette,
                    left,
                    y,
                    cw,
                    height,
                )
        x += width + 44
    if seen != rows.keys() or {key[:3] for key in seen} != areas.keys():
        raise ValueError("Card layout must cover every task and schedule row")
    yield box(40, 1332, 2360, 68, "white", "#c4d0dc", 1.5, 12)
    legend = [(name, palette) for name, palette, _ in PHASES] + [
        ("Zero-float task", RED),
        ("Pilot launch", GREEN),
    ]
    for a, (name, palette) in zip(
        [68, 372, 732, 1020, 1452, 1820], legend, strict=True
    ):
        border, fill, _, _ = palette.split()
        yield box(a, 1354, 24, 24, fill, border, 2, 5)
        yield text(a + 38, 1373, name, 19, weight=600)
    yield text(2368, 1373, "Day ranges use earliest starts.", 18, "#3b4e64", 500, "end")
    yield "</svg>"


def build():
    browser = (
        os.getenv("CHROME_BIN")
        or shutil.which("chromium")
        or shutil.which("google-chrome")
        or r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    )
    html = "\n".join(
        diagram(PLAN.read_text(encoding="utf-8"), TABLE.read_text(encoding="utf-8"))
    )
    with TemporaryDirectory() as tmp:
        source = Path(tmp) / "diagram.html"
        source.write_text(html, encoding="utf-8")
        png = source.with_suffix(".png")
        subprocess.run(
            [
                browser,
                "--headless",
                "--disable-gpu",
                "--no-first-run",
                "--disable-background-networking",
                f"--user-data-dir={tmp}/profile",
                f"--window-size={WIDTH},{HEIGHT}",
                "--force-device-scale-factor=2",
                f"--screenshot={png}",
                source.as_uri(),
            ],
            check=True,
            timeout=60,
        )
        shutil.copyfile(png, OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    build()

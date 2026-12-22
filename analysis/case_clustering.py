"""Rebuild the transit case dendrogram, robustness tables and Chinese PDF."""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import tempfile
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from reportlab.graphics import renderPDF, renderSVG
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib.colors import HexColor, linearlyInterpolatedColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from scipy.cluster.hierarchy import cophenet, leaves_list, linkage
from scipy.spatial.distance import pdist, squareform
from sklearn.metrics import adjusted_rand_score, silhouette_score

if __package__:
    from .pca import L as TOPICS, read_posts
else:
    from pca import L as TOPICS, read_posts


ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "output/tables/clustering"
PDF = ROOT / "output/pdf/case_clustering.pdf"
WEIGHTS = {"video": 0.0, "sqrt": 0.5, "post": 1.0}
DISTANCES = ("euclidean", "cityblock", "seuclidean", "cosine", "correlation")
LINKAGES = ("single", "complete", "average")
MAIN = ("post", "correlation", "average")
CUTS = (2, 3, 4, 5, 6)
REPEATS = 1000
SEED = 20261222
Matrix = NDArray[np.float64]
Partition = tuple[str, ...]  # Sorted groups of space-separated case codes.


def case_metadata(ids: list[str]) -> pd.DataFrame:
    """Look up names and background labels for display and post-hoc comparisons.

    Args:
        ids: Case codes in the order used to construct distances.

    Returns:
        One metadata row per case in input order.
    """
    database = ROOT / "data/transit/comments.sqlite"
    query = "SELECT case_code AS cid, victim, background FROM cases"
    with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as db:
        info = pd.read_sql_query(query, db, index_col="cid")
    return info.loc[ids]


def profiles(posts: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Combine within-video mention rates using counts known for each topic.

    Args:
        posts: Matched comments and replies from pca.read_posts, unknowns as NaN.

    Returns:
        Three rate tables [cases, eight topics] on the original proportion scale.
    """
    videos = posts.groupby(["cid", "video"])[TOPICS]
    known = videos.count()
    if (known == 0).any().any():
        raise ValueError("Expected a positive denominator for every video and topic.")

    rates = videos.mean()
    cases: dict[str, pd.DataFrame] = {}
    for key, power in WEIGHTS.items():
        weights = known ** power
        numerator = (rates * weights).groupby(level="cid").sum()
        cases[key] = numerator / weights.groupby(level="cid").sum()

    np.testing.assert_allclose(cases["post"], posts.groupby("cid")[TOPICS].mean())
    return cases


@dataclass
class Hierarchy:
    """Case codes, SciPy merges [cases - 1, 4] and label-invariant cuts."""

    ids: list[str]
    merges: Matrix
    branches: list[str]
    cuts: dict[int, Partition]

    @classmethod
    def build(cls, ids: list[str], merges: Matrix) -> Hierarchy:
        """Record every subtree before the final merge and cuts from 2 to 6.

        Args:
            ids: Ordered case codes corresponding to leaf indices.
            merges: Float64 matrix [cases - 1, 4]. Columns are left node,
                right node, merge height and number of leaves.

        Returns:
            Hierarchy with canonical group names independent of leaf rotation.
        """
        nodes = ids.copy()
        active = set(ids)
        cuts: dict[int, Partition] = {}
        for a, b in merges[:, :2].astype(int):
            children = (nodes[a], nodes[b])
            parent = " ".join(sorted(" ".join(children).split()))
            nodes.append(parent)
            active.difference_update(children)
            active.add(parent)
            if len(active) in CUTS:
                cuts[len(active)] = tuple(sorted(active))
        return cls(
            ids=ids,
            merges=merges,
            branches=nodes[len(ids):-1],
            cuts=cuts,
        )

    def diagnostics(self, distance: Matrix, info: pd.DataFrame) -> list[dict]:
        """Evaluate every cut using the dissimilarities of this particular tree.

        Args:
            distance: Float64 condensed distances [case pairs].
            info: Background labels indexed in case order, for ARI only.

        Returns:
            One record per cut with cluster composition and fit measures.
        """
        pairwise = squareform(distance)
        fidelity = cophenet(self.merges, distance)[0]
        rows: list[dict] = []
        for k, groups in self.cuts.items():
            labels = {cid: group for group in groups for cid in group.split()}
            assigned = [labels[cid] for cid in self.ids]
            score = silhouette_score(pairwise, assigned, metric="precomputed")
            rows.append({
                "k": k,
                "partition": " / ".join(groups),
                "singletons": sum(" " not in group for group in groups),
                "silhouette": score,
                "cophenetic": fidelity,
                "ethnicity_ari": adjusted_rand_score(info.background, assigned),
            })
        return rows


def fit_grid(
    rates: dict[str, pd.DataFrame],
    info: pd.DataFrame,
) -> tuple[Hierarchy, pd.DataFrame, pd.DataFrame]:
    """Fit all weighting, dissimilarity and linkage combinations.

    Args:
        rates: Case profiles for each weighting scheme, [cases, topics].
        info: Case metadata, used only to evaluate already fitted partitions.

    Returns:
        Main tree, cut diagnostics and exact branch membership by method.
    """
    ids = info.index.tolist()
    cuts: list[dict] = []
    branches: dict[tuple[str, str, str], set[str]] = {}
    for proxy, metric, method in product(WEIGHTS, DISTANCES, LINKAGES):
        key = (proxy, metric, method)
        distance = pdist(rates[proxy].loc[ids].to_numpy(), metric)
        if not np.isfinite(distance).all():
            raise ValueError(f"Non-finite dissimilarities for {key}.")
        merges = linkage(distance, method, optimal_ordering=True)
        tree = Hierarchy.build(ids, merges)
        if key == MAIN:
            main = tree
        branches[key] = set(tree.branches)
        for row in tree.diagnostics(distance, info):
            cuts.append({
                "proxy": proxy,
                "distance": metric,
                "linkage": method,
                **row,
            })

    membership = pd.DataFrame({
        branch: [branch in nodes for nodes in branches.values()]
        for branch in main.branches
    })
    membership.index = pd.MultiIndex.from_tuples(
        branches.keys(),
        names=["proxy", "distance", "linkage"],
    )
    diagnostics = pd.DataFrame(cuts).sort_values(
        ["proxy", "distance", "linkage", "k"],
    )
    return main, diagnostics, membership


def bootstrap_profiles(posts: pd.DataFrame, ids: list[str]) -> Matrix:
    """Resample whole threads within each fixed video for the pooled main model.

    Args:
        posts: Matched comments with video, thread, case and topic columns.
        ids: Ordered list of cases.

    Returns:
        Float64 pooled rates [replicates, cases, topics]. Each draw preserves
        the joint labels of the root and its replies and all unknowns.
    """
    rng = np.random.default_rng(SEED)
    # Last axis stores positive counts followed by topic-specific known counts.
    totals = np.zeros((REPEATS, len(ids), 2 * len(TOPICS)), dtype=np.int64)
    for (cid, _), video in posts.groupby(["cid", "video"]):
        by_thread = video.groupby("thread")[TOPICS]
        counts = np.column_stack([by_thread.sum(), by_thread.count()]).astype(np.int32)
        # Process draws in blocks to bound memory for the most commented video.
        for start in range(0, REPEATS, 50):
            end = min(start + 50, REPEATS)
            indices = rng.integers(len(counts), size=(end - start, len(counts)))
            totals[start:end, ids.index(cid)] += counts[indices].sum(axis=1)

    hits, known = np.split(totals, 2, axis=2)
    if (known == 0).any():
        raise ValueError("A resampled case has no known labels for a topic.")
    return hits / known


def video_subsets(posts: pd.DataFrame, omit_one: bool) -> Iterable[Matrix]:
    """Vary the selected videos while retaining all twelve cases.

    Args:
        posts: Matched comments in the full investigation sample.
        omit_one: Omit each video in turn if true, otherwise enumerate all
            choices of a single video per case.

    Yields:
        Float64 rates [cases, topics], sorted by case code.
    """
    if omit_one:
        for video in posts.video.unique():
            remaining = posts.loc[posts.video != video]
            yield remaining.groupby("cid")[TOPICS].mean().to_numpy()
        return

    rates = posts.groupby(["cid", "video"])[TOPICS].mean().reset_index()
    choices = [group.index for _, group in rates.groupby("cid")]
    matrix = rates[TOPICS].to_numpy()
    for selection in product(*choices):
        yield matrix[list(selection)]


def recovery(
    main: Hierarchy,
    samples: Iterable[Matrix],
) -> tuple[dict[str, int], dict[int, int], int]:
    """Count exact branch and partition matches against the full main tree.

    Args:
        main: Reference hierarchy on all videos.
        samples: Float64 rate matrices [cases, topics] in reference order.

    Returns:
        Branch counts, partition counts by k and number of refits.
    """
    counts: Counter[str] = Counter()
    matches: Counter[int] = Counter()
    runs = 0
    for rates in samples:
        merges = linkage(rates, method=MAIN[2], metric=MAIN[1])
        tree = Hierarchy.build(main.ids, merges)
        counts.update(tree.branches)
        matches.update(k for k in CUTS if main.cuts[k] == tree.cuts[k])
        runs += 1
    return {key: counts[key] for key in main.branches}, dict(matches), runs


def stability(
    posts: pd.DataFrame,
    main: Hierarchy,
    membership: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Distinguish stability of branches from that of the whole partition.

    Args:
        posts: Full matched investigation sample.
        main: Tree shown in the report.
        membership: Boolean table [methods, non-root main branches].

    Returns:
        Branch support and full-cut recovery tables. Counts use the denominators
        recorded in the corresponding runs columns.
    """
    branches = membership.sum().rename("methods").to_frame()
    branches.index.name = "branch"
    branches.insert(0, "height", main.merges[:-1, 2])
    for level in membership.index.names:
        by_factor = membership.groupby(level=level).sum().T
        branches = branches.join(by_factor.add_prefix(f"{level}_"))

    cuts = pd.DataFrame(index=pd.Index(CUTS, name="k"))
    designs = {
        "threads": bootstrap_profiles(posts, main.ids),
        "omit_video": video_subsets(posts, omit_one=True),
        "one_per_case": video_subsets(posts, omit_one=False),
    }
    for name, samples in designs.items():
        counts, matches, runs = recovery(main, samples)
        branches[name] = pd.Series(counts)
        cuts[name] = [matches.get(k, 0) for k in CUTS]
        branches[f"{name}_runs"] = runs
        cuts[f"{name}_runs"] = runs
    return branches, cuts


INK = "#19334A"
TEAL = "#006F6C"
OCHRE = "#A4481A"
MUTED = "#486276"
RULE = "#C8D9DF"
WIDTH = 520
HIGHLIGHTS = {"JV NT TB": OCHRE, "MG RH TH": TEAL}
TOPIC_LABELS = (
    ("关怀", "哀悼"), ("责任", "审视"), ("执法", "司法"), ("族裔", "议题"),
    ("媒体", "关注"), ("集体", "行动"), ("政治", "制度"), ("公共", "安全"),
)
Point = tuple[float, float]
Style = tuple[float, str, str, str]  # Point size, color, font name, alignment.


def register_fonts() -> None:
    """Embed macOS Heiti SC, or the TrueType faces selected via environment."""
    for name, weight in (("SC", "Light"), ("SCBold", "Medium")):
        override = os.getenv(f"CLUSTER_FONT_{weight.upper()}")
        path = Path(override or f"/System/Library/Fonts/STHeiti {weight}.ttc")
        if not path.is_file():
            raise FileNotFoundError(
                f"Set CLUSTER_FONT_{weight.upper()} to a Chinese TrueType font. "
                f"File missing: {path}"
            )
        face = TTFont(name, str(path), subfontIndex=0 if override else 1)
        pdfmetrics.registerFont(face)


class Panel:
    """Draw the tree and heatmap in points from the top left."""

    def __init__(self, height: int) -> None:
        self.height = height
        self.drawing = Drawing(WIDTH, height)

    def text(
        self,
        at: Point,
        value: str,
        style: Style,
    ) -> None:
        """Place text, rejecting lines that would extend past the panel.

        Args:
            at: Horizontal anchor and baseline in points from top left.
            value: Single line of text.
            style: Size, color, font and horizontal alignment.

        Returns:
            None. Adds one vector text object to the drawing.
        """
        size, color, font, anchor = style
        width = pdfmetrics.stringWidth(value, font, size)
        left = at[0] - width * {"start": 0, "end": 1, "middle": 0.5}[anchor]
        if left < -0.5 or left + width > WIDTH + 0.5:
            raise ValueError(f"Text outside panel at {at}: {value}")
        self.drawing.add(String(
            at[0],
            self.height - at[1],
            value,
            fontName=font,
            fontSize=size,
            fillColor=HexColor(color),
            textAnchor=anchor,
        ))

    def line(
        self,
        start: Point,
        end: Point,
        pen: tuple[str, float] = (RULE, 0.6),
    ) -> None:
        segment = Line(
            start[0],
            self.height - start[1],
            end[0],
            self.height - end[1],
            strokeColor=HexColor(pen[0]),
            strokeWidth=pen[1],
        )
        self.drawing.add(segment)

    def rect(self, bounds: tuple[float, ...], color: str) -> None:
        x, y, width, height = bounds
        box = Rect(
            x,
            self.height - y - height,
            width,
            height,
            fillColor=HexColor(color),
            strokeColor=None,
        )
        self.drawing.add(box)


def draw_tree(panel: Panel, main: Hierarchy, rows: dict[str, int]) -> None:
    """Draw all eleven joins with an untruncated linear distance axis.

    Args:
        panel: Vector drawing shared by the SVG and report.
        main: Main hierarchy in optimally rotated leaf order.
        rows: Case codes mapped to vertical centers in points.

    Returns:
        None. Adds tree edges, a reference cut and a scale to the panel.
    """
    def x_at(distance: float) -> float:
        return 163 - 190 * distance

    panel.text((0, 13), "合并高度", (9, INK, "SCBold", "start"))
    for tick in np.arange(0, 0.81, 0.2):
        x = x_at(tick)
        panel.line((x, 41), (x, 326), ("#E1EBED", 0.45))
        label = f"{tick:.1f}" if tick else "0"
        panel.text((x, 35), label, (8, MUTED, "Helvetica", "middle"))

    # All heights strictly between the sixth and seventh merge give six groups.
    cut = float(main.merges[5:7, 2].mean())
    if main.merges[-1, 2] > 0.8:
        raise ValueError("The selected tree exceeds the figure's 0.8 axis limit.")
    for y in range(41, 326, 6):
        panel.line((x_at(cut), y), (x_at(cut), y + 3), (MUTED, 0.8))
    panel.text((x_at(cut), 13), "六类切线", (8.3, MUTED, "SC", "middle"))

    nodes = [(x_at(0), rows[cid], {cid}) for cid in main.ids]
    for a, b, distance, _ in main.merges:
        left, right = nodes[int(a)], nodes[int(b)]
        members = left[2] | right[2]
        color = next(
            (ink for key, ink in HIGHLIGHTS.items() if members <= set(key.split())),
            MUTED,
        )
        pen = (color, 1.65 if color != MUTED else 1.05)
        x = x_at(distance)
        panel.line((x, left[1]), (x, right[1]), pen)
        for child in (left, right):
            panel.line((x, child[1]), (child[0], child[1]), pen)
        nodes.append((x, (left[1] + right[1]) / 2, members))


def dendrogram(main: Hierarchy, cases: pd.DataFrame) -> Drawing:
    """Align leaf labels and topic percentages with the full dendrogram.

    Args:
        main: Reference tree and case identifiers.
        cases: Names, background and eight pooled topic rates indexed by case.

    Returns:
        A vector figure with a common 0 to 45 percent color scale.
    """
    panel = Panel(337)
    panel.rect((0, 0, WIDTH, 337), "#FFFFFF")
    order = [main.ids[i] for i in leaves_list(main.merges)]
    rows = {cid: 57 + i * 23 for i, cid in enumerate(order)}
    draw_tree(panel, main, rows)
    panel.text((171, 13), "案件与受害者", (9, INK, "SCBold", "start"))
    panel.text((296, 13), "议题提及率（%）", (9, INK, "SCBold", "start"))
    for x, label in ((171, "代号"), (192, "姓名"), (269, "族裔")):
        panel.text((x, 35), label, (8, MUTED, "SC", "start"))
    for j, labels in enumerate(TOPIC_LABELS):
        for line, label in enumerate(labels):
            position = (310 + j * 28, 27 + line * 10)
            panel.text(position, label, (8, MUTED, "SC", "middle"))

    colors = {cid: ink for key, ink in HIGHLIGHTS.items() for cid in key.split()}
    for cid, y in rows.items():
        ink = colors.get(cid, INK)
        row = cases.loc[cid]
        panel.text((171, y + 3), cid, (9, ink, "Helvetica-Bold", "start"))
        panel.text((192, y + 3), row.victim, (7.9, INK, "Helvetica", "start"))
        panel.text((279, y + 3), row.background, (8, MUTED, "SC", "middle"))
        for j, topic in enumerate(TOPICS):
            rate = 100 * row[topic]
            shade = linearlyInterpolatedColor(
                HexColor("#F4F8FA"),
                HexColor("#14567D"),
                0,
                45,
                min(45, rate),
            )
            x = 296 + 28 * j
            panel.rect((x + 0.6, y - 10, 26.8, 20), shade.hexval())
            text_color = "#FFFFFF" if rate >= 27 else INK
            style = (8.4, text_color, "Helvetica", "middle")
            panel.text((x + 14, y + 3), f"{rate:.1f}", style)
    return panel.drawing


def export_chart(chart: Drawing) -> None:
    """Save the vector tree in PDF for LaTeX and SVG for inline viewing.

    Args:
        chart: Full tree with metadata and the aligned topic heatmap.

    Returns:
        None. Writes both formats under output/tables/clustering.
    """
    figure = TABLES / "dendrogram.pdf"
    canvas = Canvas(str(figure), pagesize=(chart.width, chart.height), invariant=1)
    canvas.setTitle("12 起案件的层次聚类")
    renderPDF.draw(
        chart,
        canvas,
        0,
        0,
    )
    canvas.showPage()
    canvas.save()

    svg = renderSVG.drawToString(chart)
    svg = svg.replace('width="520" height="337"', 'width="1300" height="842.5"', 1)
    svg = svg.replace("<title>...</title>", "<title>12 起案件的层次聚类</title>")
    description = "发言等权，相关距离，平均连接。右侧为议题提及率。"
    svg = svg.replace("<desc>...</desc>", f"<desc>{description}</desc>")
    family = "PingFang SC, Noto Sans CJK SC, sans-serif"
    svg = svg.replace("SCBold;", f"{family};font-weight:bold;")
    svg = svg.replace("font-family: SC;", f"font-family: {family};")
    svg = svg.replace("Helvetica-Bold;", "Helvetica, Arial, sans-serif;font-weight:bold;")
    svg = svg.replace("Helvetica;", "Helvetica, Arial, sans-serif;")
    (TABLES / "dendrogram.svg").write_text(svg, encoding="utf-8")


def report_numbers(
    rates: dict[str, pd.DataFrame],
    branches: pd.DataFrame,
    cuts: pd.DataFrame,
    scores: pd.DataFrame,
) -> str:
    """Fill the LaTeX report's numerical macros and selected branch table.

    Args:
        rates: Per-topic case profiles by weighting method.
        branches: Counts for main-tree subgroups by study design.
        cuts: Diagnostics for all methods and k values.
        scores: Main model diagnostics joined to resampling counts.

    Returns:
        UTF-8 LaTeX source with unrounded calculations formatted for display.
    """
    first, second = [
        100 * rates["post"].loc[group.split()].mean() for group in HIGHLIGHTS
    ]
    six = scores.loc[6]
    ari = cuts.loc[cuts.k == 3, "ethnicity_ari"]
    trio = branches.loc["JV NT TB"]
    media_pair = branches.loc["IZ NW"]
    justice_pair = branches.loc["JL RY"]
    values = {
        "SafetyA": f"{first.safety:.1f}",
        "SafetyB": f"{second.safety:.1f}",
        "JusticeA": f"{first.justice:.1f}",
        "JusticeB": f"{second.justice:.1f}",
        "PoliticsA": f"{first.politics:.1f}",
        "PoliticsB": f"{second.politics:.1f}",
        "IdentityA": f"{first.identity:.1f}",
        "IdentityB": f"{second.identity:.1f}",
        "ScrutinyJN": f"{100 * rates['post'].at['JN', 'victim_scrutiny']:.1f}",
        "ScrutinyRY": f"{100 * rates['post'].at['RY', 'victim_scrutiny']:.1f}",
        "SilhouetteSix": f"{six.silhouette:.3f}",
        "RepeatSix": f"{100 * six.threads / six.threads_runs:.1f}",
        "CountSix": str((cuts.loc[cuts.k == 6, 'partition'] == six.partition).sum()),
        "TogetherSingle": f"{trio.linkage_single:.0f}",
        "TogetherComplete": f"{trio.linkage_complete:.0f}",
        "TogetherAverage": f"{trio.linkage_average:.0f}",
        "NtTbCount": f"{branches.at['NT TB', 'methods']:.0f}",
        "JlRyRepeat": f"{100 * justice_pair.threads / justice_pair.threads_runs:.1f}",
        "PairVideo": f"{media_pair.proxy_video:.0f}",
        "PairPost": f"{media_pair.proxy_post:.0f}",
        "NwVideo": f"{100 * rates['video'].at['NW', 'identity']:.1f}",
        "NwPost": f"{100 * rates['post'].at['NW', 'identity']:.1f}",
        "AriMin": f"{ari.min():.3f}",
        "AriMax": f"{ari.max():.3f}",
        "AriMedian": f"{ari.median():.3f}",
    }
    lines = [r"% Generated by analysis/case_clustering.py"]
    for key, value in values.items():
        lines.append(rf"\newcommand{{\{key}}}{{{value}}}")

    lines.append(r"\newcommand{\BranchRows}{%")
    for key in ("JV NT TB", "MG RH TH", "IZ NW", "JL RY", "NT TB"):
        row = branches.loc[key]
        label = "、".join(key.split())
        lines.append(
            f"{label} & {row.methods:.0f}/45 & "
            f"{row.omit_video:.0f}/{row.omit_video_runs:.0f} & "
            rf"{100 * row.threads / row.threads_runs:.1f}\% & "
            rf"{100 * row.one_per_case / row.one_per_case_runs:.1f}\% \\"
        )
    return "\n".join([*lines, "}", ""])


def compile_report() -> None:
    """Compile the project template twice and keep all auxiliary files temporary."""
    source = PDF.with_suffix(".tex")
    with tempfile.TemporaryDirectory(prefix="case-clustering-") as folder:
        command = [
            "lualatex",
            "-halt-on-error",
            "-interaction=nonstopmode",
            f"-output-directory={folder}",
            source.name,
        ]
        for _ in range(2):
            run = subprocess.run(
                command,
                cwd=source.parent,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            if run.returncode:
                raise RuntimeError(f"LuaLaTeX compilation failed:\n{run.stdout[-2000:]}")
        log = (Path(folder) / source.with_suffix(".log").name).read_text()
        issues = ("Overfull", "Missing character", "undefined references")
        for line in log.splitlines():
            if any(issue in line for issue in issues):
                print(line)
        shutil.copyfile(Path(folder) / PDF.name, PDF)


def main() -> None:
    """Rebuild the pooled case analysis, comparison tables and Chinese report."""
    posts = read_posts(ROOT)
    rates = profiles(posts)
    info = case_metadata(rates[MAIN[0]].index.tolist())
    tree, cuts, membership = fit_grid(rates, info)
    branches, recovery_counts = stability(posts, tree, membership)
    chosen = cuts.set_index(["proxy", "distance", "linkage"]).loc[MAIN]
    scores = chosen.set_index("k").join(recovery_counts)

    TABLES.mkdir(parents=True, exist_ok=True)
    tables = {
        "profiles": pd.concat(rates, names=["proxy", "cid"]).reset_index(),
        "branches": branches.reset_index(),
        "cuts": cuts,
        "main_cuts": scores.reset_index(),
    }
    for name, frame in tables.items():
        frame.to_csv(
            TABLES / f"{name}.csv",
            index=False,
            encoding="utf-8-sig",
            float_format="%.8f",
        )

    register_fonts()
    export_chart(dendrogram(tree, info.join(rates[MAIN[0]])))
    numbers = report_numbers(
        rates,
        branches,
        cuts,
        scores,
    )
    (TABLES / "results.tex").write_text(numbers, encoding="utf-8")
    compile_report()
    print(scores[["partition", "silhouette", "threads"]].to_string())
    print(PDF)


if __name__ == "__main__":
    main()

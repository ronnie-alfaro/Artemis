from __future__ import annotations

from io import BytesIO
from math import ceil

from app.domain.chart_reply import ChartReply

COLORS = ("#7152b5", "#157d83", "#a44e20", "#286ab1")


def render_chart(chart: ChartReply) -> bytes:
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    figure = Figure(figsize=(7.2, 4.8), dpi=150, layout="constrained", facecolor="#fbfaff")
    canvas = FigureCanvasAgg(figure)
    ax = figure.subplots()
    ax.set_facecolor("#fbfaff")
    ax.set_title(chart.title, fontsize=17, fontweight="bold", pad=14, parse_math=False)
    ax.set_xlabel(chart.x_label, parse_math=False)
    ax.set_ylabel(chart.y_label, parse_math=False)
    ax.grid(axis="y", alpha=0.2)
    ax.set_axisbelow(True)
    ax.spines[["top", "right", "left"]].set_visible(False)
    positions = list(range(len(chart.labels)))
    bar_width = 0.8 / len(chart.series)

    for index, series in enumerate(chart.series):
        color = COLORS[index]
        if chart.kind == "bar":
            offset = (index - (len(chart.series) - 1) / 2) * bar_width
            ax.bar([x + offset for x in positions], series.values, bar_width, color=color)
        else:
            ax.plot(positions, series.values, marker="o", linewidth=2, color=color)
    if len(chart.series) > 1:
        legend = ax.legend([series.label for series in chart.series], loc="best", fontsize=9)
        for label in legend.get_texts():
            label.set_parse_math(False)

    step = ceil(len(positions) / 8)
    ticks = positions[::step]
    labels = [chart.labels[index] for index in ticks]
    rotate = len(labels) > 5 or any(len(label) > 12 for label in labels)
    ax.set_xticks(
        ticks, labels, rotation=30 if rotate else 0, ha="right" if rotate else "center",
        parse_math=False, fontsize=9,
    )
    with BytesIO() as output:
        canvas.print_png(output)  # type: ignore[no-untyped-call]
        return output.getvalue()

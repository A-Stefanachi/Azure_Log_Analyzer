"""Matplotlib chart generators for Excel report embedding."""

from io import BytesIO

import matplotlib
import matplotlib.pyplot as plt
import numpy as np

from log_analyzer.classes import PipelineCost, PipelineKPI, PipelineRisk

matplotlib.use("Agg")

# Consistent style
_ACCENT = "#4472C4"
_GREEN = "#63BE7B"
_YELLOW = "#FFEB84"
_RED = "#F8696B"
_LIGHT_GRAY = "#F2F2F2"
_DPI = 150


def _save_to_buffer(fig: plt.Figure) -> BytesIO:
    """Save a matplotlib figure to a BytesIO PNG buffer.

    Args:
        fig: Matplotlib figure to save.

    Returns:
        BytesIO buffer containing the PNG image.
    """
    buf = BytesIO()
    fig.savefig(buf, format="png", dpi=_DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    buf.seek(0)
    return buf


def _severity_color(rate: float) -> str:
    """Return green/yellow/red based on failure rate severity."""
    if rate > 0.50:
        return _RED
    if rate > 0.10:
        return _YELLOW
    return _GREEN


def create_failure_rate_chart(kpis: list[PipelineKPI]) -> BytesIO:
    """Horizontal bar chart of top 15 pipelines by failure rate.

    Args:
        kpis: List of pipeline KPIs.

    Returns:
        PNG buffer.
    """
    fig, ax = plt.subplots(figsize=(10, 6))

    if not kpis:
        ax.text(
            0.5,
            0.5,
            "No data available",
            ha="center",
            va="center",
            fontsize=14,
            color="gray",
            transform=ax.transAxes,
        )
        ax.set_title("Top 15 Pipelines by Failure Rate", fontsize=13, fontweight="bold")
        ax.set_axis_off()
        return _save_to_buffer(fig)

    sorted_kpis = sorted(kpis, key=lambda k: k.failed_rate, reverse=True)[:15]
    names = [k.name[:35] for k in sorted_kpis]
    rates = [k.failed_rate * 100 for k in sorted_kpis]
    colors = [_severity_color(k.failed_rate) for k in sorted_kpis]

    y_pos = np.arange(len(names))
    ax.barh(y_pos, rates, color=colors, edgecolor="white", height=0.7)
    ax.set_yticks(y_pos)
    ax.set_yticklabels(names, fontsize=8)
    ax.invert_yaxis()
    ax.set_xlabel("Failure Rate (%)", fontsize=10)
    ax.set_title("Top 15 Pipelines by Failure Rate", fontsize=13, fontweight="bold")
    ax.set_xlim(0, max(rates) * 1.15 if rates else 100)

    for i, rate in enumerate(rates):
        ax.text(rate + 0.5, i, f"{rate:.1f}%", va="center", fontsize=8)

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    return _save_to_buffer(fig)


def create_duration_comparison_chart(kpis: list[PipelineKPI]) -> BytesIO:
    """Grouped bar chart showing P50/P90/P99 for top 10 longest pipelines.

    Args:
        kpis: List of pipeline KPIs.

    Returns:
        PNG buffer.
    """
    fig, ax = plt.subplots(figsize=(10, 6))

    if not kpis:
        ax.text(
            0.5,
            0.5,
            "No data available",
            ha="center",
            va="center",
            fontsize=14,
            color="gray",
            transform=ax.transAxes,
        )
        ax.set_title(
            "Duration Comparison — Top 10 Longest", fontsize=13, fontweight="bold"
        )
        ax.set_axis_off()
        return _save_to_buffer(fig)

    sorted_kpis = sorted(kpis, key=lambda k: k.avg_duration_min, reverse=True)[:10]
    names = [k.name[:30] for k in sorted_kpis]
    p50 = [k.p50_duration_min for k in sorted_kpis]
    p90 = [k.p90_duration_min for k in sorted_kpis]
    p99 = [k.p99_duration_min for k in sorted_kpis]

    x = np.arange(len(names))
    width = 0.25

    ax.bar(x - width, p50, width, label="P50", color=_ACCENT, alpha=0.85)
    ax.bar(x, p90, width, label="P90", color=_YELLOW, edgecolor="gray", linewidth=0.5)
    ax.bar(x + width, p99, width, label="P99", color=_RED, alpha=0.85)

    ax.set_xticks(x)
    ax.set_xticklabels(names, rotation=40, ha="right", fontsize=8)
    ax.set_ylabel("Duration (min)", fontsize=10)
    ax.set_title("Duration Comparison — Top 10 Longest", fontsize=13, fontweight="bold")
    ax.legend(fontsize=9)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    return _save_to_buffer(fig)


def create_sla_donut_chart(kpis: list[PipelineKPI]) -> BytesIO:
    """Donut chart showing overall SLA compliance vs. breaches.

    Args:
        kpis: List of pipeline KPIs.

    Returns:
        PNG buffer.
    """
    fig, ax = plt.subplots(figsize=(6, 6))

    total_executions = sum(k.sum_failed + k.sum_success for k in kpis)
    total_breaches = sum(k.sla_breach_count for k in kpis)
    # Clamp: breach count can exceed total when one trigger aggregates many runs
    compliant = max(total_executions - total_breaches, 0)

    if total_executions == 0:
        ax.text(
            0.5,
            0.5,
            "No data available",
            ha="center",
            va="center",
            fontsize=14,
            color="gray",
            transform=ax.transAxes,
        )
        ax.set_title("SLA Compliance Overview", fontsize=13, fontweight="bold")
        ax.set_axis_off()
        return _save_to_buffer(fig)

    sizes = [compliant, total_breaches]
    labels = [f"Compliant\n({compliant:,})", f"Breached\n({total_breaches:,})"]
    colors = [_GREEN, _RED]
    explode = (0, 0.05)

    wedges, texts, autotexts = ax.pie(
        sizes,
        labels=labels,
        colors=colors,
        explode=explode,
        autopct="%1.1f%%",
        startangle=90,
        pctdistance=0.78,
        wedgeprops={"width": 0.4, "edgecolor": "white", "linewidth": 2},
    )

    for autotext in autotexts:
        autotext.set_fontsize(11)
        autotext.set_fontweight("bold")

    ax.set_title("SLA Compliance Overview", fontsize=13, fontweight="bold", pad=20)
    fig.tight_layout()
    return _save_to_buffer(fig)


def create_peak_hour_chart(kpis: list[PipelineKPI]) -> BytesIO:
    """Vertical bar chart showing pipeline count per peak UTC hour.

    Args:
        kpis: List of pipeline KPIs.

    Returns:
        PNG buffer.
    """
    fig, ax = plt.subplots(figsize=(10, 5))

    if not kpis:
        ax.text(
            0.5,
            0.5,
            "No data available",
            ha="center",
            va="center",
            fontsize=14,
            color="gray",
            transform=ax.transAxes,
        )
        ax.set_title("Peak Hour Distribution (UTC)", fontsize=13, fontweight="bold")
        ax.set_axis_off()
        return _save_to_buffer(fig)

    hour_counts = [0] * 24
    for k in kpis:
        if k.peak_hour_utc is not None:
            hour_counts[k.peak_hour_utc] += 1

    hours = list(range(24))
    max_count = max(hour_counts) if any(hour_counts) else 1
    colors = [_RED if c == max_count and c > 0 else _ACCENT for c in hour_counts]

    ax.bar(hours, hour_counts, color=colors, edgecolor="white", width=0.8)
    ax.set_xticks(hours)
    ax.set_xticklabels([f"{h:02d}" for h in hours], fontsize=8)
    ax.set_xlabel("Hour (UTC)", fontsize=10)
    ax.set_ylabel("Number of Pipelines", fontsize=10)
    ax.set_title("Peak Hour Distribution (UTC)", fontsize=13, fontweight="bold")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    return _save_to_buffer(fig)


def create_volume_chart(kpis: list[PipelineKPI]) -> BytesIO:
    """Stacked horizontal bar showing succeeded/failed for top 10 by volume.

    Args:
        kpis: List of pipeline KPIs.

    Returns:
        PNG buffer.
    """
    fig, ax = plt.subplots(figsize=(10, 6))

    if not kpis:
        ax.text(
            0.5,
            0.5,
            "No data available",
            ha="center",
            va="center",
            fontsize=14,
            color="gray",
            transform=ax.transAxes,
        )
        ax.set_title(
            "Top 10 Pipelines by Execution Volume", fontsize=13, fontweight="bold"
        )
        ax.set_axis_off()
        return _save_to_buffer(fig)

    sorted_kpis = sorted(
        kpis, key=lambda k: k.sum_failed + k.sum_success, reverse=True
    )[:10]
    names = [k.name[:35] for k in sorted_kpis]
    succeeded = [k.sum_success for k in sorted_kpis]
    failed = [k.sum_failed for k in sorted_kpis]

    y_pos = np.arange(len(names))
    ax.barh(
        y_pos, succeeded, color=_GREEN, edgecolor="white", height=0.7, label="Succeeded"
    )
    ax.barh(
        y_pos,
        failed,
        left=succeeded,
        color=_RED,
        edgecolor="white",
        height=0.7,
        label="Failed",
    )

    ax.set_yticks(y_pos)
    ax.set_yticklabels(names, fontsize=8)
    ax.invert_yaxis()
    ax.set_xlabel("Executions", fontsize=10)
    ax.set_title("Top 10 Pipelines by Execution Volume", fontsize=13, fontweight="bold")
    ax.legend(loc="lower right", fontsize=9)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    return _save_to_buffer(fig)


def create_cluster_type_chart(kpis: list[PipelineKPI]) -> BytesIO:
    """Donut chart showing interactive vs. job cluster usage.

    Aggregates across all KPIs that have cluster_type populated (DBR only).

    Args:
        kpis: List of pipeline KPIs.

    Returns:
        PNG buffer.
    """
    fig, ax = plt.subplots(figsize=(6, 6))

    dbr_kpis = [k for k in kpis if k.cluster_type is not None]

    if not dbr_kpis:
        ax.text(
            0.5,
            0.5,
            "No cluster data available",
            ha="center",
            va="center",
            fontsize=14,
            color="gray",
            transform=ax.transAxes,
        )
        ax.set_title("Cluster Type Usage", fontsize=13, fontweight="bold")
        ax.set_axis_off()
        return _save_to_buffer(fig)

    total_runs = sum(k.sum_failed + k.sum_success for k in dbr_kpis)
    interactive_runs = sum(
        int((k.interactive_cluster_pct or 0) / 100 * (k.sum_failed + k.sum_success))
        for k in dbr_kpis
    )
    job_runs = total_runs - interactive_runs

    if total_runs == 0:
        ax.text(
            0.5,
            0.5,
            "No cluster data available",
            ha="center",
            va="center",
            fontsize=14,
            color="gray",
            transform=ax.transAxes,
        )
        ax.set_title("Cluster Type Usage", fontsize=13, fontweight="bold")
        ax.set_axis_off()
        return _save_to_buffer(fig)

    _ORANGE = "#FF8C00"
    sizes = [job_runs, interactive_runs]
    labels = [
        f"Job Cluster\n({job_runs:,})",
        f"Interactive\n({interactive_runs:,})",
    ]
    colors = [_GREEN, _ORANGE]
    explode = (0, 0.05)

    wedges, texts, autotexts = ax.pie(
        sizes,
        labels=labels,
        colors=colors,
        explode=explode,
        autopct="%1.1f%%",
        startangle=90,
        pctdistance=0.78,
        wedgeprops={"width": 0.4, "edgecolor": "white", "linewidth": 2},
    )

    for autotext in autotexts:
        autotext.set_fontsize(11)
        autotext.set_fontweight("bold")

    ax.set_title("Cluster Type Usage", fontsize=13, fontweight="bold", pad=20)
    fig.tight_layout()
    return _save_to_buffer(fig)


def create_risk_gauge_chart(risks: list[PipelineRisk]) -> BytesIO:
    """Semicircular gauge chart showing overall resource risk profile.

    The needle points to a composite score (40% max + 30% P90 + 30% mean)
    so that a few high-risk pipelines pull the gauge up instead of being
    averaged away by many low-risk ones.

    Args:
        risks: List of per-pipeline risk assessments.

    Returns:
        PNG buffer.
    """
    fig, ax = plt.subplots(figsize=(6, 3.5), subplot_kw={"projection": "polar"})

    if not risks:
        fig2, ax2 = plt.subplots(figsize=(6, 3.5))
        ax2.text(
            0.5,
            0.5,
            "No risk data available",
            ha="center",
            va="center",
            fontsize=14,
            color="gray",
            transform=ax2.transAxes,
        )
        ax2.set_title("Overall Risk Profile", fontsize=13, fontweight="bold")
        ax2.set_axis_off()
        plt.close(fig)
        return _save_to_buffer(fig2)

    # Composite score: blend max, P90, and mean so that a few Critical
    # pipelines pull the overall profile up instead of being averaged away.
    scores = sorted([r.risk_score for r in risks])
    max_score = float(scores[-1])
    p90_idx = max(0, int(len(scores) * 0.9) - 1)
    p90_score = float(scores[p90_idx])
    mean_score = sum(scores) / len(scores)
    overall_score = 0.4 * max_score + 0.3 * p90_score + 0.3 * mean_score

    # Map risk zones to arc segments (semicircle: pi to 0, left to right)
    # Zones: Low (1-4), Medium (5-9), High (10-15), Critical (16-25)
    zones = [
        ("Low", 4, _GREEN),
        ("Medium", 5, _YELLOW),
        ("High", 6, "#FFC000"),
        ("Critical", 10, _RED),
    ]
    total_range = sum(z[1] for z in zones)  # 25

    # Draw arc segments
    start = np.pi  # leftmost
    for label, span, color in zones:
        angle = (span / total_range) * np.pi
        theta = np.linspace(start, start - angle, 50)
        inner_r = 0.6
        outer_r = 1.0
        ax.fill_between(theta, inner_r, outer_r, color=color, alpha=0.85)

        # Zone label at midpoint
        mid_theta = start - angle / 2
        mid_r = (inner_r + outer_r) / 2
        ax.text(
            mid_theta,
            mid_r,
            label,
            ha="center",
            va="center",
            fontsize=8,
            fontweight="bold",
            color="white",
        )
        start -= angle

    # Needle: map overall_score (1-25) to angle (pi to 0)
    clamped = max(1.0, min(25.0, overall_score))
    needle_angle = np.pi - ((clamped - 1) / 24) * np.pi

    ax.plot([needle_angle, needle_angle], [0, 0.55], color="black", linewidth=2.5)
    ax.plot(needle_angle, 0.55, "o", color="black", markersize=6)
    ax.plot(needle_angle, 0, "o", color="black", markersize=8)

    # Determine overall level label
    if overall_score <= 4:
        overall_level = "Low"
    elif overall_score <= 9:
        overall_level = "Medium"
    elif overall_score <= 15:
        overall_level = "High"
    else:
        overall_level = "Critical"

    # Center text showing the score and level
    ax.text(
        np.pi / 2,
        0.15,
        f"{overall_score:.1f}",
        ha="center",
        va="center",
        fontsize=16,
        fontweight="bold",
    )
    ax.text(
        np.pi / 2,
        -0.1,
        overall_level,
        ha="center",
        va="center",
        fontsize=11,
        fontweight="bold",
        color="gray",
    )

    # Hide polar grid and limit to upper semicircle
    ax.set_ylim(0, 1.05)
    ax.set_thetamin(0)
    ax.set_thetamax(180)
    ax.set_axis_off()

    fig.suptitle("Overall Risk Profile", fontsize=13, fontweight="bold", y=0.98)
    fig.tight_layout()
    return _save_to_buffer(fig)


def generate_all_charts(
    kpis: list[PipelineKPI],
) -> list[tuple[str, BytesIO]]:
    """Generate all charts and return as (title, buffer) pairs.

    Args:
        kpis: List of pipeline KPIs.

    Returns:
        List of (title, BytesIO) tuples (6 if DBR cluster data present, else 5).
    """
    charts = [
        ("Failure Rate — Top 15", create_failure_rate_chart(kpis)),
        ("Duration Comparison — Top 10", create_duration_comparison_chart(kpis)),
        ("SLA Compliance Overview", create_sla_donut_chart(kpis)),
        ("Peak Hour Distribution", create_peak_hour_chart(kpis)),
        ("Execution Volume — Top 10", create_volume_chart(kpis)),
    ]

    # Only add cluster chart when DBR cluster data is present
    has_cluster_data = any(k.cluster_type is not None for k in kpis)
    if has_cluster_data:
        charts.append(("Cluster Type Usage", create_cluster_type_chart(kpis)))

    return charts


def create_cost_distribution_chart(
    costs: list[PipelineCost], currency: str = "USD"
) -> BytesIO:
    """Create a horizontal stacked bar chart showing useful vs wasted cost per pipeline.

    Top 15 pipelines by estimated cost are shown. Each bar is split into
    useful spend (green) and wasted spend (red).

    Args:
        costs: List of PipelineCost instances.
        currency: Currency label for the axis.

    Returns:
        BytesIO buffer containing the PNG image.
    """
    sorted_costs = sorted(costs, key=lambda c: c.estimated_cost, reverse=True)[:15]
    sorted_costs.reverse()  # Bottom-to-top for horizontal bar

    if not sorted_costs:
        fig, ax = plt.subplots(figsize=(10, 4), dpi=_DPI)
        ax.text(0.5, 0.5, "No cost data", ha="center", va="center", fontsize=14)
        ax.axis("off")
        buf = _save_to_buffer(fig)
        plt.close(fig)
        return buf

    names = [c.name[:40] for c in sorted_costs]
    useful = [c.estimated_cost - c.wasted_cost for c in sorted_costs]
    wasted = [c.wasted_cost for c in sorted_costs]

    fig, ax = plt.subplots(figsize=(12, max(4, len(names) * 0.45)), dpi=_DPI)

    y_pos = np.arange(len(names))
    bar_height = 0.6

    ax.barh(y_pos, useful, bar_height, label="Useful Spend", color=_GREEN)
    ax.barh(y_pos, wasted, bar_height, left=useful, label="Wasted Spend", color=_RED)

    ax.set_yticks(y_pos)
    ax.set_yticklabels(names, fontsize=8)
    ax.set_xlabel(f"Estimated Cost ({currency})", fontsize=10)
    ax.set_title(
        f"Cost Distribution — Top 15 ({currency})", fontsize=13, fontweight="bold"
    )
    ax.legend(loc="lower right", fontsize=9)
    ax.grid(axis="x", alpha=0.3)

    fig.tight_layout()
    buf = _save_to_buffer(fig)
    plt.close(fig)
    return buf

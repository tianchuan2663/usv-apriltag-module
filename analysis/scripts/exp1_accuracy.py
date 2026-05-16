"""
实验一: AprilTag 测距精度分析
用法:
  python exp1_accuracy.py                              # 自动选取最新标定 CSV
  python exp1_accuracy.py ../data/calibration/xxx.csv  # 指定文件
输出: analysis/figures/exp1_accuracy/ 下的 PNG 图表
"""

import sys, os
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _style import (
    apply_style, save_fig, add_panel_label, get_output_dir,
    load_calib_csv, remove_outliers, find_latest,
    CALIB_DIR, EXP_DIRS, K_FINAL,
    C_DIST, C_DIST_L, C_REF, C_FILL, CAT_COLORS, PALETTE,
)

apply_style(font_size=9, axes_lw=0.8)


# ═══════════════════════════════════════════════════════
#  统计计算
# ═══════════════════════════════════════════════════════
def compute_stats(data):
    """data = dict of arrays. Returns list of stat dicts, one per distance."""
    dists_all = data["dist_mm"]
    stats = []
    for dist in sorted(np.unique(dists_all)):
        m = dists_all == dist
        err = data["error_mm"][m]
        tz = data["tz_raw"][m]
        k = data["k_value"][m]
        d_m = data["d_measured"][m]
        stats.append({
            "dist_mm": dist, "n": int(m.sum()),
            "tz_mean": tz.mean(), "tz_std": tz.std(),
            "tz_min": tz.min(), "tz_max": tz.max(),
            "d_mean": d_m.mean(),
            "err_mean": err.mean(), "err_std": err.std(),
            "err_abs_max": np.abs(err).max(),
            "err_pct": err.mean() / dist * 100,
            "k_mean": k.mean(), "k_std": k.std(),
        })
    return stats


def _sdf(stats, key):
    """Extract array from stats list."""
    return np.array([s[key] for s in stats])


def print_table(stats):
    print("\n" + "=" * 88)
    print("  测距精度统计 (K = {})".format(K_FINAL))
    print("=" * 88)
    fmt = "{:>7.0f} {:>5.0f} {:>8.4f} {:>8.4f} {:>9.1f} {:>+8.1f} {:>7.2f} {:>7.1f} {:>+7.2f}%"
    print("{:>7s} {:>5s} {:>8s} {:>8s} {:>9s} {:>8s} {:>7s} {:>7s} {:>8s}".format(
        "距离mm", "帧数", "Tz均值", "Tz_σ", "D均值", "误差μ", "误差σ", "最大误", "误差%"))
    print("-" * 88)
    for r in stats:
        print(fmt.format(r["dist_mm"], r["n"], r["tz_mean"], r["tz_std"],
                         r["d_mean"], r["err_mean"], r["err_std"], r["err_abs_max"], r["err_pct"]))
    print("=" * 88)
    pcts = np.array([abs(r["err_pct"]) for r in stats])
    worst = int(np.argmax(pcts))
    print("  全距离平均误差率: {:.2f}%  |  最大: {:.2f}% ({}mm)".format(
        pcts.mean(), pcts.max(), int(stats[worst]["dist_mm"])))


# ═══════════════════════════════════════════════════════
#  绘图函数
# ═══════════════════════════════════════════════════════
def fig_overview(data, stats, OUT_DIR):
    """综合四子图 (论文主图)"""
    fig = plt.figure(figsize=(8.5, 7.0))
    gs = GridSpec(2, 2, figure=fig, hspace=0.55, wspace=0.40)
    dists = _sdf(stats, "dist_mm")
    n_d = len(dists)

    # ── (a) Tz vs D 散点 + 拟合 ──
    ax = fig.add_subplot(gs[0, 0])
    add_panel_label(ax, "a")
    for idx, dist in enumerate(sorted(np.unique(data["dist_mm"]))):
        m = data["dist_mm"] == dist
        ax.scatter(data["tz_raw"][m], data["dist_mm"][m],
                   color=CAT_COLORS[idx % len(CAT_COLORS)],
                   s=10, alpha=0.35, linewidths=0)
    tz_line = np.linspace(0, data["tz_raw"].max() * 1.1, 200)
    ax.plot(tz_line, K_FINAL * tz_line, color=PALETTE["red_strong"],
            linewidth=1.8, linestyle="--",
            label="D = {} · |Tz|".format(K_FINAL))
    d_pred = K_FINAL * data["tz_raw"]
    ss_res = np.sum((data["dist_mm"] - d_pred) ** 2)
    ss_tot = np.sum((data["dist_mm"] - data["dist_mm"].mean()) ** 2)
    r2 = 1 - ss_res / ss_tot
    ax.text(0.04, 0.92, "R\u00b2 = {:.5f}".format(r2),
            transform=ax.transAxes, fontsize=8,
            bbox=dict(boxstyle="round,pad=0.3", fc="white", ec=C_REF, alpha=0.9))
    ax.set_xlabel("|Tz|")
    ax.set_ylabel("实际距离 (mm)")
    ax.legend(fontsize=7, loc="lower right")

    # ── (b) K 系数 ──
    ax = fig.add_subplot(gs[0, 1])
    add_panel_label(ax, "b")
    k_mean = _sdf(stats, "k_mean")
    k_std = _sdf(stats, "k_std")
    ax.bar(range(n_d), k_mean, width=0.6,
           color=CAT_COLORS[:n_d], edgecolor="black", linewidth=0.6)
    ax.errorbar(range(n_d), k_mean, yerr=k_std,
                fmt="none", ecolor="black", capsize=3, linewidth=0.8)
    ax.axhline(K_FINAL, color=PALETTE["red_strong"], linewidth=1.2,
               linestyle="--", label="K = {}".format(K_FINAL))
    k_range = k_mean.max() - k_mean.min()
    ax.set_ylim(k_mean.min() - k_range * 1.2, k_mean.max() + k_range * 2.5)
    for i, v in enumerate(k_mean):
        y_off = k_std[i] + k_range * (0.35 if i % 2 == 0 else 0.15)
        ax.text(i, v + y_off, "{:.2f}".format(v),
                ha="center", fontsize=6, fontweight="bold", rotation=60)
    ax.set_xticks(range(n_d))
    ax.set_xticklabels([str(int(d)) for d in dists], fontsize=6, rotation=45, ha="right")
    ax.set_xlabel("距离 (mm)")
    ax.set_ylabel("K 系数")
    ax.legend(fontsize=7)

    # ── (c) 绝对误差 ──
    ax = fig.add_subplot(gs[1, 0])
    add_panel_label(ax, "c")
    em = _sdf(stats, "err_mean")
    es = _sdf(stats, "err_std")
    ax.errorbar(dists, em, yerr=es,
                fmt="o-", color=C_DIST, capsize=4, linewidth=1.8,
                markersize=6, markerfacecolor="white", markeredgewidth=1.5)
    ax.fill_between(dists, em - es, em + es, color=C_FILL, alpha=0.25)
    ax.axhline(0, color=C_REF, linewidth=0.8, linestyle="-")
    for d, e in zip(dists, em):
        ax.annotate("{:+.1f}".format(e), (d, e),
                    textcoords="offset points", xytext=(6, 8),
                    fontsize=7, color=PALETTE["neutral_dark"])
    ax.set_xlabel("实际距离 (mm)")
    ax.set_ylabel("绝对误差 (mm)")

    # ── (d) 相对误差 ──
    ax = fig.add_subplot(gs[1, 1])
    add_panel_label(ax, "d")
    pcts = _sdf(stats, "err_pct")
    colors = [PALETTE["green_ok"] if abs(p) < 1
              else PALETTE["gold"] if abs(p) < 3
              else PALETTE["red_err"] for p in pcts]
    ax.bar(range(n_d), pcts, width=0.6, color=colors,
           edgecolor="black", linewidth=0.6)
    pct_range = max(abs(pcts.max()), abs(pcts.min()))
    for i, p in enumerate(pcts):
        if p >= 0:
            y_off = pct_range * (0.12 if i % 2 == 0 else 0.06)
            ax.text(i, p + y_off, "{:+.2f}%".format(p),
                    ha="center", va="bottom", fontsize=5.5, fontweight="bold", rotation=60)
        else:
            y_off = pct_range * (0.12 if i % 2 == 0 else 0.06)
            ax.text(i, p - y_off, "{:+.2f}%".format(p),
                    ha="center", va="top", fontsize=5.5, fontweight="bold", rotation=60)
    ax.axhline(0, color=C_REF, linewidth=0.8)
    ax.set_xticks(range(n_d))
    ax.set_xticklabels([str(int(d)) for d in dists], fontsize=6, rotation=45, ha="right")
    ax.set_xlabel("距离 (mm)")
    ax.set_ylabel("相对误差 (%)")
    y_pad = pct_range * 0.6
    ax.set_ylim(min(pcts.min() - y_pad, -0.5), max(pcts.max() + y_pad, 0.5))

    save_fig(fig, "fig1_overview", OUT_DIR)


def fig_error_hist(data, OUT_DIR):
    """各距离误差分布直方图"""
    distances = sorted(np.unique(data["dist_mm"]))
    n = len(distances)
    cols = min(n, 4)
    rows = (n + cols - 1) // cols
    fig, axes = plt.subplots(rows, cols, figsize=(3.25 * cols, 2.75 * rows),
                             squeeze=False)
    fig._skip_tight = True
    for idx, dist in enumerate(distances):
        r, c = divmod(idx, cols)
        ax = axes[r][c]
        m = data["dist_mm"] == dist
        err = data["error_mm"][m]
        color = CAT_COLORS[idx % len(CAT_COLORS)]

        ax.hist(err, bins=20, color=color, alpha=0.8,
                edgecolor="black", linewidth=0.4)
        mu = err.mean()
        ax.axvline(mu, color=PALETTE["red_strong"], linewidth=1.2,
                   linestyle="--")
        ax.set_xlabel("误差 (mm)", fontsize=8)
        ax.set_ylabel("帧数", fontsize=8)
        ax.set_title("{}mm  \u03bc={:+.2f}, \u03c3={:.2f}, N={}".format(
                     int(dist), mu, err.std(), len(err)),
                     fontsize=9, fontweight="bold", loc="left", pad=8)
    for idx in range(n, rows * cols):
        r, c = divmod(idx, cols)
        axes[r][c].set_visible(False)
    fig.subplots_adjust(left=0.055, right=0.99, bottom=0.075, top=0.965,
                        wspace=0.28, hspace=0.52)
    save_fig(fig, "fig1_error_hist", OUT_DIR)



#  主函数
# ═══════════════════════════════════════════════════════
def main():
    csv_path = sys.argv[1] if len(sys.argv) > 1 else find_latest(CALIB_DIR, "calib_*.csv")
    if not csv_path or not os.path.isfile(csv_path):
        print("错误: 未找到标定 CSV 文件")
        sys.exit(1)

    print("分析文件: {}".format(csv_path))
    data = load_calib_csv(csv_path)
    dists = sorted(np.unique(data["dist_mm"]))
    print("加载: {} 帧, {} 个距离点 ({})".format(
        len(data["dist_mm"]), len(dists),
        ", ".join(str(int(d)) for d in dists)))

    planned = list(range(200, 1400, 100))
    missing = [d for d in planned if d not in dists]
    if missing:
        print("缺失: {}".format(", ".join("{}mm".format(d) for d in missing)))

    data = remove_outliers(data)
    stats = compute_stats(data)
    print_table(stats)

    OUT_DIR = get_output_dir(1, csv_path)
    print("\n生成图表 -> {}".format(OUT_DIR))
    fig_overview(data, stats, OUT_DIR)
    fig_error_hist(data, OUT_DIR)
    print("\n完成。")


if __name__ == "__main__":
    main()

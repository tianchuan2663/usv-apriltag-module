"""
实验五: 通信延迟分析
用法:
  python exp5_latency.py                             # 自动选取最新遥测 CSV
  python exp5_latency.py ../data/telemetry/xxx.csv   # 指定文件
输出: analysis/figures/exp5_latency/ 下的 PNG 图表

数据要求: 遥测 CSV，包含 rtt_ms 列 (PING/PONG RTT 数据)。
"""

import sys, os
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _style import (
    apply_style, save_fig, add_panel_label, get_output_dir,
    load_telemetry_csv, find_latest,
    TELEM_DIR, EXP_DIRS,
    C_RTT, C_REF, PALETTE, C_FILL,
)

apply_style()


def _extract_unique_rtt(data):
    """去重: PING 每 2s 一次, 但 rtt_ms 在每帧中重复上一次值。
    返回 (t_unique, rtt_unique) — 仅保留 rtt_ms 变化的时刻。"""
    rtt = data["rtt_ms"]
    t = data["elapsed_s"]
    valid = ~np.isnan(rtt)
    if not np.any(valid):
        return np.array([]), np.array([])
    t_v, rtt_v = t[valid], rtt[valid]
    # 保留首帧 + rtt 值发生变化的帧
    change = np.concatenate(([True], np.diff(rtt_v) != 0))
    return t_v[change], rtt_v[change]


def fig_latency_overview(data, OUT_DIR):
    """延迟总览 — 2 面板

    (a) RTT 时序曲线 (去重后的实际 PING/PONG 样本)
    (b) RTT 分布直方图 + CDF 叠加
    """
    t_u, rtt_u = _extract_unique_rtt(data)
    if len(rtt_u) < 5:
        print("  警告: RTT 有效样本不足 (<5), 跳过绘图")
        return

    mu = np.mean(rtt_u)
    sd = np.std(rtt_u)
    p50 = np.percentile(rtt_u, 50)
    p95 = np.percentile(rtt_u, 95)
    p99 = np.percentile(rtt_u, 99)

    fig = plt.figure(figsize=(7.5, 6.0))
    fig._skip_tight = True
    gs = GridSpec(2, 1, figure=fig, hspace=0.32,
                  height_ratios=[1.2, 1],
                  top=0.96, bottom=0.12, left=0.10, right=0.96)

    # ── (a) RTT 时序 ──
    ax_ts = fig.add_subplot(gs[0])
    add_panel_label(ax_ts, "a")
    ax_ts.plot(t_u, rtt_u, "o-", color=C_RTT, markersize=3,
               linewidth=0.8, alpha=0.7)
    ax_ts.axhline(mu, color=PALETTE["red_strong"], linewidth=1.0,
                  linestyle="--", alpha=0.7,
                  label="均值 = {:.0f} ms".format(mu))
    ax_ts.axhline(p95, color=PALETTE["gold"], linewidth=0.8,
                  linestyle=":", alpha=0.7,
                  label="P95 = {:.0f} ms".format(p95))
    ax_ts.fill_between(t_u, mu - sd, mu + sd,
                       color=C_RTT, alpha=0.08, label="±σ")
    ax_ts.set_xlabel("时间 (s)", fontsize=11)
    ax_ts.set_ylabel("RTT (ms)", fontsize=11)
    ax_ts.tick_params(labelsize=9)
    ax_ts.legend(fontsize=8.5, loc="upper right")

    # ── (b) RTT 分布 + CDF ──
    ax_hist = fig.add_subplot(gs[1])
    add_panel_label(ax_hist, "b")

    lo = max(0, np.floor(np.min(rtt_u) / 10) * 10 - 10)
    hi = np.ceil(np.max(rtt_u) / 10) * 10 + 10
    bins = np.arange(lo, hi + 1, 10)
    ax_hist.hist(rtt_u, bins=bins, color=C_RTT, alpha=0.55,
                 edgecolor="white", linewidth=0.5,
                )
    ax_hist.axvline(mu, color=PALETTE["red_strong"], linewidth=1.0,
                    linestyle="--", alpha=0.7)
    ax_hist.set_xlabel("RTT (ms)", fontsize=11)
    ax_hist.set_ylabel("次数 (N={})".format(len(rtt_u)), fontsize=11)
    ax_hist.tick_params(labelsize=9)

    # CDF 叠加 (右侧 y 轴)
    ax_cdf = ax_hist.twinx()
    sorted_rtt = np.sort(rtt_u)
    cdf = np.arange(1, len(sorted_rtt) + 1) / len(sorted_rtt)
    ax_cdf.step(sorted_rtt, cdf, where="post",
                color=PALETTE["blue_main"], linewidth=1.5, alpha=0.8)
    ax_cdf.set_ylabel("累积概率", fontsize=11, color=PALETTE["blue_main"])
    ax_cdf.tick_params(labelsize=9, colors=PALETTE["blue_main"])
    ax_cdf.set_ylim(0, 1.05)
    # P50/P95 标记
    for pct, val, ls in [(0.50, p50, ":"), (0.95, p95, "--")]:
        ax_cdf.hlines(pct, lo, val, colors=PALETTE["neutral_light"],
                      linewidth=0.6, linestyle=ls)
        ax_cdf.plot(val, pct, "o", color=PALETTE["red_strong"],
                    markersize=5, zorder=6)
        ax_cdf.annotate("P{:.0f}={:.0f}ms".format(pct * 100, val),
                        xy=(val, pct), xytext=(val + 15, pct - 0.06),
                        fontsize=8, color=PALETTE["red_strong"],
                        arrowprops=dict(arrowstyle="-", lw=0.5,
                                        color=PALETTE["neutral_mid"]))


    # ── 底部脚注 ──
    foot = ("μ={:.0f}ms, σ={:.0f}ms  |  "
            "P50={:.0f}ms, P95={:.0f}ms, P99={:.0f}ms  |  "
            "min={:.0f}ms, max={:.0f}ms").format(
                mu, sd, p50, p95, p99,
                np.min(rtt_u), np.max(rtt_u))
    fig.text(0.50, 0.01, foot, ha="center", va="bottom",
             fontsize=8.5, color=PALETTE["neutral_dark"])

    save_fig(fig, "fig5_latency_overview", OUT_DIR)


def print_latency_stats(data):
    t_u, rtt_u = _extract_unique_rtt(data)
    if len(rtt_u) < 1:
        print("\n  无 RTT 数据")
        return
    print("\nRTT 统计 (去重后 N={}):".format(len(rtt_u)))
    print("  mean={:.1f}ms, std={:.1f}ms".format(np.mean(rtt_u), np.std(rtt_u)))
    print("  P50={:.0f}ms, P95={:.0f}ms, P99={:.0f}ms".format(
        np.percentile(rtt_u, 50), np.percentile(rtt_u, 95), np.percentile(rtt_u, 99)))
    print("  min={:.0f}ms, max={:.0f}ms".format(np.min(rtt_u), np.max(rtt_u)))


def main():
    csv_path = sys.argv[1] if len(sys.argv) > 1 else find_latest(TELEM_DIR, "*.csv")
    if not csv_path or not os.path.isfile(csv_path):
        print("错误: 未找到遥测 CSV 文件")
        print("请在 {} 目录下放置遥测 CSV".format(TELEM_DIR))
        sys.exit(1)

    print("分析文件: {}".format(csv_path))
    data = load_telemetry_csv(csv_path)
    n_frames = len(data["elapsed_s"])
    rtt_all = data.get("rtt_ms", np.array([]))
    rtt_valid = rtt_all[~np.isnan(rtt_all)] if len(rtt_all) else np.array([])
    t_u, rtt_u = _extract_unique_rtt(data)
    print("加载: {} 帧, {:.1f}s, RTT 样本 {} 条 (去重)".format(
        n_frames, data["elapsed_s"].max(), len(rtt_u)))

    OUT_DIR = get_output_dir(5, csv_path)
    print("\n生成图表 -> {}".format(OUT_DIR))
    fig_latency_overview(data, OUT_DIR)
    print_latency_stats(data)
    print("\n完成。")


if __name__ == "__main__":
    main()

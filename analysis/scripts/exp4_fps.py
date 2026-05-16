"""
实验四: 帧率性能分析
用法:
  python exp4_fps.py                             # 自动选取最新遥测 CSV
  python exp4_fps.py ../data/telemetry/xxx.csv   # 指定文件
  python exp4_fps.py a.csv b.csv                 # 多文件对比
输出: analysis/figures/exp4_fps/ 下的 PNG 图表

数据要求: 遥测 CSV，包含不同条件下的 fps 数据。
"""

import sys, os
import numpy as np
import matplotlib.pyplot as plt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _style import (
    apply_style, save_fig, add_panel_label, get_output_dir,
    load_telemetry_csv, find_latest,
    TELEM_DIR, EXP_DIRS,
    C_FPS, C_DIST, C_REF, PALETTE, CAT_COLORS,
)

apply_style()


def _detect_fps_segments(data):
    """自动检测帧率测试的稳定段（如 LOCK近距离、LOST、LOCK远距离）"""
    t = data["elapsed_s"]
    lock = data.get("is_lock", np.ones(len(t), dtype=bool))
    d = data.get("d_mm", np.zeros(len(t)))
    fps = data.get("fps", np.full(len(t), np.nan))

    segments = []
    cur_state = lock[0]
    seg_start = 0
    for i in range(1, len(lock)):
        if lock[i] != cur_state:
            segments.append((seg_start, i - 1, cur_state))
            cur_state = lock[i]
            seg_start = i
    segments.append((seg_start, len(lock) - 1, cur_state))

    # 只保留超过 10s 的稳定段
    result = []
    for s_idx, e_idx, is_lock in segments:
        dur = t[e_idx] - t[s_idx]
        if dur < 10:
            continue
        seg_fps = fps[s_idx:e_idx + 1]
        seg_d = d[s_idx:e_idx + 1]
        valid_d = seg_d[seg_d > 0]
        avg_d = np.mean(valid_d) if len(valid_d) > 0 else 0
        if is_lock and avg_d < 600:
            label = "LOCK 近距离 ({:.0f}mm)".format(avg_d)
        elif is_lock:
            label = "LOCK 远距离 ({:.0f}mm)".format(avg_d)
        else:
            label = "LOST (无标签)"
        result.append({
            "label": label, "t": t[s_idx:e_idx + 1],
            "fps": seg_fps, "d": seg_d,
            "t0": t[s_idx], "t1": t[e_idx], "dur": dur,
        })
    return result


def fig_fps_overview(data, segments, OUT_DIR):
    """帧率性能总览 — 精简 2 面板

    (a) FPS 时序曲线 + 条件色带       (上)
    (b) 各条件帧率分布直方图叠加      (下)
    """
    from matplotlib.gridspec import GridSpec

    t = data["elapsed_s"]
    fps = data["fps"]
    valid = ~np.isnan(fps)

    seg_palette = [PALETTE["green_ok"], PALETTE["red_err"], PALETTE["blue_main"],
                   PALETTE["gold"], PALETTE["violet"], PALETTE["teal"]]

    fig = plt.figure(figsize=(7.5, 6.0))
    fig._skip_tight = True
    gs = GridSpec(2, 1, figure=fig, hspace=0.32,
                  height_ratios=[1.2, 1],
                  top=0.96, bottom=0.09, left=0.10, right=0.96)

    # ── (a) FPS 时序 + 条件色带 ──
    ax_ts = fig.add_subplot(gs[0])
    add_panel_label(ax_ts, "a")
    for i, seg in enumerate(segments):
        c = seg_palette[i % len(seg_palette)]
        ax_ts.axvspan(seg["t0"], seg["t1"], color=c, alpha=0.12, linewidth=0)
        mid_t = (seg["t0"] + seg["t1"]) / 2
        short_label = seg["label"].split(" (")[0]
        ax_ts.text(mid_t, np.nanmax(fps[valid]) + 0.6, short_label,
                   ha="center", va="bottom", fontsize=8, color=c,
                   fontweight="bold")
    ax_ts.plot(t[valid], fps[valid], color=PALETTE["neutral_dark"],
               linewidth=0.8, alpha=0.7)
    mean_fps = np.nanmean(fps[valid])
    ax_ts.axhline(mean_fps, color=PALETTE["red_strong"], linewidth=1.0,
                  linestyle="--", alpha=0.6,
                  label="整体均值 = {:.1f} fps".format(mean_fps))
    ax_ts.set_xlabel("时间 (s)", fontsize=11)
    ax_ts.set_ylabel("FPS", fontsize=11)
    ax_ts.tick_params(labelsize=9)
    ax_ts.legend(fontsize=9, loc="lower right")

    # ── (b) 各条件帧率分布直方图叠加 ──
    ax_hist = fig.add_subplot(gs[1])
    add_panel_label(ax_hist, "b")
    bp_data = [seg["fps"][~np.isnan(seg["fps"])] for seg in segments]
    all_fps = np.concatenate(bp_data)
    lo = np.floor(np.min(all_fps)) - 0.5
    hi = np.ceil(np.max(all_fps)) + 1.5
    bins = np.arange(lo, hi, 1)
    for i, (seg, d) in enumerate(zip(segments, bp_data)):
        c = seg_palette[i % len(seg_palette)]
        short = seg["label"].split(" (")[0]
        ax_hist.hist(d, bins=bins, color=c, alpha=0.45,
                     edgecolor="white", linewidth=0.5,
                     label="{} (μ={:.1f}, N={})".format(short, np.mean(d), len(d)))
    ax_hist.set_xlabel("FPS", fontsize=11)
    ax_hist.set_ylabel("帧数", fontsize=11)
    ax_hist.legend(fontsize=8.5)
    ax_hist.tick_params(labelsize=9)

    save_fig(fig, "fig4_fps_overview", OUT_DIR)


def print_fps_stats(fps, label=""):
    valid = fps[~np.isnan(fps)]
    print("  {}: mean={:.1f}, std={:.2f}, min={:.0f}, max={:.0f}, N={}".format(
        label, np.mean(valid), np.std(valid), np.min(valid), np.max(valid), len(valid)))


def main():
    if len(sys.argv) > 1:
        paths = sys.argv[1:]
    else:
        latest = find_latest(TELEM_DIR, "*.csv")
        paths = [latest] if latest else []

    if not paths:
        print("错误: 未找到遥测 CSV 文件")
        sys.exit(1)

    csv_path = paths[0]
    print("分析文件: {}".format(csv_path))
    data = load_telemetry_csv(csv_path)
    n_frames = len(data["elapsed_s"])
    print("加载: {} 帧, {:.1f}s".format(n_frames, data["elapsed_s"].max()))

    # 自动检测稳定段
    segments = _detect_fps_segments(data)
    print("检测到 {} 个测试段:".format(len(segments)))
    for seg in segments:
        print("  {} : {:.0f}-{:.0f}s ({:.0f}s)".format(
            seg["label"], seg["t0"], seg["t1"], seg["dur"]))

    OUT_DIR = get_output_dir(4, csv_path)
    print("\n生成图表 -> {}".format(OUT_DIR))
    fig_fps_overview(data, segments, OUT_DIR)

    print("\nFPS 统计:")
    print_fps_stats(data["fps"], "整体")
    for seg in segments:
        print_fps_stats(seg["fps"], seg["label"])
    print("\n完成。")


if __name__ == "__main__":
    main()

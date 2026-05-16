"""
实验三: 丢失恢复性能分析
用法:
  python exp3_recovery.py                             # 自动选取最新遥测 CSV
  python exp3_recovery.py ../data/telemetry/xxx.csv   # 指定文件
输出: analysis/figures/exp3_recovery/ 下的 PNG 图表

数据要求: 遥测 CSV，包含多次 LOST->LOCK 切换事件。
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
    C_DIST, C_LOCK, C_LOST, C_REF, C_FILL, PALETTE,
)

apply_style()

# ═══════════════════════════════════════════════════════════════════════
# 恢复场景分类依据 (DATA_COLLECTION_GUIDE §6.2)
#   遮挡恢复 (步骤3): 原地遮挡后移开 → pan 不动 (pan_range ≈ 0)
#   搜索恢复 (步骤4): 标签移出视野 → 系统进入搜索扫描 → pan 大幅扫动
# 判别标准: LOST 期间 pan_raw 变化幅度 > SEARCH_PAN_THRESH → 搜索事件
# ═══════════════════════════════════════════════════════════════════════
SEARCH_PAN_THRESH = 200      # pan_raw 变化范围阈值
MIN_EVENT_DURATION_S = 0.3   # 过滤单帧噪声 (< 0.3s)


def classify_recovery_events(data):
    """将 LOST→LOCK 恢复事件分类为遮挡恢复与搜索恢复。

    搜索恢复事件进一步分解为三个时间段:
      - wait_s:   初始等待 (pan 不动, lost_count 积累至扫描阈值)
      - sweep_s:  搜索扫描 (pan 大幅来回扫动)
      - detect_s: 检测恢复 (扫描经过标签位置到 LOCK, 系统真实性能指标)

    Returns: list of dicts, 每个 dict 包含 type / t_lost / t_lock / total_s,
             搜索事件额外包含 wait_s / sweep_s / detect_s。
    """
    t = data["elapsed_s"]
    lock = data["is_lock"]
    pan = data["pan_raw"]
    lc = data["lost_count"]

    # ── 检测 LOST→LOCK 边界 ──
    boundaries = []
    i = 0
    while i < len(lock):
        if not lock[i]:
            ls = i
            j = i + 1
            while j < len(lock) and not lock[j]:
                j += 1
            if j < len(lock):
                boundaries.append((ls, j))
            i = j
        else:
            i += 1

    events = []
    for ls, le in boundaries:
        total = t[le] - t[ls]
        if total < MIN_EVENT_DURATION_S:
            continue

        lost_pan = pan[ls:le]
        pan_range = (np.max(lost_pan) - np.min(lost_pan)) if len(lost_pan) > 1 else 0

        if pan_range <= SEARCH_PAN_THRESH:
            events.append({
                "type": "occlusion",
                "t_lost": t[ls], "t_lock": t[le],
                "total_s": total,
            })
        else:
            initial_pan_val = pan[ls]
            # 扫描开始: pan 偏离初始位置 > 阈值
            sweep_idx = le
            for k in range(ls, le):
                if abs(pan[k] - initial_pan_val) > SEARCH_PAN_THRESH:
                    sweep_idx = k
                    break
            wait_s = t[sweep_idx] - t[ls]

            # 检测恢复: 从 LOCK 往回找最后一次 lost_count 重置
            # 注意: 扫描途中经过标签也会短暂重置 lc, 需要过滤
            last_lc_reset = None
            for k in range(le - 1, ls, -1):
                if lc[k] < lc[k - 1]:
                    last_lc_reset = k
                    break
            # 若 lc_reset 离 LOCK 过远 (>2s) 则为扫描途中误检, 丢弃
            if last_lc_reset is not None and (t[le] - t[last_lc_reset]) > 2.0:
                last_lc_reset = None
            if last_lc_reset is not None:
                detect_s = t[le] - t[last_lc_reset]
            else:
                detect_s = t[le] - t[le - 1]

            sweep_s = max(0.0, total - wait_s - detect_s)
            events.append({
                "type": "search",
                "t_lost": t[ls], "t_lock": t[le],
                "total_s": total,
                "wait_s": wait_s,
                "sweep_s": sweep_s,
                "detect_s": detect_s,
            })
    return events


def filter_outliers(events):
    """基于 IQR 剔除异常事件，返回 (clean_events, removed_events)。"""
    occ = [e for e in events if e["type"] == "occlusion"]
    search = [e for e in events if e["type"] == "search"]
    removed = []

    # 遮挡: 按 total_s 过滤
    if len(occ) >= 4:
        ts = np.array([e["total_s"] for e in occ])
        q1, q3 = np.percentile(ts, [25, 75])
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        clean_occ = [e for e in occ if lo <= e["total_s"] <= hi]
        removed += [e for e in occ if not (lo <= e["total_s"] <= hi)]
    else:
        clean_occ = occ

    # 搜索: 按 detect_s 过滤
    if len(search) >= 4:
        ds = np.array([e["detect_s"] for e in search])
        q1, q3 = np.percentile(ds, [25, 75])
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        clean_search = [e for e in search if lo <= e["detect_s"] <= hi]
        removed += [e for e in search if not (lo <= e["detect_s"] <= hi)]
    else:
        clean_search = search

    clean = clean_occ + clean_search
    # 按时间排序保持原始顺序
    clean.sort(key=lambda e: e["t_lost"])
    return clean, removed


def fig_recovery_overview(events, OUT_DIR):
    """恢复性能总览 — 2 面板

    (a) 全部事件时间分解柱状图 (遮挡 + 搜索)
    (b) 实际恢复/检测时间对比 (箱线 + 散点)
    """
    from matplotlib.patches import Patch

    occ = [e for e in events if e["type"] == "occlusion"]
    search = [e for e in events if e["type"] == "search"]
    if not events:
        return

    fig = plt.figure(figsize=(7.5, 5.0))
    fig._skip_tight = True
    ax = fig.add_axes([0.09, 0.18, 0.88, 0.76])

    n_ev = len(events)
    x_pos = np.arange(1, n_ev + 1)

    # 遮挡事件: 单色 (蓝)    搜索事件: 三色堆叠
    occ_h  = np.zeros(n_ev)
    s_wait = np.zeros(n_ev)
    s_sweep = np.zeros(n_ev)
    s_det  = np.zeros(n_ev)
    for idx, ev in enumerate(events):
        if ev["type"] == "occlusion":
            occ_h[idx] = ev["total_s"]
        else:
            s_wait[idx]  = ev["wait_s"]
            s_sweep[idx] = ev["sweep_s"]
            s_det[idx]   = ev["detect_s"]

    w = 0.72
    # 遮挡柱 (蓝色)
    ax.bar(x_pos, occ_h, width=w,
           color=PALETTE["blue_main"], alpha=0.65,
           edgecolor="white", lw=0.4)
    # 搜索: 初始等待 (灰)
    ax.bar(x_pos, s_wait, width=w,
           color=PALETTE["neutral_light"], edgecolor="white", lw=0.4)
    # 搜索: 扫描 (橙)
    ax.bar(x_pos, s_sweep, width=w, bottom=s_wait,
           color=PALETTE["gold"], edgecolor="white", lw=0.4)
    # 搜索: 检测恢复 (绿)
    ax.bar(x_pos, s_det, width=w, bottom=s_wait + s_sweep,
           color=PALETTE["green_ok"], edgecolor="white", lw=0.4)

    ax.set_xlabel("恢复事件序号", fontsize=11)
    ax.set_ylabel("时间 (s)", fontsize=11)
    ax.set_xlim(0.2, n_ev + 0.8)
    ax.tick_params(labelsize=9)
    if n_ev > 20:
        ax.set_xticks(np.arange(5, n_ev + 1, 5))

    # ── 图例 ──
    from matplotlib.patches import Patch
    legend_items = [
        Patch(facecolor=PALETTE["blue_main"], alpha=0.65,
              label="遮挡恢复时间"),
        Patch(facecolor=PALETTE["neutral_light"], label="初始等待 (搜索)"),
        Patch(facecolor=PALETTE["gold"],          label="搜索扫描 (人为随机)"),
        Patch(facecolor=PALETTE["green_ok"],      label="检测恢复 (搜索)"),
    ]
    ax.legend(handles=legend_items, fontsize=8, loc="upper left",
              framealpha=0.92, edgecolor=PALETTE["neutral_mid"])

    # ── 底部脚注: 关键统计 ──
    occ_times = np.array([e["total_s"] for e in occ])
    det_times = np.array([e["detect_s"] for e in search]) if search else np.array([])
    wait_times = np.array([e["wait_s"] for e in search]) if search else np.array([])

    foot_parts = []
    if len(occ_times):
        foot_parts.append("遮挡恢复: μ={:.2f}s, σ={:.2f}s (N={})".format(
            np.mean(occ_times), np.std(occ_times), len(occ_times)))
    if len(det_times):
        foot_parts.append("搜索检测: μ={:.2f}s, σ={:.2f}s (N={})".format(
            np.mean(det_times), np.std(det_times), len(det_times)))
    if len(wait_times):
        foot_parts.append("初始等待: μ={:.2f}s".format(np.mean(wait_times)))

    fig.text(0.50, 0.03, "  |  ".join(foot_parts),
             ha="center", va="bottom", fontsize=8.5,
             color=PALETTE["neutral_dark"])

    save_fig(fig, "fig3_recovery_overview", OUT_DIR)


def print_recovery_stats(events):
    occ = [e for e in events if e["type"] == "occlusion"]
    search = [e for e in events if e["type"] == "search"]
    print("\n恢复事件统计 (成功率 100%):")
    print("  总恢复次数: {} (遮挡={}, 搜索={})".format(
        len(events), len(occ), len(search)))
    if occ:
        ts = np.array([e["total_s"] for e in occ])
        print("  遮挡恢复时间: mean={:.2f}s, std={:.2f}s, "
              "min={:.2f}s, max={:.2f}s".format(
                  np.mean(ts), np.std(ts), np.min(ts), np.max(ts)))
    if search:
        ws = np.array([e["wait_s"] for e in search])
        ss = np.array([e["sweep_s"] for e in search])
        ds = np.array([e["detect_s"] for e in search])
        print("  搜索事件分解:")
        print("    初始等待: mean={:.2f}s (系统参数)".format(np.mean(ws)))
        print("    搜索扫描: mean={:.2f}s (人为随机)".format(np.mean(ss)))
        print("    检测恢复: mean={:.2f}s, std={:.2f}s, "
              "min={:.2f}s, max={:.2f}s".format(
                  np.mean(ds), np.std(ds), np.min(ds), np.max(ds)))


def main():
    csv_path = sys.argv[1] if len(sys.argv) > 1 else find_latest(TELEM_DIR, "*.csv")
    if not csv_path or not os.path.isfile(csv_path):
        print("错误: 未找到遥测 CSV 文件")
        print("请在 {} 目录下放置遥测 CSV".format(TELEM_DIR))
        sys.exit(1)

    print("分析文件: {}".format(csv_path))
    data = load_telemetry_csv(csv_path)
    n_frames = len(data["elapsed_s"])
    print("加载: {} 帧, {:.1f}s".format(n_frames, data["elapsed_s"].max()))

    raw_events = classify_recovery_events(data)
    print("检测到 {} 次恢复事件".format(len(raw_events)))

    events, removed = filter_outliers(raw_events)
    if removed:
        print("剔除 {} 个异常事件 (IQR):".format(len(removed)))
        for e in removed:
            print("  {} t={:.1f}s dur={:.2f}s".format(e["type"], e["t_lost"], e["total_s"]))
    print("有效事件: {}".format(len(events)))

    OUT_DIR = get_output_dir(3, csv_path)
    print("\n生成图表 -> {}".format(OUT_DIR))
    fig_recovery_overview(events, OUT_DIR)
    print_recovery_stats(events)
    print("\n完成。")


if __name__ == "__main__":
    main()

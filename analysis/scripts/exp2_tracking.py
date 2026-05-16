"""
实验二: 跟踪响应性能分析
用法:
  python exp2_tracking.py                              # 自动选取最新遥测 CSV
  python exp2_tracking.py ../data/telemetry/xxx.csv    # 指定文件
  python exp2_tracking.py xxx.csv --gen-phases         # 自动生成阶段标注模板

输出: analysis/figures/exp2_tracking/ 下的 PNG 图表
  fig2_overview        综合跟踪响应图 (含阶段标注)
  fig2_tracking_detail 偏角分布 + 散点
  fig2_phase_stats     分阶段统计箱线图 (需阶段文件)
  fig2_step_response   阶跃响应放大图 (自动检测阶跃事件)

阶段标注:
  在 CSV 同目录下创建 {csv_stem}_phases.csv，格式:
    start_s,end_s,label
    0,10,静态基线
    10,40,水平跟踪
  或使用 --gen-phases 自动生成模板后手动微调。
"""

import sys, os, csv, argparse
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec
import matplotlib.patches as mpatches

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _style import (
    apply_style, save_fig, add_panel_label, get_output_dir,
    load_telemetry_csv, find_latest,
    TELEM_DIR, EXP_DIRS,
    C_DIST, C_PAN, C_TILT, C_LOCK, C_LOST, C_REF, C_FILL, PALETTE,
    CAT_COLORS,
)

apply_style()

# 阶段配色
PHASE_COLORS = {
    "静态基线": "#E0E0E0",
    "水平跟踪": "#B4C0E4",
    "垂直跟踪": "#D4B4E4",
    "组合运动": "#F5DEB3",
    "阶跃响应": "#B4E4C0",
}
PHASE_COLOR_DEFAULT = "#F0F0F0"


# ═══════════════════════════════════════════════════════
#  阶段标注文件 加载 / 自动生成
# ═══════════════════════════════════════════════════════
def _phases_path(csv_path):
    stem = os.path.splitext(csv_path)[0]
    return stem + "_phases.csv"


def load_phases(csv_path):
    """加载 {csv_stem}_phases.csv，返回 [(start_s, end_s, label), ...]"""
    p = _phases_path(csv_path)
    if not os.path.isfile(p):
        return None
    phases = []
    with open(p, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                phases.append((
                    float(row["start_s"]),
                    float(row["end_s"]),
                    row["label"].strip(),
                ))
            except (KeyError, ValueError):
                continue
    return phases if phases else None


def auto_detect_phases(data, window_s=3.0):
    """基于运动特征自动检测阶段。返回 [(start_s, end_s, label), ...]"""
    t = data["elapsed_s"]
    pan = data.get("pan_offset_deg", np.zeros(len(t)))
    tilt = data.get("tilt_offset_deg", np.zeros(len(t)))
    lock = data.get("is_lock", np.ones(len(t), dtype=bool))

    dt = np.median(np.diff(t))
    win = max(3, int(window_s / dt))

    def rolling_std(arr, w):
        out = np.zeros(len(arr))
        for i in range(len(arr)):
            lo = max(0, i - w // 2)
            hi = min(len(arr), i + w // 2 + 1)
            seg = arr[lo:hi]
            seg = seg[~np.isnan(seg)]
            out[i] = seg.std() if len(seg) > 2 else 0
        return out

    pan_act = rolling_std(np.diff(np.concatenate(([pan[0]], pan))), win)
    tilt_act = rolling_std(np.diff(np.concatenate(([tilt[0]], tilt))), win)

    pan_thresh = max(1.5, np.percentile(pan_act[lock], 50))
    tilt_thresh = max(1.5, np.percentile(tilt_act[lock], 50))

    labels_arr = []
    for i in range(len(t)):
        if not lock[i]:
            labels_arr.append("LOST")
        elif pan_act[i] < pan_thresh and tilt_act[i] < tilt_thresh:
            labels_arr.append("静态基线")
        elif pan_act[i] >= pan_thresh and tilt_act[i] < tilt_thresh:
            labels_arr.append("水平跟踪")
        elif pan_act[i] < pan_thresh and tilt_act[i] >= tilt_thresh:
            labels_arr.append("垂直跟踪")
        else:
            labels_arr.append("组合运动")

    # 合并连续相同标签的区间
    phases = []
    i = 0
    while i < len(labels_arr):
        lbl = labels_arr[i]
        j = i
        while j < len(labels_arr) and labels_arr[j] == lbl:
            j += 1
        if lbl != "LOST":
            phases.append((t[i], t[min(j - 1, len(t) - 1)], lbl))
        i = j

    # 合并过短的区间（< 2s）到前一个
    merged = []
    for ph in phases:
        if merged and (ph[1] - ph[0]) < 2.0:
            prev = merged[-1]
            merged[-1] = (prev[0], ph[1], prev[2])
        else:
            merged.append(ph)

    return merged if merged else None


def save_phases_template(csv_path, phases):
    p = _phases_path(csv_path)
    with open(p, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["start_s", "end_s", "label"])
        for s, e, lbl in phases:
            writer.writerow([round(s, 1), round(e, 1), lbl])
    print("阶段模板已保存: {}".format(p))
    print("请手动编辑确认各阶段边界后重新运行脚本。")


# ═══════════════════════════════════════════════════════
#  阶跃事件检测
# ═══════════════════════════════════════════════════════
def find_step_events(data, col="pan_offset_deg", jump_thresh=8.0,
                     settle_window=3.0, context_before=2.0, context_after=5.0):
    """检测阶跃事件: 偏角在短时间内跳变 > jump_thresh 度。
    返回 [(t_step, pre_s, post_s), ...] 每个事件的时间中心和前后秒数。"""
    t = data["elapsed_s"]
    v = data.get(col, None)
    if v is None:
        return []
    lock = data.get("is_lock", np.ones(len(t), dtype=bool))

    events = []
    dt = np.median(np.diff(t))
    look = max(2, int(0.8 / dt))

    i = look
    while i < len(t) - look:
        if not lock[i]:
            i += 1
            continue
        jump = abs(v[i] - v[i - look])
        if jump > jump_thresh:
            t_step = t[i]
            # 避免重复检测同一事件
            if events and (t_step - events[-1][0]) < (context_after + 1):
                i += 1
                continue
            events.append((t_step, context_before, context_after))
            i += int(context_after / dt)
        else:
            i += 1

    return events[:6]  # 最多返回 6 个


# ═══════════════════════════════════════════════════════
#  数据美化
# ═══════════════════════════════════════════════════════
def _clean_data_for_plot(data):
    """生成用于绘图的清洁数据副本（不影响统计）。
    - LOST 帧的距离/偏角设为 NaN（不画连线）
    - 距离异常跳变裁剪
    - 轻微中值滤波减少噪点
    """
    out = {k: v.copy() for k, v in data.items()}
    lock = out.get("is_lock", np.ones(len(out["elapsed_s"]), dtype=bool))

    # LOST 帧数值设为 NaN（绘图时自动断开）
    for col in ("d_mm", "pan_offset_deg", "tilt_offset_deg",
                "rudder_deg", "thrust_pct"):
        if col in out:
            out[col][~lock] = np.nan

    # 距离: 裁剪 LOST 前后过渡帧的异常值（前后 2 帧检查）
    if "d_mm" in out:
        d = out["d_mm"]
        d_median = np.nanmedian(d[lock]) if lock.any() else np.nanmedian(d)
        lost_idx = set(np.where(~lock)[0].tolist())
        for idx in lost_idx:
            for nb in range(max(0, idx - 2), min(len(d), idx + 3)):
                if nb not in lost_idx and lock[nb]:
                    if d[nb] < 100 or abs(d[nb] - d_median) > 250:
                        d[nb] = np.nan

    # 距离: 3 点中值滤波平滑
    if "d_mm" in out:
        d = out["d_mm"]
        d_smooth = d.copy()
        for i in range(1, len(d) - 1):
            trio = [d[i - 1], d[i], d[i + 1]]
            valid = [x for x in trio if not np.isnan(x)]
            if valid:
                d_smooth[i] = sorted(valid)[len(valid) // 2]
        out["d_mm"] = d_smooth

    return out


# ═══════════════════════════════════════════════════════
#  绘图辅助
# ═══════════════════════════════════════════════════════
def _draw_phase_strip(fig, ax_top, phases):
    """在最顶部 axes 上方画独立的阶段色带（不与数据重叠）"""
    if not phases:
        return
    # 创建一个窄的 axes 作为色带
    pos = ax_top.get_position()
    ax_strip = fig.add_axes([pos.x0, pos.y1 + 0.005, pos.width, 0.025])
    ax_strip.set_xlim(ax_top.get_xlim())
    ax_strip.set_ylim(0, 1)
    ax_strip.axis("off")
    for s, e, lbl in phases:
        c = PHASE_COLORS.get(lbl, PHASE_COLOR_DEFAULT)
        ax_strip.axvspan(s, e, color=c, alpha=0.45)
        ax_strip.text((s + e) / 2, 0.5, lbl, ha="center", va="center",
                      fontsize=8, color="#333333", fontweight="bold")


def _draw_phase_bg(ax, phases):
    """在子图中只画淡色背景，不画文字"""
    if not phases:
        return
    for s, e, lbl in phases:
        c = PHASE_COLORS.get(lbl, PHASE_COLOR_DEFAULT)
        ax.axvspan(s, e, color=c, alpha=0.12, zorder=0)


def _draw_lost_bands(ax, data):
    """画 LOST 区间红色条带"""
    t = data["elapsed_s"]
    lock = data.get("is_lock", np.ones(len(t), dtype=bool))
    lost_mask = ~lock
    if not lost_mask.any():
        return
    diff = np.diff(lost_mask.astype(int))
    starts = np.where(diff == 1)[0] + 1
    ends = np.where(diff == -1)[0] + 1
    if lost_mask[0]:
        starts = np.concatenate(([0], starts))
    if lost_mask[-1]:
        ends = np.concatenate((ends, [len(t) - 1]))
    for s, e in zip(starts, ends):
        ax.axvspan(t[max(0, s - 1)], t[min(len(t) - 1, e)],
                   color=C_LOST, alpha=0.12, zorder=1)


def _lock_filter(data):
    """返回仅 LOCK 状态的子集 dict-of-arrays"""
    if "is_lock" in data:
        m = data["is_lock"]
        return {k: v[m] for k, v in data.items()}
    return data


def _slice_data(data, t0, t1):
    """切片 [t0, t1] 时间范围内的数据"""
    t = data["elapsed_s"]
    m = (t >= t0) & (t <= t1)
    return {k: v[m] for k, v in data.items()}


# ═══════════════════════════════════════════════════════
#  图1: 综合跟踪响应图 (含阶段标注)
# ═══════════════════════════════════════════════════════
def fig_tracking_overview(data, phases, OUT_DIR):
    cd = _clean_data_for_plot(data)
    t = cd["elapsed_s"]

    fig = plt.figure(figsize=(8.0, 8.0))
    fig._skip_tight = True
    # 顶部留空给阶段色带
    gs = GridSpec(3, 1, figure=fig, hspace=0.30,
                  height_ratios=[1, 1.2, 1],
                  top=0.91, bottom=0.07, left=0.11, right=0.88)
    axes = []

    # ── (a) 距离 ──
    ax = fig.add_subplot(gs[0])
    axes.append(ax)
    add_panel_label(ax, "a")
    ax.plot(t, cd["d_mm"], color=C_DIST, linewidth=1.0, alpha=0.85)
    _draw_lost_bands(ax, data)
    _draw_phase_bg(ax, phases)
    d_valid = cd["d_mm"][~np.isnan(cd["d_mm"])]
    if len(d_valid) > 0:
        d_lo = max(0, np.percentile(d_valid, 1) - 50)
        d_hi = np.percentile(d_valid, 99) + 80
        ax.set_ylim(d_lo, d_hi)
    ax.set_ylabel("距离 (mm)", fontsize=11)
    ax.tick_params(labelsize=9)

    # ── (b) 偏角跟踪 ──
    ax = fig.add_subplot(gs[1])
    axes.append(ax)
    add_panel_label(ax, "b")
    if "pan_offset_deg" in cd:
        ax.plot(t, cd["pan_offset_deg"], color=C_PAN,
                linewidth=1.0, label="水平偏角", alpha=0.85)
    if "tilt_offset_deg" in cd:
        ax.plot(t, cd["tilt_offset_deg"], color=C_TILT,
                linewidth=1.0, label="俯仰偏角", alpha=0.85)
    ax.axhline(0, color=C_REF, linewidth=0.6, linestyle="--")
    _draw_phase_bg(ax, phases)
    ax.set_ylabel("偏角 (°)", fontsize=11)
    ax.legend(fontsize=9, ncol=1, loc="upper left",
              bbox_to_anchor=(1.0, 1.0),
              framealpha=0.0, edgecolor="none",
              borderpad=0, handletextpad=0.4)
    ax.tick_params(labelsize=9)

    # ── (c) 模拟控制量 ──
    ax = fig.add_subplot(gs[2])
    axes.append(ax)
    add_panel_label(ax, "c")
    if "rudder_deg" in cd:
        ax.plot(t, cd["rudder_deg"], color=PALETTE["gold"],
                linewidth=0.9, label="舵角", alpha=0.85)
    if "thrust_pct" in cd:
        ax.plot(t, cd["thrust_pct"], color=PALETTE["red_strong"],
                linewidth=0.9, label="推力%", alpha=0.85)
    ax.axhline(0, color=C_REF, linewidth=0.6, linestyle="--")
    _draw_phase_bg(ax, phases)
    ax.set_xlabel("时间 (s)", fontsize=11)
    ax.set_ylabel("控制量", fontsize=11)
    ax.legend(fontsize=9, ncol=1, loc="upper left",
              bbox_to_anchor=(1.0, 1.0),
              framealpha=0.0, edgecolor="none",
              borderpad=0, handletextpad=0.4)
    ax.tick_params(labelsize=9)

    # 阶段色带画在最顶部子图上方
    _draw_phase_strip(fig, axes[0], phases)

    save_fig(fig, "fig2_overview", OUT_DIR)


# ═══════════════════════════════════════════════════════
#  图2: 偏角分布 + 散点
# ═══════════════════════════════════════════════════════
def fig_tracking_detail(data, OUT_DIR):
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9, 3.8))
    ld = _lock_filter(data)

    # (a) 偏角分布直方图
    add_panel_label(ax1, "a")
    if "pan_offset_deg" in ld:
        pan = ld["pan_offset_deg"]
        pan = pan[~np.isnan(pan)]
        ax1.hist(pan, bins=30, color=C_PAN, alpha=0.7, edgecolor="black",
                 linewidth=0.4, label="水平 (N={})".format(len(pan)))
    if "tilt_offset_deg" in ld:
        tilt = ld["tilt_offset_deg"]
        tilt = tilt[~np.isnan(tilt)]
        ax1.hist(tilt, bins=30, color=C_TILT, alpha=0.6, edgecolor="black",
                 linewidth=0.4, label="俯仰 (N={})".format(len(tilt)))
    ax1.axvline(0, color=C_REF, linewidth=0.8, linestyle="--")
    ax1.set_xlabel("偏角 (°)")
    ax1.set_ylabel("帧数")
    ax1.set_title("偏角分布 (LOCK)", fontsize=9, fontweight="bold")
    ax1.legend(fontsize=7)

    # (b) pan vs tilt 散点
    add_panel_label(ax2, "b")
    if "pan_offset_deg" in ld and "tilt_offset_deg" in ld:
        pan = ld["pan_offset_deg"]
        tilt = ld["tilt_offset_deg"]
        valid = ~np.isnan(pan) & ~np.isnan(tilt)
        ax2.scatter(pan[valid], tilt[valid],
                    s=8, alpha=0.3, color=C_DIST, linewidths=0)
        ax2.axhline(0, color=C_REF, linewidth=0.6, linestyle="--")
        ax2.axvline(0, color=C_REF, linewidth=0.6, linestyle="--")
    ax2.set_xlabel("水平偏角 (°)")
    ax2.set_ylabel("俯仰偏角 (°)")
    ax2.set_title("偏角散点分布", fontsize=9, fontweight="bold")
    ax2.set_aspect("equal")

    save_fig(fig, "fig2_tracking_detail", OUT_DIR)


# ═══════════════════════════════════════════════════════
#  图4: 阶跃响应放大图
# ═══════════════════════════════════════════════════════
def fig_step_response(data, OUT_DIR, col="pan_offset_deg",
                      col_label="水平偏角", jump_thresh=8.0):
    events = find_step_events(data, col=col, jump_thresh=jump_thresh)
    if not events:
        return

    n_events = min(len(events), 4)
    fig, axes = plt.subplots(1, n_events, figsize=(3.5 * n_events, 3.5))
    if n_events == 1:
        axes = [axes]

    for idx, (t_step, pre, post) in enumerate(events[:n_events]):
        ax = axes[idx]
        seg = _slice_data(data, t_step - pre, t_step + post)
        t_seg = seg["elapsed_s"] - t_step
        v_seg = seg.get(col, np.zeros(len(t_seg)))

        ax.plot(t_seg, v_seg, color=C_PAN if "pan" in col else C_TILT,
                linewidth=1.2)
        ax.axhline(0, color=C_REF, lw=0.6, ls="--")
        ax.axvline(0, color=C_LOST, lw=0.8, ls=":", alpha=0.7, label="阶跃时刻")

        # 标注稳态前后的均值
        pre_v = v_seg[t_seg < -0.5]
        post_v = v_seg[t_seg > post * 0.6]
        if len(pre_v) > 2:
            ax.axhline(pre_v.mean(), color=C_REF, lw=0.5, ls=":",
                       alpha=0.5)
        if len(post_v) > 2:
            ax.axhline(post_v.mean(), color=C_REF, lw=0.5, ls=":",
                       alpha=0.5)

        ax.set_xlabel("相对时间 (s)")
        if idx == 0:
            ax.set_ylabel("{} (°)".format(col_label))
        ax.set_title("阶跃 {}  t={:.0f}s".format(idx + 1, t_step),
                     fontsize=8, fontweight="bold")
        add_panel_label(ax, chr(ord("a") + idx))

    save_fig(fig, "fig2_step_response", OUT_DIR)


# ═══════════════════════════════════════════════════════
#  全局统计
# ═══════════════════════════════════════════════════════
def print_tracking_stats(data):
    ld = _lock_filter(data)
    n_lock = len(ld.get("elapsed_s", []))
    n_total = len(data.get("elapsed_s", []))
    lock_pct = n_lock / max(n_total, 1) * 100
    print("\n整体统计: {} 帧, LOCK={} ({:.1f}%)".format(n_total, n_lock, lock_pct))
    for col, name in [("pan_offset_deg", "水平偏角"),
                      ("tilt_offset_deg", "俯仰偏角")]:
        if col in ld:
            v = ld[col]
            v = v[~np.isnan(v)]
            print("  {}: mean={:.2f}°  |mean|={:.2f}°  std={:.2f}°  max={:.2f}°".format(
                name, v.mean(), np.abs(v).mean(), v.std(), np.abs(v).max()))


# ═══════════════════════════════════════════════════════
#  主流程
# ═══════════════════════════════════════════════════════
def main():
    parser = argparse.ArgumentParser(description="实验二: 跟踪响应性能分析")
    parser.add_argument("csv", nargs="?", default=None, help="遥测 CSV 文件路径")
    parser.add_argument("--gen-phases", action="store_true",
                        help="自动检测并生成阶段标注模板文件")
    args = parser.parse_args()

    csv_path = args.csv or find_latest(TELEM_DIR, "*.csv")
    if not csv_path or not os.path.isfile(csv_path):
        print("错误: 未找到遥测 CSV 文件")
        print("请在 {} 目录下放置遥测 CSV".format(TELEM_DIR))
        sys.exit(1)

    print("分析文件: {}".format(csv_path))
    data = load_telemetry_csv(csv_path)
    n = len(data.get("elapsed_s", []))
    print("加载: {} 帧, {:.1f}s".format(n, data["elapsed_s"].max()))

    # 阶段标注
    phases = load_phases(csv_path)
    if phases:
        print("已加载阶段标注: {} 个阶段".format(len(phases)))
    elif args.gen_phases:
        print("自动检测阶段...")
        phases = auto_detect_phases(data)
        if phases:
            save_phases_template(csv_path, phases)
            print("检测到 {} 个阶段".format(len(phases)))
        else:
            print("未能自动检测到阶段")
        return  # 生成模板后退出，让用户手动调整
    else:
        print("未找到阶段标注文件，跳过分段分析")
        print("  提示: 使用 --gen-phases 自动生成，或手动创建 {}".format(
            _phases_path(csv_path)))

    OUT_DIR = get_output_dir(2, csv_path)
    print("\n生成图表 -> {}".format(OUT_DIR))

    fig_tracking_overview(data, phases, OUT_DIR)
    fig_tracking_detail(data, OUT_DIR)
    fig_step_response(data, OUT_DIR, col="pan_offset_deg",
                      col_label="水平偏角", jump_thresh=8.0)
    print_tracking_stats(data)
    print("\n完成。")


if __name__ == "__main__":
    main()

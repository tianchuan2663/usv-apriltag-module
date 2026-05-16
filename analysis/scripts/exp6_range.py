"""
实验六: 标签尺寸与有效识别距离
输入:  analysis/data/range_test.csv  (手动填写的测量数据)
输出:  analysis/figures/exp6_range/
       - fig6_range_curve.png      主曲线: 标签尺寸 vs 最大检测距离
       - fig6_range_detail.png     双面板: 散点+拟合 / 过渡区宽度
用法:
  python exp6_range.py                           # 默认读取 range_test.csv
  python exp6_range.py path/to/range_test.csv    # 指定文件
"""

import sys, os
import numpy as np

# 添加 src 目录到 path，确保能 import _style
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _style as S

S.apply_style()
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec


# ═══════════════════════════════════════════════════════
#  数据加载
# ═══════════════════════════════════════════════════════
def load_range_csv(path):
    """加载 range_test.csv。返回 dict of arrays。"""
    sizes, max_lock, first_lost, notes = [], [], [], []
    with open(path, "r", encoding="utf-8-sig") as f:
        header = None
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if header is None:
                header = line.split(",")
                continue
            parts = line.split(",", 3)
            if len(parts) < 3:
                continue
            try:
                sizes.append(int(parts[0]))
                max_lock.append(int(parts[1]))
                first_lost.append(int(parts[2]))
                notes.append(parts[3].strip() if len(parts) > 3 else "")
            except ValueError:
                continue
    return {
        "tag_size_mm": np.array(sizes, dtype=float),
        "max_lock_mm": np.array(max_lock, dtype=float),
        "first_lost_mm": np.array(first_lost, dtype=float),
        "notes": notes,
    }


# ═══════════════════════════════════════════════════════
#  线性拟合
# ═══════════════════════════════════════════════════════
def fit_linear(x, y):
    """一阶线性拟合 y = a*x + b，返回 (a, b, R²)。"""
    coeffs = np.polyfit(x, y, 1)
    a, b = coeffs
    y_fit = np.polyval(coeffs, x)
    ss_res = np.sum((y - y_fit) ** 2)
    ss_tot = np.sum((y - y.mean()) ** 2)
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 0
    return a, b, r2


# ═══════════════════════════════════════════════════════
#  图 1: 主曲线 — 标签尺寸 vs 最大检测距离
# ═══════════════════════════════════════════════════════
def plot_range_curve(data, out_dir):
    sz = data["tag_size_mm"]
    d_lock = data["max_lock_mm"]
    d_lost = data["first_lost_mm"]

    a, b, r2 = fit_linear(sz, d_lock)

    fig, ax = plt.subplots(figsize=(5.5, 3.8))

    # 过渡区域填充
    ax.fill_between(sz, d_lock, d_lost,
                    color=S.PALETTE["fill_blue"], alpha=0.5,
                    label="过渡区 (不稳定)")

    # 数据点
    ax.plot(sz, d_lock, "o-", color=S.C_LOCK, ms=6, lw=1.5,
            label="最大稳定距离", zorder=5)
    ax.plot(sz, d_lost, "s--", color=S.C_LOST, ms=5, lw=1.2,
            label="首次完全丢失", zorder=5)

    # 拟合线
    x_fit = np.linspace(sz.min() - 5, sz.max() + 5, 100)
    y_fit = a * x_fit + b
    ax.plot(x_fit, y_fit, "-", color=S.C_REF, lw=1, alpha=0.7,
            label="线性拟合 (R²={:.3f})".format(r2))

    ax.set_xlabel("标签边框尺寸 (mm)")
    ax.set_ylabel("检测距离 (mm)")
    ax.set_title("标签尺寸与有效识别距离")
    ax.legend(loc="upper left")

    # 标注拟合公式
    ax.text(0.98, 0.05,
            "d = {:.1f} × size {:+.0f}\nR² = {:.3f}".format(a, b, r2),
            transform=ax.transAxes, ha="right", va="bottom",
            fontsize=8, color=S.C_REF,
            bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="none", alpha=0.8))

    S.save_fig(fig, "fig6_range_curve", out_dir)
    return a, b, r2


# ═══════════════════════════════════════════════════════
#  图 2: 双面板 — 散点+残差 / 过渡区宽度
# ═══════════════════════════════════════════════════════
def plot_range_detail(data, a, b, out_dir):
    sz = data["tag_size_mm"]
    d_lock = data["max_lock_mm"]
    d_lost = data["first_lost_mm"]
    transition = d_lost - d_lock  # 过渡区宽度

    fig = plt.figure(figsize=(7, 3.5))
    gs = GridSpec(1, 2, figure=fig, wspace=0.35)

    # (a) 残差图
    ax1 = fig.add_subplot(gs[0, 0])
    residual = d_lock - (a * sz + b)
    colors = [S.C_LOCK if r >= 0 else S.C_LOST for r in residual]
    ax1.bar(sz, residual, width=6, color=colors, alpha=0.7, edgecolor="none")
    ax1.axhline(0, color=S.C_REF, lw=0.8, ls="--")
    ax1.set_xlabel("标签边框尺寸 (mm)")
    ax1.set_ylabel("拟合残差 (mm)")
    ax1.set_title("线性拟合残差")
    S.add_panel_label(ax1, "a")

    # (b) 过渡区宽度
    ax2 = fig.add_subplot(gs[0, 1])
    ax2.bar(sz, transition, width=6, color=S.PALETTE["gold"], alpha=0.8,
            edgecolor="none")
    ax2.set_xlabel("标签边框尺寸 (mm)")
    ax2.set_ylabel("过渡区宽度 (mm)")
    ax2.set_title("稳定→丢失 过渡区")
    # 标注均值
    mean_trans = transition.mean()
    ax2.axhline(mean_trans, color=S.C_REF, lw=0.8, ls="--")
    ax2.text(sz.max(), mean_trans + 2, "均值 {:.0f} mm".format(mean_trans),
             ha="right", va="bottom", fontsize=8, color=S.C_REF)
    S.add_panel_label(ax2, "b")

    S.save_fig(fig, "fig6_range_detail", out_dir)


# ═══════════════════════════════════════════════════════
#  LaTeX 表格
# ═══════════════════════════════════════════════════════
#  统计打印
# ═══════════════════════════════════════════════════════
def print_stats(data, a, b, r2):
    sz = data["tag_size_mm"]
    d_lock = data["max_lock_mm"]
    d_lost = data["first_lost_mm"]
    transition = d_lost - d_lock

    print("\n" + "=" * 55)
    print("  实验六: 标签尺寸与有效识别距离")
    print("=" * 55)
    print("  {:>6s}  {:>8s}  {:>8s}  {:>6s}".format(
        "尺寸mm", "稳定mm", "丢失mm", "过渡mm"))
    print("  " + "-" * 36)
    for i in range(len(sz)):
        print("  {:6.0f}  {:8.0f}  {:8.0f}  {:6.0f}".format(
            sz[i], d_lock[i], d_lost[i], transition[i]))
    print("  " + "-" * 36)
    print("  线性拟合: d = {:.1f} × size {:+.0f}".format(a, b))
    print("  R² = {:.4f}".format(r2))
    print("  过渡区均值: {:.0f} mm".format(transition.mean()))
    # 每 mm 标签增加的检测距离
    print("  每增加 10mm 标签 → 检测距离增加 ~{:.0f} mm".format(a * 10))
    print("=" * 55)


# ═══════════════════════════════════════════════════════
#  主流程
# ═══════════════════════════════════════════════════════
def main():
    # 确定输入文件
    if len(sys.argv) > 1:
        csv_path = sys.argv[1]
    else:
        csv_path = os.path.join(S.CSV_DIR, "range_test.csv")

    if not os.path.isfile(csv_path):
        print("错误: 找不到数据文件 {}".format(csv_path))
        print("请先按照 DATA_COLLECTION_GUIDE.md 第 9 节完成实验并填写数据。")
        sys.exit(1)

    print("读取: {}".format(csv_path))
    data = load_range_csv(csv_path)

    if len(data["tag_size_mm"]) < 2:
        print("错误: 数据不足 (至少需要 2 种标签尺寸)")
        sys.exit(1)

    print("  {} 种标签尺寸".format(len(data["tag_size_mm"])))

    # 输出目录
    out_dir = S.EXP_DIRS[6]
    os.makedirs(out_dir, exist_ok=True)

    # 生成图表
    a, b, r2 = plot_range_curve(data, out_dir)
    plot_range_detail(data, a, b, out_dir)
    print_stats(data, a, b, r2)

    print("\n图表已保存到: {}".format(out_dir))


if __name__ == "__main__":
    main()

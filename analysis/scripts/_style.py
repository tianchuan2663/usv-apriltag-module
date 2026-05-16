"""
AprilTag 实验绘图统一风格模块
参考: nature-figure skill + plot-from-data skill + data-viz-2025 skill

所有实验脚本 import 此模块以确保风格一致。
"""

import os, sys, glob, csv
import numpy as np
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec
from pathlib import Path

# ═══════════════════════════════════════════════════════
#  目录常量
# ═══════════════════════════════════════════════════════
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_ANALYSIS_DIR = os.path.normpath(os.path.join(_SCRIPT_DIR, ".."))
CSV_DIR = os.path.join(_ANALYSIS_DIR, "data")
CALIB_DIR = os.path.join(CSV_DIR, "calibration")
TELEM_DIR = os.path.join(CSV_DIR, "telemetry")
IMG_BASE = os.path.join(_ANALYSIS_DIR, "figures")

EXP_DIRS = {
    1: os.path.join(IMG_BASE, "exp1_accuracy"),
    2: os.path.join(IMG_BASE, "exp2_tracking"),
    3: os.path.join(IMG_BASE, "exp3_recovery"),
    4: os.path.join(IMG_BASE, "exp4_fps"),
    5: os.path.join(IMG_BASE, "exp5_latency"),
    6: os.path.join(IMG_BASE, "exp6_range"),
}

# ═══════════════════════════════════════════════════════
#  配色方案 (Nature figure style)
# ═══════════════════════════════════════════════════════
PALETTE = {
    "blue_main":      "#0F4D92",
    "blue_secondary": "#3775BA",
    "green_ok":       "#2E9E44",
    "green_soft":     "#8BCF8B",
    "red_strong":     "#B64342",
    "red_err":        "#E53935",
    "teal":           "#42949E",
    "violet":         "#9A4D8E",
    "gold":           "#E28E2C",
    "neutral_light":  "#CFCECE",
    "neutral_mid":    "#767676",
    "neutral_dark":   "#4D4D4D",
    "fill_blue":      "#B4C0E4",
    "fill_green":     "#DDF3DE",
}

# 语义色 — 各实验统一
C_DIST      = PALETTE["blue_main"]
C_DIST_L    = PALETTE["blue_secondary"]
C_PAN       = PALETTE["teal"]
C_TILT      = PALETTE["violet"]
C_FPS       = PALETTE["green_ok"]
C_RTT       = PALETTE["blue_secondary"]
C_RUDDER    = PALETTE["gold"]
C_THRUST    = PALETTE["red_strong"]
C_LOCK      = PALETTE["green_ok"]
C_LOST      = PALETTE["red_err"]
C_REF       = PALETTE["neutral_mid"]
C_FILL      = PALETTE["fill_blue"]

# 分类色序列 (用于多距离等场景)
CAT_COLORS = [
    "#0F4D92", "#42949E", "#2E9E44", "#9A4D8E",
    "#E28E2C", "#3775BA", "#B64342", "#8BCF8B",
    "#7884B4", "#D24B40", "#484878", "#FFD700",
]

# ═══════════════════════════════════════════════════════
#  统一 rcParams (Nature style adapted for thesis)
# ═══════════════════════════════════════════════════════
def apply_style(font_size=9, axes_lw=0.8):
    """应用统一绘图风格。所有实验脚本开头调用。"""
    plt.rcParams.update({
        # 字体
        "font.family": "sans-serif",
        "font.sans-serif": ["Microsoft YaHei", "SimHei",
                            "Arial", "DejaVu Sans", "sans-serif"],
        "font.size": font_size,
        "svg.fonttype": "none",
        "pdf.fonttype": 42,
        # 轴线
        "axes.spines.right": False,
        "axes.spines.top": False,
        "axes.linewidth": axes_lw,
        "axes.unicode_minus": False,
        # 图例
        "legend.frameon": False,
        "legend.fontsize": font_size - 1,
        # 刻度
        "xtick.major.width": axes_lw,
        "ytick.major.width": axes_lw,
        "xtick.direction": "out",
        "ytick.direction": "out",
        # 输出
        "figure.dpi": 150,
        "savefig.dpi": 300,
        "savefig.bbox": "tight",
    })


# ═══════════════════════════════════════════════════════
#  辅助函数
# ═══════════════════════════════════════════════════════
def save_fig(fig, name, out_dir, formats=("png",), dpi=300, pad=1.5):
    """保存图表到指定目录，默认 PNG + SVG 双格式。"""
    os.makedirs(out_dir, exist_ok=True)
    if not fig.get_constrained_layout() and not getattr(fig, "_skip_tight", False):
        try:
            fig.tight_layout(pad=pad)
        except Exception:
            pass
    saved = []
    for fmt in formats:
        p = os.path.join(out_dir, "{}.{}".format(name, fmt))
        fig.savefig(p, dpi=dpi, bbox_inches="tight", facecolor="white")
        saved.append(p)
    plt.close(fig)
    print("  [OK] {}".format(name))
    return saved


def add_panel_label(ax, label, x=-0.08, y=1.05, fontsize=11):
    """在子图左上角添加 (a)(b)(c) 样式的面板标签。"""
    ax.text(x, y, "({})".format(label),
            transform=ax.transAxes, fontsize=fontsize,
            fontweight="bold", ha="left", va="bottom")


def get_output_dir(exp_num, csv_path):
    """根据实验编号和 CSV 文件名，返回 figures/expN_xxx/<csv_stem>/ 路径。"""
    base = EXP_DIRS[exp_num]
    stem = os.path.splitext(os.path.basename(csv_path))[0]
    out = os.path.join(base, stem)
    os.makedirs(out, exist_ok=True)
    return out


def find_latest(directory, pattern):
    """查找目录下最新匹配文件。"""
    files = glob.glob(os.path.join(directory, pattern))
    if not files:
        return None
    return max(files, key=os.path.getmtime)


# ═══════════════════════════════════════════════════════
#  数据加载
# ═══════════════════════════════════════════════════════
K_FINAL = 62.5  # 系统使用的最终 K 值

def load_calib_csv(path):
    """加载标定 CSV，跳过汇总行，只取逐帧原始数据。返回 dict of arrays。"""
    dist_list, tz_list, k_list = [], [], []
    with open(path, "r", encoding="utf-8-sig") as f:
        header = None
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or line.startswith(","):
                continue
            if header is None:
                header = line.split(",")
                continue
            parts = line.split(",")
            if len(parts) >= 3:
                try:
                    dist = int(parts[0])
                    tz = float(parts[1])
                    if dist > 0 and tz > 0:
                        dist_list.append(dist)
                        tz_list.append(tz)
                        k_list.append(float(parts[2]))
                except (ValueError, IndexError):
                    continue
    dist_a = np.array(dist_list, dtype=float)
    tz_a = np.array(tz_list, dtype=float)
    k_a = np.array(k_list, dtype=float)
    return {
        "dist_mm": dist_a,
        "tz_raw": tz_a,
        "k_value": k_a,
        "d_measured": tz_a * K_FINAL,
        "error_mm": tz_a * K_FINAL - dist_a,
    }


def _safe_float(v):
    try:
        return float(v)
    except (ValueError, TypeError):
        return np.nan

def load_telemetry_csv(path):
    """加载遥测 CSV，解析数值列。返回 dict of arrays。"""
    with open(path, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    if not rows:
        return {}
    result = {}
    all_keys = rows[0].keys()
    num_cols = ["elapsed_s", "d_mm", "x_mm", "y_mm", "w_deg", "fps",
                "pan_raw", "tilt_raw", "lost_count",
                "pan_offset_deg", "tilt_offset_deg",
                "rudder_deg", "thrust_pct", "rtt_ms", "tz_raw"]
    for col in all_keys:
        vals = [r.get(col, "") for r in rows]
        if col in num_cols:
            result[col] = np.array([_safe_float(v) for v in vals])
        else:
            result[col] = np.array(vals)
    if "state" in result:
        result["is_lock"] = np.array(["LOCK" in str(s).upper() for s in result["state"]])
    return result


def remove_outliers(data, group_col="dist_mm", val_col="tz_raw", n_sigma=3.0):
    """按分组去离群值 (n_sigma 法则)。data 为 dict of arrays。"""
    groups = data[group_col]
    vals = data[val_col]
    mask = np.ones(len(vals), dtype=bool)
    for g in np.unique(groups):
        idx = groups == g
        v = vals[idx]
        mean = v.mean()
        std = v.std()
        if std < 1e-9:
            continue
        bad = np.abs(v - mean) > n_sigma * std
        # 将 bad 映射回全局 mask
        local_indices = np.where(idx)[0]
        mask[local_indices[bad]] = False
    total_removed = (~mask).sum()
    if total_removed > 0:
        print("  去除离群值: {} 帧".format(total_removed))
    return {k: v[mask] for k, v in data.items()}

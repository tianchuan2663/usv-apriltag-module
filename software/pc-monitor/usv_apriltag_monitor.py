"""
无人船 AprilTag 定位模块 —— 岸端监测系统 v5 (PySide6 版)
功能: TCP 遥测接收、实时数据卡片、雷达位置图、曲线图、CSV 记录、远程指令
      多ID选择、PD参数远程调节、云台JOG控制
"""

import sys, os, time, io, csv, math, struct, socket, threading
from collections import deque

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QGridLayout, QLabel, QPushButton, QLineEdit, QTextEdit, QFrame,
    QSizePolicy, QMessageBox, QFileDialog, QComboBox, QSlider,
    QDoubleSpinBox, QSpinBox, QTabWidget,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QDialog, QDialogButtonBox, QToolButton,
)
from PySide6.QtCore import Qt, QThread, Signal, QTimer, QRectF, QPointF
from PySide6.QtGui import (
    QPainter, QPen, QBrush, QColor, QFont, QPolygonF,
    QImage, QPixmap, QPainterPath, QIcon,
    QRadialGradient, QLinearGradient,
)

try:
    import matplotlib
    matplotlib.use("QtAgg")
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
    from matplotlib.figure import Figure
    matplotlib.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "sans-serif"]
    matplotlib.rcParams["axes.unicode_minus"] = False
    HAS_MPL = True
except ImportError:
    HAS_MPL = False

# ── 常量 ─────────────────────────────────────────────────
HOST = "0.0.0.0"
PORT = 9000
_BASE = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "analysis", "data"
))
CSV_DIR_TELEMETRY   = os.path.join(_BASE, "telemetry")
CSV_DIR_CALIBRATION = os.path.join(_BASE, "calibration")
HISTORY_LEN = 200

TAG_FAMILIES = [
    ("TAG16H5",   29),
    ("TAG25H9",   34),
    ("TAG36H10",  2319),
    ("TAG36H11",  586),
    ("ARTOOLKIT", 511),
]

# ── QSS 样式表 ───────────────────────────────────────────
STYLESHEET = """
QMainWindow { background: #080c14; }
QWidget#central { background: #080c14; }

#leftPanel, #centerPanel, #rightPanel, #bottomPanel {
    background: #111827;
    border-radius: 12px;
    border: 1px solid rgba(255, 255, 255, 0.04);
}

QLabel {
    color: #cbd5e1;
    font-family: 'Microsoft YaHei', 'Segoe UI';
}

QPushButton {
    background: #1e293b;
    color: #cbd5e1;
    border: 1px solid #2d3a4d;
    border-radius: 8px;
    padding: 9px 16px;
    font-size: 13px;
    font-family: 'Microsoft YaHei';
}
QPushButton:hover {
    background: #283548;
    color: #f1f5f9;
    border-color: #3d4f66;
}
QPushButton:pressed { background: #0f172a; }

QPushButton#csvBtn    { border-left: 3px solid #10b981; }
QPushButton#centerBtn { border-left: 3px solid #3b82f6; }
QPushButton#clearBtn  { border-left: 3px solid #f59e0b; }
QPushButton#csvBtn:hover    { border-left-color: #34d399; }
QPushButton#centerBtn:hover { border-left-color: #60a5fa; }
QPushButton#clearBtn:hover  { border-left-color: #fbbf24; }

QPushButton#sendBtn  { border-left: 3px solid #3b82f6; }
QPushButton#sendBtn:hover  { border-left-color: #60a5fa; }

QTextEdit#logText {
    background: #0a0f1a;
    color: #94a3b8;
    border: 1px solid #1e293b;
    border-radius: 8px;
    font-family: Consolas;
    font-size: 9pt;
    padding: 8px;
    selection-background-color: #1e3a5f;
}

QLineEdit {
    background: #0a0f1a;
    color: #e2e8f0;
    border: 1px solid #1e293b;
    border-radius: 8px;
    padding: 9px 12px;
    font-size: 13px;
    font-family: Consolas;
}
QLineEdit:focus { border-color: #3b82f6; }

QTabWidget::pane {
    border: 1px solid #1e293b;
    border-top: none;
    border-radius: 0 0 8px 8px;
    background: #0f172a;
}
QTabBar::tab {
    background: #1e293b;
    color: #94a3b8;
    padding: 7px 22px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    margin-right: 2px;
    font-size: 12px;
    font-family: 'Microsoft YaHei';
}
QTabBar::tab:selected {
    background: #0f172a;
    color: #e2e8f0;
    border: 1px solid #1e293b;
    border-bottom: 2px solid #3b82f6;
}
QTabBar::tab:hover:!selected { background: #283548; }

QComboBox {
    background: #1e293b;
    color: #e2e8f0;
    border: 1px solid #2d3a4d;
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 12px;
    font-family: 'Microsoft YaHei';
    min-width: 80px;
}
QComboBox:hover { border-color: #3d4f66; }
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView {
    background: #1e293b; color: #e2e8f0;
    selection-background-color: #334155;
    border: 1px solid #2d3a4d; border-radius: 4px;
}

QDoubleSpinBox {
    background: #0a0f1a;
    color: #e2e8f0;
    border: 1px solid #1e293b;
    border-radius: 6px;
    padding: 4px 6px;
    font-size: 12px;
    font-family: Consolas;
}
QDoubleSpinBox:focus { border-color: #3b82f6; }
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
    width: 14px; border: none; background: #1e293b;
}

QSlider::groove:horizontal {
    height: 4px; background: #1e293b; border-radius: 2px;
}
QSlider::handle:horizontal {
    width: 14px; height: 14px; margin: -5px 0;
    background: #3b82f6; border-radius: 7px;
}
QSlider::handle:horizontal:hover { background: #60a5fa; }

QScrollBar:vertical {
    background: transparent;
    width: 6px;
    margin: 4px 2px;
}
QScrollBar::handle:vertical {
    background: #334155;
    border-radius: 3px;
    min-height: 30px;
}
QScrollBar::handle:vertical:hover { background: #475569; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: none; height: 0;
}
"""

# ═════════════════════════════════════════════════════════
# 1. 网络服务线程 (QThread + 信号)
# ═════════════════════════════════════════════════════════
class TelemetryServer(QThread):
    data_received  = Signal(dict)
    image_received = Signal(bytes)
    log_message    = Signal(str)
    pong_received  = Signal(float)
    disconnected   = Signal()

    def __init__(self):
        super().__init__()
        self._running = True
        self._client_sock = None
        self._lock = threading.Lock()

    # ── 外部接口 ──
    def is_connected(self):
        with self._lock:
            return self._client_sock is not None

    def send_ping(self):
        """静默发送 PING（不写日志）"""
        with self._lock:
            sock = self._client_sock
        if not sock:
            return
        try:
            ts = time.time() * 1000.0
            sock.sendall("PING,{:.1f}#".format(ts).encode("utf-8"))
        except:
            pass

    def send_command(self, cmd):
        with self._lock:
            sock = self._client_sock
        if not sock:
            self.log_message.emit("未连接，无法发送")
            return
        try:
            if not cmd.endswith("#"):
                cmd += "#"
            sock.sendall(cmd.encode("utf-8"))
            self.log_message.emit("已发送: {}".format(cmd))
        except Exception as e:
            self.log_message.emit("发送失败: {}".format(e))

    # ── UDP 命令代理（供外部工具发送 SET 命令）──
    def start_udp_proxy(self, port=9001):
        """在后台线程监听 UDP localhost:port，收到的文本直接作为命令转发到 OpenMV"""
        def _udp_loop():
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", port))
            sock.settimeout(1.0)
            self.log_message.emit("UDP 命令代理已启动 (127.0.0.1:{})".format(port))
            while self._running:
                try:
                    data, addr = sock.recvfrom(1024)
                except socket.timeout:
                    continue
                except OSError:
                    break
                cmd = data.decode("utf-8", errors="ignore").strip()
                if cmd:
                    self.send_command(cmd)
            sock.close()
        t = threading.Thread(target=_udp_loop, daemon=True)
        t.start()

    def stop(self):
        self._running = False
        with self._lock:
            if self._client_sock:
                try: self._client_sock.close()
                except: pass

    # ── 主循环 ──
    def run(self):
        while self._running:
            server_sock = None
            try:
                server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                server_sock.settimeout(1.0)
                server_sock.bind((HOST, PORT))
                server_sock.listen(1)
                self.log_message.emit("监听端口 {}，等待 OpenMV 连接...".format(PORT))

                while self._running:
                    try:
                        client, addr = server_sock.accept()
                    except socket.timeout:
                        continue
                    except OSError:
                        break

                    self.log_message.emit("OpenMV 已连接: {}:{}".format(addr[0], addr[1]))
                    with self._lock:
                        self._client_sock = client
                    self._handle_client(client)

            except Exception as e:
                if self._running:
                    self.log_message.emit("服务器异常: {}".format(e))
                    time.sleep(2)
            finally:
                if server_sock:
                    try: server_sock.close()
                    except: pass

    def _handle_client(self, sock):
        buffer = b""
        img_remaining = 0
        img_data = bytearray()
        last_recv = time.time()
        DEAD_TIMEOUT = 5

        try:
            sock.settimeout(1.0)
            while self._running:
                try:
                    data = sock.recv(8192)
                except socket.timeout:
                    if time.time() - last_recv > DEAD_TIMEOUT:
                        self.log_message.emit("超时 {}s，判定断开".format(DEAD_TIMEOUT))
                        break
                    continue
                except (ConnectionResetError, ConnectionAbortedError):
                    break

                if not data:
                    break

                last_recv = time.time()
                buffer += data

                while buffer:
                    if img_remaining > 0:
                        take = min(len(buffer), img_remaining)
                        img_data.extend(buffer[:take])
                        buffer = buffer[take:]
                        img_remaining -= take
                        if img_remaining == 0:
                            self.image_received.emit(bytes(img_data))
                            img_data = bytearray()
                    else:
                        idx = buffer.find(b"#")
                        if idx == -1:
                            break
                        raw = buffer[:idx + 1]
                        buffer = buffer[idx + 1:]
                        packet = raw.decode("utf-8", errors="ignore")

                        if packet.startswith("$IMG,"):
                            try:
                                length = int(packet[5:-1])
                                img_remaining = length
                                img_data = bytearray()
                            except:
                                self.log_message.emit("无效图像头: {}".format(packet))
                        elif packet.startswith("$PONG,"):
                            try:
                                sent_ts = float(packet[6:-1])
                                rtt_ms = time.time() * 1000.0 - sent_ts
                                self.pong_received.emit(rtt_ms)
                            except:
                                pass
                        else:
                            parsed = self._parse_packet(packet)
                            if parsed:
                                self.data_received.emit(parsed)

        except Exception as e:
            self.log_message.emit("连接异常: {}".format(e))
        finally:
            with self._lock:
                self._client_sock = None
            try: sock.close()
            except: pass
            self.disconnected.emit()
            self.log_message.emit("连接已断开")

    @staticmethod
    def _parse_packet(packet):
        p = packet.strip().lstrip("$").rstrip("#")
        parts = p.split(",")
        if parts[0] != "TAG" or len(parts) < 11:
            return None
        try:
            d = {
                "id": int(parts[1]),
                "state": parts[2],
                "d": int(parts[3]),
                "x": int(parts[4]),
                "y": int(parts[5]),
                "w": int(parts[6]),
                "fps": int(parts[7]),
                "pan": int(parts[8]),
                "tilt": int(parts[9]),
                "lost_count": int(parts[10]),
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
            if len(parts) >= 13:
                d["stm32_online"] = int(parts[11])
                d["tz_x1000"] = int(parts[12])
            return d
        except (ValueError, IndexError):
            return None


# ═════════════════════════════════════════════════════════
# 2. DataCard 数据卡片组件
# ═════════════════════════════════════════════════════════
class DataCard(QFrame):
    def __init__(self, label_text, accent="#3b82f6", parent=None):
        super().__init__(parent)
        self.setStyleSheet(
            "DataCard{{background:#1a2332;border-radius:8px;"
            "border-left:3px solid {c};}}".format(c=accent)
        )
        self.setMinimumHeight(48)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 6, 12, 6)
        lay.setSpacing(2)

        lbl = QLabel(label_text)
        lbl.setStyleSheet(
            "color:#64748b;font-size:10px;background:transparent;"
            "font-family:'Microsoft YaHei';"
        )
        lay.addWidget(lbl)

        self._val = QLabel("--")
        self._val.setStyleSheet(
            "color:#e2e8f0;font-family:Consolas;font-size:17px;"
            "font-weight:bold;background:transparent;"
        )
        lay.addWidget(self._val)

    def set_value(self, v, fmt=None):
        self._val.setText(fmt.format(v) if fmt else str(v))

    def reset(self):
        self._val.setText("--")


# ═════════════════════════════════════════════════════════
# 3. RadarWidget 高级雷达位置图 (QPainter + 真实舵机角度)
# ═════════════════════════════════════════════════════════
class RadarWidget(QWidget):
    YAW_CENTER = 135.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(200, 200)
        self.max_range = 2000
        self.tag_d = 0
        self.tag_w = 0
        self.pan_x10 = 1350
        self.tilt_x10 = 900
        self.state = "LOST"
        self._scan_angle = 0.0
        self._scan_timer = QTimer(self)
        self._scan_timer.timeout.connect(self._advance_scan)
        self._scan_timer.start(40)

    def _advance_scan(self):
        self._scan_angle = (self._scan_angle + 1.5) % 360.0
        self.update()

    def update_data(self, d, w, pan_x10, tilt_x10, state):
        self.tag_d = d
        self.tag_w = w
        self.pan_x10 = pan_x10
        self.tilt_x10 = tilt_x10
        self.state = state
        self.update()

    def paintEvent(self, event):
        W, H = self.width(), self.height()
        if W < 40 or H < 40:
            return

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)

        # ── 360° 全圆雷达，居中布局（顶部留 30px 给标题）──
        cx = W // 2
        cy = (H + 30) // 2
        radius = min((W - 50) // 2, (H - 30) // 2) - 36
        if radius < 20:
            p.end(); return

        bg_grad = QRadialGradient(cx, cy, radius * 1.3)
        bg_grad.setColorAt(0.0, QColor("#0d1f3c"))
        bg_grad.setColorAt(0.6, QColor("#0a1628"))
        bg_grad.setColorAt(1.0, QColor("#060e1a"))
        p.fillRect(self.rect(), QBrush(bg_grad))

        arc_colors = [QColor(30, 80, 120, 25), QColor(30, 80, 120, 40),
                      QColor(30, 80, 120, 55), QColor(30, 80, 120, 70)]
        label_c = QColor("#5a9abb")

        # ── 同心圆 + 刻度 ──
        for i in range(1, 5):
            r = int(radius * i / 4)
            p.setPen(QPen(arc_colors[i - 1], 1.2))
            p.drawEllipse(QRectF(cx - r, cy - r, 2 * r, 2 * r))
            p.setPen(label_c)
            p.setFont(QFont("Consolas", 7))
            val = int(self.max_range * i / 4)
            p.drawText(cx + r + 3, cy + 4, str(val))

        # ── 径向参考线 (30° 间隔, 360°) ──
        for deg in range(0, 360, 30):
            rad = math.radians(deg)
            ex = cx + int(radius * math.cos(rad))
            ey = cy - int(radius * math.sin(rad))
            alpha = 60 if deg % 90 == 0 else 30
            style = Qt.SolidLine if deg % 90 == 0 else Qt.DotLine
            p.setPen(QPen(QColor(40, 100, 140, alpha), 1, style))
            p.drawLine(cx, cy, ex, ey)
            if deg % 90 != 0:
                p.setPen(QColor(60, 120, 160, 80))
                p.setFont(QFont("Consolas", 7))
                lx = cx + int((radius + 16) * math.cos(rad))
                ly = cy - int((radius + 16) * math.sin(rad))
                lv = deg - 90
                if lv > 180: lv -= 360
                if lv < -180: lv += 360
                p.drawText(QRectF(lx - 18, ly - 8, 36, 16),
                           Qt.AlignCenter, "{:+d}\u00b0".format(lv))

        # ── 扫描线 (360° 旋转) ──
        scan_rad = math.radians(self._scan_angle)
        sx = cx + int(radius * math.cos(scan_rad))
        sy = cy - int(radius * math.sin(scan_rad))
        scan_grad = QLinearGradient(cx, cy, sx, sy)
        scan_grad.setColorAt(0.0, QColor(34, 197, 94, 0))
        scan_grad.setColorAt(0.7, QColor(34, 197, 94, 20))
        scan_grad.setColorAt(1.0, QColor(34, 197, 94, 60))
        p.setPen(QPen(QBrush(scan_grad), 2))
        p.drawLine(cx, cy, sx, sy)

        # ── 扫描扇形尾迹 ──
        sweep = 18
        path = QPainterPath()
        path.moveTo(cx, cy)
        start_a = self._scan_angle - sweep
        arc_rect = QRectF(cx - radius, cy - radius, 2 * radius, 2 * radius)
        path.arcTo(arc_rect, start_a, sweep)
        path.closeSubpath()
        sweep_grad = QRadialGradient(cx, cy, radius)
        sweep_grad.setColorAt(0.0, QColor(34, 197, 94, 0))
        sweep_grad.setColorAt(0.5, QColor(34, 197, 94, 8))
        sweep_grad.setColorAt(1.0, QColor(34, 197, 94, 25))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(sweep_grad))
        p.drawPath(path)

        # ── 方向标签 (四向) ──
        p.setFont(QFont("Microsoft YaHei", 9, QFont.Bold))
        p.setPen(QColor("#7dd3fc"))
        p.drawText(QRectF(cx - 20, cy - radius - 24, 40, 18), Qt.AlignCenter, "前")
        p.drawText(QRectF(cx - radius - 42, cy - 10, 30, 18), Qt.AlignCenter, "左")
        p.drawText(QRectF(cx + radius + 14, cy - 10, 30, 18), Qt.AlignCenter, "右")
        p.drawText(QRectF(cx - 20, cy + radius + 8, 40, 18), Qt.AlignCenter, "后")

        # ── 云台当前朝向指示线 ──
        pan_deg = self.pan_x10 / 10.0
        yaw_offset = pan_deg - self.YAW_CENTER
        yaw_rad = math.radians(90.0 - yaw_offset)
        fov_ex = cx + int(radius * 0.92 * math.cos(yaw_rad))
        fov_ey = cy - int(radius * 0.92 * math.sin(yaw_rad))
        p.setPen(QPen(QColor("#38bdf8"), 1.8, Qt.DashDotLine))
        p.drawLine(cx, cy, fov_ex, fov_ey)
        p.setFont(QFont("Consolas", 7))
        p.setPen(QColor("#38bdf8"))
        lbl_x = cx + int(radius * 0.96 * math.cos(yaw_rad))
        lbl_y = cy - int(radius * 0.96 * math.sin(yaw_rad))
        p.drawText(QRectF(lbl_x - 24, lbl_y - 8, 48, 16),
                   Qt.AlignCenter, "CAM")

        # ── USV 图标 (圆心) ──
        # 外层脉冲光环
        for ri, ai in [(24, 15), (20, 25)]:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(34, 197, 94, ai))
            p.drawEllipse(QPointF(cx, cy), ri, ri)
        # 船体轮廓（尖头流线型）
        hull = QPainterPath()
        hull.moveTo(cx, cy - 18)
        hull.cubicTo(cx + 6, cy - 14, cx + 11, cy - 4, cx + 10, cy + 6)
        hull.lineTo(cx + 7, cy + 10)
        hull.lineTo(cx - 7, cy + 10)
        hull.lineTo(cx - 10, cy + 6)
        hull.cubicTo(cx - 11, cy - 4, cx - 6, cy - 14, cx, cy - 18)
        p.setPen(QPen(QColor("#4ade80"), 1.6))
        p.setBrush(QColor(34, 197, 94, 140))
        p.drawPath(hull)
        # 甲板中线
        p.setPen(QPen(QColor("#86efac"), 1.0))
        p.drawLine(cx, cy - 14, cx, cy + 6)
        # 船头标线（前方方向）
        p.setPen(QPen(QColor("#4ade80"), 1.2, Qt.DashLine))
        p.drawLine(cx, cy - 18, cx, cy - 28)
        # 文字
        p.setPen(QColor("#d1fae5"))
        p.setFont(QFont("Consolas", 7, QFont.Bold))
        p.drawText(QRectF(cx - 20, cy + 12, 40, 14), Qt.AlignCenter, "USV")

        # ── Tag 标记 ──
        if self.state == "LOCK" and self.tag_d > 0:
            theta = math.radians(yaw_offset)
            real_x = self.tag_d * math.sin(theta)
            real_fwd = self.tag_d * math.cos(theta)

            scale = radius / self.max_range
            tx = cx + int(real_x * scale)
            ty = cy - int(real_fwd * scale)
            dx_t, dy_t = tx - cx, ty - cy
            dist_t = math.sqrt(dx_t * dx_t + dy_t * dy_t)
            if dist_t > radius - 12:
                ratio = (radius - 12) / max(dist_t, 1)
                tx = cx + int(dx_t * ratio)
                ty = cy + int(dy_t * ratio)

            link_grad = QLinearGradient(cx, cy, tx, ty)
            link_grad.setColorAt(0.0, QColor(245, 158, 11, 40))
            link_grad.setColorAt(1.0, QColor(245, 158, 11, 180))
            p.setPen(QPen(QBrush(link_grad), 1.5, Qt.DashLine))
            p.drawLine(cx, cy, tx, ty)

            glow_grad = QRadialGradient(tx, ty, 28)
            glow_grad.setColorAt(0.0, QColor(220, 38, 38, 60))
            glow_grad.setColorAt(0.5, QColor(220, 38, 38, 20))
            glow_grad.setColorAt(1.0, QColor(220, 38, 38, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(glow_grad))
            p.drawEllipse(QPointF(tx, ty), 28, 28)

            s = 11
            p.setPen(QPen(QColor("#fca5a5"), 2))
            p.setBrush(QColor("#dc2626"))
            p.drawRoundedRect(QRectF(tx - s, ty - s, 2 * s, 2 * s), 4, 4)
            p.setPen(Qt.white)
            p.setFont(QFont("Consolas", 11, QFont.Bold))
            p.drawText(QRectF(tx - s, ty - s, 2 * s, 2 * s), Qt.AlignCenter, "T")

            dist_text = "{}mm".format(self.tag_d)
            p.setFont(QFont("Consolas", 9, QFont.Bold))
            tw = p.fontMetrics().horizontalAdvance(dist_text) + 12
            tag_rect = QRectF(tx - tw / 2, ty - 30, tw, 18)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 140))
            p.drawRoundedRect(tag_rect, 4, 4)
            p.setPen(QColor("#fbbf24"))
            p.drawText(tag_rect, Qt.AlignCenter, dist_text)

            if self.tag_w != 0:
                wr = math.radians(self.tag_w)
                al = 26
                arx = tx + int(al * math.sin(wr))
                ary = ty - int(al * math.cos(wr))
                p.setPen(QPen(QColor("#60a5fa"), 2.0))
                p.drawLine(tx, ty, arx, ary)
                ang = math.atan2(ary - ty, arx - tx)
                hl = 7
                p.drawLine(arx, ary,
                           arx - int(hl * math.cos(ang - 0.5)),
                           ary - int(hl * math.sin(ang - 0.5)))
                p.drawLine(arx, ary,
                           arx - int(hl * math.cos(ang + 0.5)),
                           ary - int(hl * math.sin(ang + 0.5)))

        # ── 标题 ──
        p.setPen(QColor("#e5e7eb"))
        p.setFont(QFont("Microsoft YaHei", 11, QFont.Bold))
        p.drawText(QRectF(0, 4, W, 22), Qt.AlignCenter, "相对位置雷达图")

        # ── 信息面板 ──
        pan_offset = self.pan_x10 / 10.0 - self.YAW_CENTER
        tilt_offset = self.tilt_x10 / 10.0 - 90.0
        p.setFont(QFont("Consolas", 10))
        p.setPen(QColor("#64748b"))
        p.drawText(10, H - 28, "量程 {}m".format(self.max_range // 1000))
        p.setPen(QColor("#38bdf8"))
        p.drawText(10, H - 10,
                   "水平 {:+.1f}\u00b0  仰俯 {:+.1f}\u00b0".format(
                       pan_offset, tilt_offset))
        p.setFont(QFont("Consolas", 11, QFont.Bold))
        if self.state == "LOCK":
            p.setPen(QColor("#4ade80"))
            p.drawText(W - 80, H - 10, "LOCK")
        else:
            p.setPen(QColor("#f59e0b"))
            p.drawText(W - 80, H - 10, "LOST")

        # ── 俯仰角指示条 ──
        bar_x = W - 18
        bar_top = cy - radius
        bar_h = 2 * radius
        bar_w = 8
        p.setPen(QPen(QColor(40, 100, 140, 50), 1))
        p.setBrush(QColor(10, 20, 40, 120))
        p.drawRoundedRect(QRectF(bar_x, bar_top, bar_w, bar_h), 3, 3)

        mid_y = float(cy)
        p.setPen(QPen(QColor(100, 140, 170, 80), 1))
        p.drawLine(bar_x, int(mid_y), bar_x + bar_w, int(mid_y))

        clamped = max(-90.0, min(90.0, tilt_offset))
        ind_y = mid_y - (clamped / 90.0) * (bar_h / 2)
        ind_color = QColor("#14b8a6") if abs(tilt_offset) < 10 else QColor("#f59e0b")
        p.setPen(Qt.NoPen)
        glow = QRadialGradient(bar_x + bar_w / 2, ind_y, 10)
        glow.setColorAt(0.0, QColor(ind_color.red(), ind_color.green(),
                                     ind_color.blue(), 100))
        glow.setColorAt(1.0, QColor(ind_color.red(), ind_color.green(),
                                     ind_color.blue(), 0))
        p.setBrush(QBrush(glow))
        p.drawEllipse(QPointF(bar_x + bar_w / 2, ind_y), 10, 10)
        p.setBrush(ind_color)
        p.drawEllipse(QPointF(bar_x + bar_w / 2, ind_y), 4, 4)

        p.setFont(QFont("Consolas", 6))
        p.setPen(QColor("#5a9abb"))
        p.drawText(QRectF(bar_x - 16, bar_top - 12, 40, 10),
                   Qt.AlignCenter, "TILT")

        p.end()


# ═════════════════════════════════════════════════════════
# 4. 方向控制盘
# ═════════════════════════════════════════════════════════
class DirectionPad(QWidget):
    """圆形方向控制盘：外圈 ±10° / 内圈 ±1° / 中心回中"""
    command = Signal(str)   # 发射 CMD 字符串

    _SECTORS = [
        # (name, angle_start, angle_span, axis, sign)
        ("up",    225, 90,  "TILT", -1),   # 上 = tilt-
        ("right",  315, 90, "PAN",  +1),   # 右 = pan+
        ("down",  45,  90,  "TILT", +1),   # 下 = tilt+
        ("left",  135, 90,  "PAN",  -1),   # 左 = pan-
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(340, 340)
        self._hover = None     # ("up"/"down"/"left"/"right", "inner"/"outer") or "center"
        self._pressed = None
        self.setMouseTracking(True)

    # ── 区域判定 ──
    def _hit_test(self, pos):
        cx, cy = self.width() / 2, self.height() / 2
        dx, dy = pos.x() - cx, pos.y() - cy
        dist = math.sqrt(dx * dx + dy * dy)
        R_outer, R_inner, R_center = 140, 86, 32
        if dist <= R_center:
            return "center"
        angle = math.degrees(math.atan2(-dy, dx)) % 360
        for name, a_start, a_span, _, _ in self._SECTORS:
            a_end = (a_start + a_span) % 360
            if a_start < a_end:
                hit = a_start <= angle < a_end
            else:
                hit = angle >= a_start or angle < a_end
            if hit:
                if dist <= R_inner:
                    return (name, "inner")
                elif dist <= R_outer:
                    return (name, "outer")
        return None

    # ── 鼠标事件 ──
    def mouseMoveEvent(self, ev):
        old = self._hover
        self._hover = self._hit_test(ev.position())
        if self._hover != old:
            self.update()

    def leaveEvent(self, ev):
        self._hover = None
        self.update()

    def mousePressEvent(self, ev):
        self._pressed = self._hit_test(ev.position())
        self.update()

    def mouseReleaseEvent(self, ev):
        target = self._hit_test(ev.position())
        if target and target == self._pressed:
            self._fire(target)
        self._pressed = None
        self.update()

    def _fire(self, target):
        if target == "center":
            self.command.emit("CMD,CENTER")
            return
        name, ring = target
        for sname, _, _, axis, sign in self._SECTORS:
            if sname == name:
                step = 10 if ring == "outer" else 1
                val = sign * step
                self.command.emit("CMD,JOG,%s,%+d" % (axis, val))
                return

    # ── 绘制 ──
    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W, H = self.width(), self.height()
        cx, cy = W / 2, H / 2
        R_outer, R_inner, R_center = 140, 86, 32

        # 底色
        p.fillRect(0, 0, W, H, QColor("#0f172a"))

        # 扇区颜色
        base_outer = QColor(30, 41, 59)
        base_inner = QColor(51, 65, 85)
        hover_outer = QColor(45, 60, 85)
        hover_inner = QColor(70, 90, 110)
        press_color = QColor(56, 189, 248, 100)

        labels_outer = {"up": "+10", "down": "-10", "left": "-10", "right": "+10"}
        labels_inner = {"up": "+1", "down": "-1", "left": "-1", "right": "+1"}

        for name, a_start, a_span, _, _ in self._SECTORS:
            # 外圈扇区
            is_hover_o = (self._hover == (name, "outer"))
            is_press_o = (self._pressed == (name, "outer"))
            col_o = press_color if is_press_o else (hover_outer if is_hover_o else base_outer)
            p.setPen(QPen(QColor("#334155"), 1.5))
            p.setBrush(QBrush(col_o))
            rect_o = QRectF(cx - R_outer, cy - R_outer, R_outer * 2, R_outer * 2)
            p.drawPie(rect_o, a_start * 16, a_span * 16)

            # 内圈扇区
            is_hover_i = (self._hover == (name, "inner"))
            is_press_i = (self._pressed == (name, "inner"))
            col_i = press_color if is_press_i else (hover_inner if is_hover_i else base_inner)
            p.setPen(QPen(QColor("#475569"), 1))
            p.setBrush(QBrush(col_i))
            rect_i = QRectF(cx - R_inner, cy - R_inner, R_inner * 2, R_inner * 2)
            p.drawPie(rect_i, a_start * 16, a_span * 16)

        # 中心圆
        is_center_hover = (self._hover == "center")
        is_center_press = (self._pressed == "center")
        center_col = press_color if is_center_press else (
            QColor(70, 90, 110) if is_center_hover else QColor(30, 41, 59))
        p.setPen(QPen(QColor("#475569"), 1.5))
        p.setBrush(QBrush(center_col))
        p.drawEllipse(QRectF(cx - R_center, cy - R_center, R_center * 2, R_center * 2))

        # 中心文字
        p.setPen(QColor("#94a3b8"))
        p.setFont(QFont("Microsoft YaHei", 7, QFont.Bold))
        p.drawText(QRectF(cx - R_center, cy - R_center, R_center * 2, R_center * 2),
                   Qt.AlignCenter, "回中")

        # 外圈标签
        p.setFont(QFont("Consolas", 9))
        p.setPen(QColor("#64748b"))
        off = 113
        p.drawText(QRectF(cx - 18, cy - off - 8, 36, 16), Qt.AlignCenter, labels_outer["up"])
        p.drawText(QRectF(cx - 18, cy + off - 8, 36, 16), Qt.AlignCenter, labels_outer["down"])
        p.drawText(QRectF(cx - off - 18, cy - 8, 36, 16), Qt.AlignCenter, labels_outer["left"])
        p.drawText(QRectF(cx + off - 18, cy - 8, 36, 16), Qt.AlignCenter, labels_outer["right"])

        # 内圈标签
        p.setFont(QFont("Consolas", 8))
        p.setPen(QColor("#94a3b8"))
        off_i = 62
        p.drawText(QRectF(cx - 12, cy - off_i - 7, 24, 14), Qt.AlignCenter, labels_inner["up"])
        p.drawText(QRectF(cx - 12, cy + off_i - 7, 24, 14), Qt.AlignCenter, labels_inner["down"])
        p.drawText(QRectF(cx - off_i - 12, cy - 7, 24, 14), Qt.AlignCenter, labels_inner["left"])
        p.drawText(QRectF(cx + off_i - 12, cy - 7, 24, 14), Qt.AlignCenter, labels_inner["right"])

        # 方向标签（圆外边缘）
        p.setFont(QFont("Microsoft YaHei", 11, QFont.Bold))
        p.setPen(QColor("#38bdf8"))
        p.drawText(QRectF(cx - 20, 2, 40, 18), Qt.AlignCenter, "仰")
        p.drawText(QRectF(cx - 20, H - 20, 40, 18), Qt.AlignCenter, "俯")
        p.drawText(QRectF(4, cy - 9, 26, 18), Qt.AlignCenter, "左")
        p.drawText(QRectF(W - 30, cy - 9, 26, 18), Qt.AlignCenter, "右")

        p.end()


# ═════════════════════════════════════════════════════════
# 5‑A. 模拟控制器
# ═════════════════════════════════════════════════════════
class ThrustPID:
    """目标距离 PID → 模拟推力（%）。
       支持运行时修改 setpoint。
    """
    def __init__(self, kp=0.06, ki=0.002, kd=0.04,
                 setpoint=500.0, out_min=0.0, out_max=100.0):
        self.kp, self.ki, self.kd = kp, ki, kd
        self.setpoint = setpoint
        self.out_min, self.out_max = out_min, out_max
        self.reset()

    def reset(self):
        self._integral = 0.0
        self._prev_err = None
        self._prev_t   = None

    def compute(self, measurement, t=None):
        if t is None:
            t = time.time()
        err = measurement - self.setpoint
        dt  = (t - self._prev_t) if self._prev_t is not None else 0.0
        p   = self.kp * err
        if dt > 0:
            self._integral += err * dt
            self._integral = max(-1000.0, min(1000.0, self._integral))
        i = self.ki * self._integral
        d = self.kd * (err - self._prev_err) / dt if (self._prev_err is not None and dt > 0) else 0.0
        self._prev_err = err
        self._prev_t   = t
        return max(self.out_min, min(self.out_max, p + i + d))


class RudderPD:
    """偏航 PD 控制 → 模拟舵角（°）。
       带距离自适应增益：近距离时增益更大，远距离时小幅修正。
    """
    def __init__(self, kp=0.8, kd=0.3, d_ref=800.0,
                 out_min=-45.0, out_max=45.0):
        self.kp, self.kd = kp, kd
        self.d_ref = d_ref           # 参考距离 (mm)，用于自适应增益
        self.out_min, self.out_max = out_min, out_max
        self.reset()

    def reset(self):
        self._prev_err = None
        self._prev_t   = None

    def compute(self, pan_offset, distance, t=None):
        """pan_offset: 云台偏航角(°), distance: 当前距离(mm)"""
        if t is None:
            t = time.time()
        err = pan_offset
        dt  = (t - self._prev_t) if self._prev_t is not None else 0.0
        # 距离自适应增益：近处 Kg≈2~3，远处 Kg≈1.2~1.5
        kg = 1.0 + self.d_ref / max(distance, self.d_ref)
        p = self.kp * err
        d = self.kd * (err - self._prev_err) / dt if (self._prev_err is not None and dt > 0) else 0.0
        self._prev_err = err
        self._prev_t   = t
        out = kg * (p + d)
        return max(self.out_min, min(self.out_max, out))


# ═════════════════════════════════════════════════════════
# 5‑B‑0. CSV 路径设置对话框
# ═════════════════════════════════════════════════════════
class CsvPathDialog(QDialog):
    """设置遥测和标定 CSV 的保存路径。"""
    def __init__(self, tele_path, calib_path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("CSV 保存路径设置")
        self.setMinimumWidth(420)
        self.setStyleSheet(
            "QDialog{background:#0f172a;}"
            "QLabel{color:#e2e8f0;font-size:11px;}"
            "QLineEdit{background:#0a0f1a;color:#e2e8f0;border:1px solid #1e293b;"
            "border-radius:4px;padding:4px 6px;font-size:11px;font-family:Consolas;}"
            "QPushButton{background:#1e293b;color:#e2e8f0;border:1px solid #334155;"
            "border-radius:4px;padding:4px 10px;font-size:11px;}"
            "QPushButton:hover{background:#334155;}"
        )
        lay = QVBoxLayout(self)
        lay.setSpacing(8)

        lay.addWidget(QLabel("遥测 CSV 保存目录"))
        row1 = QHBoxLayout()
        self.tele_edit = QLineEdit(tele_path)
        row1.addWidget(self.tele_edit, 1)
        b1 = QPushButton("浏览…")
        b1.clicked.connect(lambda: self._browse(self.tele_edit))
        row1.addWidget(b1)
        lay.addLayout(row1)

        lay.addWidget(QLabel("标定 CSV 保存目录"))
        row2 = QHBoxLayout()
        self.calib_edit = QLineEdit(calib_path)
        row2.addWidget(self.calib_edit, 1)
        b2 = QPushButton("浏览…")
        b2.clicked.connect(lambda: self._browse(self.calib_edit))
        row2.addWidget(b2)
        lay.addLayout(row2)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _browse(self, edit):
        d = QFileDialog.getExistingDirectory(self, "选择目录", edit.text())
        if d:
            edit.setText(d)

    def paths(self):
        return self.tele_edit.text().strip(), self.calib_edit.text().strip()


# ═════════════════════════════════════════════════════════
# 5‑B. 主窗口
# ═════════════════════════════════════════════════════════
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("无人船 AprilTag 定位模块岸端监测系统")
        self.resize(1540, 920)
        self.setMinimumSize(1300, 860)
        # 窗口图标（兼容 PyInstaller 打包路径）
        _base = getattr(sys, '_MEIPASS', os.path.join(os.path.dirname(__file__), 'monitor'))
        _ico = os.path.join(_base, 'monitor.ico')
        if os.path.isfile(_ico):
            self.setWindowIcon(QIcon(_ico))

        self.csv_dir_telemetry = CSV_DIR_TELEMETRY
        self.csv_dir_calibration = CSV_DIR_CALIBRATION
        self.csv_enabled = False
        self.csv_file = None
        self.csv_writer = None
        self.csv_count = 0
        self.csv_start_time = 0
        self.latest_data = None
        self.last_update_time = 0
        self.data_valid = False
        self.history = {
            "t": deque(maxlen=HISTORY_LEN),
            "d": deque(maxlen=HISTORY_LEN),
            "rudder": deque(maxlen=HISTORY_LEN),
            "thrust": deque(maxlen=HISTORY_LEN),
        }
        self._t0 = time.time()
        self._manual_until = 0          # 手动模式过期时间戳
        self._prev_auto_lock = False    # 上一帧是否为自动锁定
        self._thrust_pid = ThrustPID()   # 推力 PID 闭环
        self._rudder_pd  = RudderPD()    # 舵角 PD 闭环
        self._calib_collecting = False  # 标定采集中
        self._calib_tz_samples = []     # 当前组 Tz 采样
        self._calib_records = []        # [(dist_mm, k_avg, count), ...]
        self._calib_raw_data = []       # [(dist_mm, tz, k), ...] 全部原始采样
        self._calib_final_k = None      # 最终 K 值
        self._last_rtt_ms = -1.0        # 最近一次 RTT（用于 CSV 记录）

        self._build_ui()
        self._setup_server()
        self._setup_timers()

    # ────────────────────────────────────────────────────
    #  UI 构建
    # ────────────────────────────────────────────────────
    def _build_ui(self):
        central = QWidget()
        central.setObjectName("central")
        self.setCentralWidget(central)
        root_lay = QVBoxLayout(central)
        root_lay.setContentsMargins(14, 8, 14, 8)
        root_lay.setSpacing(6)

        # ── 标题栏 ──
        title_bar = QHBoxLayout()
        title_bar.setSpacing(12)
        title_lbl = QLabel("基于 AprilTag 的无人船定位模块岸端监测系统")
        title_lbl.setStyleSheet(
            "font-size:20px;font-weight:bold;color:#e2e8f0;"
            "background:transparent;font-family:'Microsoft YaHei';"
        )
        title_bar.addWidget(title_lbl)
        title_bar.addStretch()

        # 连接指示器（药丸）
        self.conn_frame = QFrame()
        self.conn_frame.setStyleSheet(
            "QFrame{background:rgba(239,68,68,0.06);border-radius:14px;}"
        )
        conn_lay = QHBoxLayout(self.conn_frame)
        conn_lay.setContentsMargins(14, 5, 14, 5)
        conn_lay.setSpacing(6)
        self.conn_dot = QLabel("●")
        self.conn_dot.setStyleSheet("color:#ef4444;font-size:14px;background:transparent;")
        self.conn_label = QLabel("等待连接")
        self.conn_label.setStyleSheet("color:#94a3b8;font-size:13px;background:transparent;")
        self.rtt_label = QLabel("")
        self.rtt_label.setStyleSheet("color:#22d3ee;font-size:12px;background:transparent;font-family:Consolas;")
        conn_lay.addWidget(self.conn_dot)
        conn_lay.addWidget(self.conn_label)
        conn_lay.addWidget(self.rtt_label)
        title_bar.addWidget(self.conn_frame)
        root_lay.addLayout(title_bar)

        # ── 三栏主体 ──
        main_h = QHBoxLayout()
        main_h.setSpacing(6)

        # ---- 左栏 ----
        left = QFrame(); left.setObjectName("leftPanel"); left.setFixedWidth(360)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(14, 10, 14, 10)
        ll.setSpacing(6)

        # 图像预览（4:3）
        self.img_label = QLabel("等待图像...")
        self.img_label.setFixedSize(330, 248)
        self.img_label.setAlignment(Qt.AlignCenter)
        self.img_label.setStyleSheet(
            "background:#0a0f1a;border-radius:8px;"
            "border:1px solid #1e293b;color:#475569;font-size:11px;"
        )
        ll.addWidget(self.img_label, 0, Qt.AlignCenter)

        ll.addWidget(self._divider())

        # 数据卡片（每张带不同颜色侧条）
        grid = QGridLayout(); grid.setSpacing(6)
        self.cards = {}
        items = [
            ("id",    "标签 ID",      "#3b82f6"),
            ("d",     "距离 D/mm",    "#f59e0b"),
            ("pan",   "水平偏角/°",  "#6366f1"),
            ("tilt",  "仰俯偏角/°",  "#14b8a6"),
            ("w",     "偏航 W/°",     "#8b5cf6"),
            ("fps",   "帧率 FPS",     "#f43f5e"),
            ("rudder","模拟舵角/°",   "#e879f9"),
            ("thrust","模拟推力/%",   "#fb923c"),
        ]
        for i, (key, name, color) in enumerate(items):
            card = DataCard(name, accent=color)
            self.cards[key] = card
            grid.addWidget(card, i // 2, i % 2)

        ts_card = DataCard("更新时间", accent="#475569")
        self.cards["timestamp"] = ts_card
        grid.addWidget(ts_card, 4, 0, 1, 2)
        ll.addLayout(grid)
        main_h.addWidget(left)

        # ---- 中栏：雷达 ----
        center = QFrame(); center.setObjectName("centerPanel")
        cl = QVBoxLayout(center); cl.setContentsMargins(0, 0, 0, 0)
        self.radar = RadarWidget()
        cl.addWidget(self.radar)
        main_h.addWidget(center, 1)

        # ---- 右栏 ----
        right = QFrame(); right.setObjectName("rightPanel"); right.setFixedWidth(360)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(10, 10, 10, 10)
        rl.setSpacing(4)

        # ── 分页区 (QTabWidget) ──
        tabs = QTabWidget()

        # -- Tab 1: 操控 --
        tab_ctrl = QWidget()
        tc_lay = QVBoxLayout(tab_ctrl)
        tc_lay.setContentsMargins(0, 10, 0, 4)
        tc_lay.setSpacing(8)
        tc_lay.addStretch()
        self.dpad = DirectionPad()
        self.dpad.command.connect(self._send_pad_cmd)
        dpad_row = QHBoxLayout()
        dpad_row.addStretch()
        dpad_row.addWidget(self.dpad)
        dpad_row.addStretch()
        tc_lay.addLayout(dpad_row)
        tc_lay.addStretch()
        # STM32 / 云台连接状态
        stm32_bar = QHBoxLayout()
        self.stm32_dot = QLabel("●")
        self.stm32_dot.setStyleSheet("color:#ef4444;font-size:20px;background:transparent;")
        self.stm32_lbl = QLabel("云台离线")
        self.stm32_lbl.setStyleSheet(
            "color:#94a3b8;font-size:15px;font-weight:bold;background:transparent;"
            "font-family:'Microsoft YaHei';"
        )
        stm32_bar.addStretch()
        stm32_bar.addWidget(self.stm32_dot)
        stm32_bar.addWidget(self.stm32_lbl)
        stm32_bar.addStretch()
        tc_lay.addLayout(stm32_bar)
        tabs.addTab(tab_ctrl, "云台操控")

        # -- Tab 2: 参数调整 --
        tab_tune = QWidget()
        tt_lay = QVBoxLayout(tab_tune)
        tt_lay.setContentsMargins(8, 8, 8, 4)
        tt_lay.setSpacing(4)

        # ---- 目标配置卡片 ----
        target_card = QFrame()
        target_card.setStyleSheet(
            "QFrame{background:#0c1425;border:1px solid #1e293b;"
            "border-left:3px solid #3b82f6;border-radius:6px;}"
        )
        tc_lay2 = QVBoxLayout(target_card)
        tc_lay2.setContentsMargins(10, 8, 10, 8)
        tc_lay2.setSpacing(6)
        tc_title = QLabel("目标配置")
        tc_title.setStyleSheet(
            "color:#93c5fd;font-size:12px;font-weight:bold;"
            "background:transparent;border:none;"
        )
        tc_lay2.addWidget(tc_title)

        fam_row = QHBoxLayout(); fam_row.setSpacing(6)
        fam_lbl = QLabel("标签家族")
        fam_lbl.setStyleSheet("color:#94a3b8;font-size:11px;background:transparent;border:none;")
        fam_lbl.setFixedWidth(52)
        fam_row.addWidget(fam_lbl)
        self.family_combo = QComboBox()
        for name, _ in TAG_FAMILIES:
            self.family_combo.addItem(name)
        self.family_combo.setCurrentText("TAG36H11")
        self.family_combo.currentTextChanged.connect(self._on_family_change)
        fam_row.addWidget(self.family_combo, 1)
        tc_lay2.addLayout(fam_row)

        id_row = QHBoxLayout(); id_row.setSpacing(6)
        id_lbl = QLabel("追踪 ID")
        id_lbl.setStyleSheet("color:#94a3b8;font-size:11px;background:transparent;border:none;")
        id_lbl.setFixedWidth(52)
        id_row.addWidget(id_lbl)
        self.id_slider = QSlider(Qt.Horizontal)
        self.id_slider.setRange(-1, 586)
        self.id_slider.setValue(-1)
        id_row.addWidget(self.id_slider, 1)
        self.id_spin = QSpinBox()
        self.id_spin.setRange(-1, 586)
        self.id_spin.setValue(-1)
        self.id_spin.setSpecialValueText("自动")
        self.id_spin.setFixedWidth(64)
        self.id_spin.setStyleSheet(
            "QSpinBox{background:#0a0f1a;color:#e2e8f0;border:1px solid #1e293b;"
            "border-radius:4px;padding:2px 4px;font-size:11px;font-family:Consolas;}"
            "QSpinBox:focus{border-color:#3b82f6;}"
            "QSpinBox::up-button,QSpinBox::down-button{width:12px;border:none;background:#1e293b;}"
        )
        id_row.addWidget(self.id_spin)
        self.id_spin.valueChanged.connect(self.id_slider.setValue)
        self.id_slider.valueChanged.connect(self.id_spin.setValue)
        tc_lay2.addLayout(id_row)

        # 目标距离（推力 PID setpoint）
        dist_row = QHBoxLayout(); dist_row.setSpacing(6)
        dist_lbl = QLabel("目标距离")
        dist_lbl.setStyleSheet("color:#94a3b8;font-size:11px;background:transparent;border:none;")
        dist_lbl.setFixedWidth(52)
        dist_row.addWidget(dist_lbl)
        self.target_dist_spin = QSpinBox()
        self.target_dist_spin.setRange(100, 5000)
        self.target_dist_spin.setValue(500)
        self.target_dist_spin.setSingleStep(50)
        self.target_dist_spin.setSuffix(" mm")
        self.target_dist_spin.setStyleSheet(
            "QSpinBox{background:#0a0f1a;color:#e2e8f0;border:1px solid #1e293b;"
            "border-radius:4px;padding:2px 4px;font-size:11px;font-family:Consolas;}"
            "QSpinBox:focus{border-color:#3b82f6;}"
            "QSpinBox::up-button,QSpinBox::down-button{width:12px;border:none;background:#1e293b;}"
        )
        self.target_dist_spin.valueChanged.connect(self._on_target_dist_change)
        dist_row.addWidget(self.target_dist_spin, 1)
        tc_lay2.addLayout(dist_row)

        tt_lay.addWidget(target_card)

        tt_lay.addSpacing(2)

        # ---- PD 参数卡片 ----
        pd_card = QFrame()
        pd_card.setStyleSheet(
            "QFrame{background:#0c1425;border:1px solid #1e293b;"
            "border-left:3px solid #f59e0b;border-radius:6px;}"
        )
        pc_lay = QVBoxLayout(pd_card)
        pc_lay.setContentsMargins(10, 8, 10, 8)
        pc_lay.setSpacing(4)
        pd_title = QLabel("PD 控制参数")
        pd_title.setStyleSheet(
            "color:#fcd34d;font-size:12px;font-weight:bold;"
            "background:transparent;border:none;"
        )
        pc_lay.addWidget(pd_title)

        self.pd_spins = {}
        pd_params = [
            ("Kp_yaw",   "Kp 水平", 0.0, 1.0, 0.14, 0.01,
             "增大可加快水平轴跟踪响应，过大会导致超调抢动"),
            ("Kd_yaw",   "Kd 水平", 0.0, 0.2, 0.015, 0.001,
             "增大可抑制水平方向的来回振荡，过大会变迟钝"),
            ("Kp_pitch", "Kp 仰俯", 0.0, 1.0, 0.12, 0.01,
             "增大可加快仰俯轴跟踪响应，过大会导致超调抢动"),
            ("Kd_pitch", "Kd 仰俯", 0.0, 0.2, 0.02, 0.001,
             "增大可抑制仰俯方向的来回振荡，过大会变迟钝"),
        ]
        for key, label, lo, hi, default, step, hint in pd_params:
            # 参数标题行
            hdr = QHBoxLayout(); hdr.setSpacing(6)
            name_lbl = QLabel(label)
            name_lbl.setStyleSheet(
                "color:#cbd5e1;font-size:11px;font-weight:bold;"
                "background:transparent;border:none;"
            )
            name_lbl.setFixedWidth(52)
            hdr.addWidget(name_lbl)
            hint_lbl = QLabel(hint)
            hint_lbl.setStyleSheet(
                "color:#64748b;font-size:10px;font-style:italic;"
                "background:transparent;border:none;"
            )
            hdr.addWidget(hint_lbl, 1)
            pc_lay.addLayout(hdr)
            # 滑块 + 数字行
            row = QHBoxLayout(); row.setSpacing(6)
            slider = QSlider(Qt.Horizontal)
            slider.setRange(int(lo * 1000), int(hi * 1000))
            slider.setValue(int(default * 1000))
            spin = QDoubleSpinBox()
            spin.setRange(lo, hi)
            spin.setSingleStep(step)
            spin.setDecimals(3)
            spin.setValue(default)
            spin.setFixedWidth(72)
            spin.valueChanged.connect(lambda v, s=slider: s.setValue(int(v * 1000)))
            slider.valueChanged.connect(lambda v, sp=spin: sp.setValue(v / 1000.0))
            self.pd_spins[key] = spin
            row.addWidget(slider, 1)
            row.addWidget(spin)
            pc_lay.addLayout(row)

        pc_lay.addSpacing(4)
        pd_btn_row = QHBoxLayout(); pd_btn_row.setSpacing(6)
        self.pd_send_btn = QPushButton("发送参数")
        self.pd_send_btn.setObjectName("sendBtn")
        self.pd_send_btn.clicked.connect(self._send_pd_params)
        pd_btn_row.addWidget(self.pd_send_btn)
        self.pd_reset_btn = QPushButton("恢复默认")
        self.pd_reset_btn.setObjectName("clearBtn")
        self.pd_reset_btn.clicked.connect(self._reset_pd_params)
        pd_btn_row.addWidget(self.pd_reset_btn)
        pc_lay.addLayout(pd_btn_row)
        tt_lay.addWidget(pd_card)

        tt_lay.addStretch()
        tabs.addTab(tab_tune, "参数调整")

        # -- Tab 3: 距离标定 --
        tab_calib = QWidget()
        tcl = QVBoxLayout(tab_calib)
        tcl.setContentsMargins(8, 8, 8, 4)
        tcl.setSpacing(6)

        calib_card = QFrame()
        calib_card.setStyleSheet(
            "QFrame{background:#0c1425;border:1px solid #1e293b;"
            "border-left:3px solid #14b8a6;border-radius:6px;}"
        )
        cc_lay = QVBoxLayout(calib_card)
        cc_lay.setContentsMargins(10, 8, 10, 8)
        cc_lay.setSpacing(6)
        cc_title = QLabel("K 系数标定")
        cc_title.setStyleSheet(
            "color:#5eead4;font-size:12px;font-weight:bold;"
            "background:transparent;border:none;"
        )
        cc_lay.addWidget(cc_title)
        cc_hint = QLabel("在不同已知距离处采集 Tz，计算 K = 距离 / |Tz|")
        cc_hint.setStyleSheet(
            "color:#64748b;font-size:10px;font-style:italic;"
            "background:transparent;border:none;"
        )
        cc_hint.setWordWrap(True)
        cc_lay.addWidget(cc_hint)

        _spin_ss = (
            "QSpinBox{background:#0a0f1a;color:#e2e8f0;border:1px solid #1e293b;"
            "border-radius:4px;padding:2px 4px;font-size:11px;font-family:Consolas;}"
            "QSpinBox:focus{border-color:#14b8a6;}"
            "QSpinBox::up-button,QSpinBox::down-button{width:12px;border:none;background:#1e293b;}"
        )

        dist_row = QHBoxLayout(); dist_row.setSpacing(6)
        dist_lbl = QLabel("已知距离")
        dist_lbl.setStyleSheet("color:#94a3b8;font-size:11px;background:transparent;border:none;")
        dist_lbl.setFixedWidth(52)
        dist_row.addWidget(dist_lbl)
        self.calib_dist_spin = QSpinBox()
        self.calib_dist_spin.setRange(50, 3000)
        self.calib_dist_spin.setValue(300)
        self.calib_dist_spin.setStyleSheet(_spin_ss)
        dist_row.addWidget(self.calib_dist_spin, 1)
        dist_unit = QLabel("mm")
        dist_unit.setFixedWidth(22)
        dist_unit.setStyleSheet("color:#64748b;font-size:11px;background:transparent;border:none;")
        dist_row.addWidget(dist_unit)
        cc_lay.addLayout(dist_row)

        frames_row = QHBoxLayout(); frames_row.setSpacing(6)
        frames_lbl = QLabel("采样帧数")
        frames_lbl.setStyleSheet("color:#94a3b8;font-size:11px;background:transparent;border:none;")
        frames_lbl.setFixedWidth(52)
        frames_row.addWidget(frames_lbl)
        self.calib_frames_spin = QSpinBox()
        self.calib_frames_spin.setRange(5, 500)
        self.calib_frames_spin.setValue(30)
        self.calib_frames_spin.setStyleSheet(_spin_ss)
        frames_row.addWidget(self.calib_frames_spin, 1)
        frames_unit = QLabel("帧")
        frames_unit.setFixedWidth(22)
        frames_unit.setStyleSheet("color:#64748b;font-size:11px;background:transparent;border:none;")
        frames_row.addWidget(frames_unit)
        cc_lay.addLayout(frames_row)

        # 实时 Tz / K 显示
        live_row = QHBoxLayout(); live_row.setSpacing(10)
        self.calib_tz_lbl = QLabel("Tz: --")
        self.calib_tz_lbl.setStyleSheet(
            "color:#e2e8f0;font-size:11px;font-family:Consolas;"
            "background:transparent;border:none;"
        )
        self.calib_k_lbl = QLabel("K: --")
        self.calib_k_lbl.setStyleSheet(
            "color:#fbbf24;font-size:11px;font-family:Consolas;font-weight:bold;"
            "background:transparent;border:none;"
        )
        self.calib_n_lbl = QLabel("采样: 0/30")
        self.calib_n_lbl.setStyleSheet(
            "color:#94a3b8;font-size:11px;font-family:Consolas;"
            "background:transparent;border:none;"
        )
        live_row.addWidget(self.calib_tz_lbl)
        live_row.addWidget(self.calib_k_lbl)
        live_row.addWidget(self.calib_n_lbl)
        live_row.addStretch()
        cc_lay.addLayout(live_row)

        self.calib_start_btn = QPushButton("开始采集")
        self.calib_start_btn.setObjectName("csvBtn")
        self.calib_start_btn.clicked.connect(self._calib_start)
        cc_lay.addWidget(self.calib_start_btn)
        tcl.addWidget(calib_card)

        # 标定记录表（stretch 填充剩余空间）
        self.calib_table = QTableWidget(0, 3)
        self.calib_table.setHorizontalHeaderLabels(["距离(mm)", "K 值", "采样数"])
        self.calib_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.calib_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.calib_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.calib_table.setStyleSheet(
            "QTableWidget{background:#0a0f1a;color:#e2e8f0;border:1px solid #1e293b;"
            "font-size:11px;font-family:Consolas;gridline-color:#1e293b;}"
            "QHeaderView::section{background:#1a2332;color:#94a3b8;border:1px solid #1e293b;"
            "padding:3px;font-size:10px;font-weight:bold;}"
        )
        tcl.addWidget(self.calib_table, 1)

        # 结果行
        self.calib_result_lbl = QLabel("最终 K: --")
        self.calib_result_lbl.setStyleSheet(
            "color:#22d3ee;font-size:13px;font-weight:bold;font-family:Consolas;"
            "background:transparent;"
        )
        tcl.addWidget(self.calib_result_lbl)

        calib_grid = QGridLayout()
        calib_grid.setSpacing(6)
        _cb = [
            ("计算 K 值",  self._calib_compute,    "sendBtn"),
            ("应用 K 值",  self._calib_apply,      "csvBtn"),
            ("导出 CSV",   self._calib_export_csv, "sendBtn"),
            ("清除数据",   self._calib_clear,      "clearBtn"),
        ]
        for idx, (text, slot, obj_name) in enumerate(_cb):
            btn = QPushButton(text)
            btn.setObjectName(obj_name)
            btn.clicked.connect(slot)
            calib_grid.addWidget(btn, idx // 2, idx % 2)
        tcl.addLayout(calib_grid)

        tabs.addTab(tab_calib, "距离标定")

        gear_btn = QToolButton()
        gear_btn.setText("⚙")
        gear_btn.setStyleSheet(
            "QToolButton{color:#94a3b8;font-size:16px;background:transparent;"
            "border:none;padding:2px 6px;}"
            "QToolButton:hover{color:#e2e8f0;background:#1e293b;border-radius:4px;}"
        )
        gear_btn.setToolTip("CSV 保存路径设置")
        gear_btn.clicked.connect(self._open_csv_path_settings)
        tabs.setCornerWidget(gear_btn, Qt.TopRightCorner)

        rl.addWidget(tabs, 1)

        # ── 日志 ──
        rl.addWidget(self._section("日志"))
        self.log_text = QTextEdit()
        self.log_text.setObjectName("logText")
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumHeight(130)
        rl.addWidget(self.log_text)

        # ── 操作按钮（日志下方）──
        btn_row = QHBoxLayout(); btn_row.setSpacing(6)
        self.csv_btn = QPushButton("开始记录 CSV")
        self.csv_btn.setObjectName("csvBtn")
        self.csv_btn.clicked.connect(self.toggle_csv)
        btn_row.addWidget(self.csv_btn)
        btn_clear = QPushButton("清除日志")
        btn_clear.setObjectName("clearBtn")
        btn_clear.clicked.connect(self.clear_log)
        btn_row.addWidget(btn_clear)
        rl.addLayout(btn_row)
        main_h.addWidget(right)

        root_lay.addLayout(main_h, 1)

        # ── 底栏：曲线 ──
        bottom = QFrame(); bottom.setObjectName("bottomPanel"); bottom.setFixedHeight(200)
        bl = QVBoxLayout(bottom); bl.setContentsMargins(4, 4, 4, 4)
        if HAS_MPL:
            self._init_charts(bl)
        else:
            hint = QLabel("安装 matplotlib 可显示实时曲线  pip install matplotlib")
            hint.setStyleSheet("color:#475569;font-size:11px;background:transparent;")
            hint.setAlignment(Qt.AlignCenter)
            bl.addWidget(hint)
        root_lay.addWidget(bottom)

    @staticmethod
    def _section(text):
        lbl = QLabel(text)
        lbl.setStyleSheet(
            "color:#64748b;font-size:11px;font-weight:bold;"
            "background:transparent;padding:6px 0 2px 2px;"
            "font-family:'Microsoft YaHei';"
        )
        return lbl

    @staticmethod
    def _divider():
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet("background:#1e293b;")
        return line

    def _init_charts(self, layout):
        self.fig = Figure(figsize=(14, 2.2), dpi=80, facecolor="#111827")
        self.fig.subplots_adjust(left=0.04, right=0.98, top=0.82, bottom=0.22,
                                wspace=0.25)
        cfgs = [
            ("距离 D (mm)", "#f59e0b"),
            ("模拟舵角 (°)", "#e879f9"),
            ("模拟推力 (%)", "#fb923c"),
        ]
        self.ax_list, self.line_list = [], []
        for i, (title, color) in enumerate(cfgs):
            ax = self.fig.add_subplot(1, 3, i + 1)
            ax.set_facecolor("#0f172a")
            ax.set_title(title, color="#e5e7eb", fontsize=9, pad=4)
            ax.tick_params(colors="#64748b", labelsize=7)
            for sp in ax.spines.values():
                sp.set_color("#334155")
            ax.grid(True, color="#1e3a5f", linewidth=0.5, alpha=0.5)
            line, = ax.plot([], [], color=color, linewidth=1.2)
            self.ax_list.append(ax)
            self.line_list.append(line)
        self.chart_canvas = FigureCanvasQTAgg(self.fig)
        layout.addWidget(self.chart_canvas)

    # ────────────────────────────────────────────────────
    #  服务器 & 定时器
    # ────────────────────────────────────────────────────
    def _setup_server(self):
        self.server = TelemetryServer()
        self.server.data_received.connect(self._on_data)
        self.server.image_received.connect(self._on_image)
        self.server.log_message.connect(self._log)
        self.server.pong_received.connect(self._on_pong)
        self.server.disconnected.connect(self._on_disconnect)
        self.server.start()
        self.server.start_udp_proxy(9001)

    def _setup_timers(self):
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(500)

        self._ping_timer = QTimer(self)
        self._ping_timer.timeout.connect(self._send_ping)
        self._ping_timer.start(2000)

    def _tick(self):
        if self.data_valid and self.last_update_time > 0:
            if time.time() - self.last_update_time > 3:
                self._reset_ui("超过 3s 无数据，请检查连接")
        self._update_charts()

    # ────────────────────────────────────────────────────
    #  信号槽 (数据 / 图像 / 断连)
    # ────────────────────────────────────────────────────
    def _on_data(self, data):
        self.latest_data = data
        now = time.time()
        self.last_update_time = now
        self.data_valid = True

        state = data["state"]
        is_manual = now < self._manual_until

        # ── 判定当前模式 ──
        if is_manual:
            mode = "MANUAL"
        elif state == "LOCK":
            mode = "AUTO_LOCK"
        else:
            mode = "AUTO_LOST"

        # ── 连接状态指示 ──
        if state == "LOCK":
            suffix = " · LOCK" + (" [手动]" if is_manual else "")
            self.conn_label.setText("已连接" + suffix)
            self.conn_dot.setStyleSheet("color:#22c55e;font-size:14px;background:transparent;")
            self.conn_frame.setStyleSheet(
                "QFrame{background:rgba(34,197,94,0.06);border-radius:14px;}"
            )
        else:
            self.conn_label.setText("已连接 · LOST")
            self.conn_dot.setStyleSheet("color:#f59e0b;font-size:14px;background:transparent;")
            self.conn_frame.setStyleSheet(
                "QFrame{background:rgba(245,158,11,0.06);border-radius:14px;}"
            )

        # ── 更新传感器原始值卡片（始终更新）──
        for key, card in self.cards.items():
            if key in data:
                if key == "pan":
                    card.set_value(data[key] / 10.0 - 135.0, "{:+.1f}")
                elif key == "tilt":
                    card.set_value(data[key] / 10.0 - 90.0, "{:+.1f}")
                else:
                    card.set_value(data[key])

        pan_off  = data.get("pan", 1350) / 10.0 - 135.0
        tilt_off = data.get("tilt", 900) / 10.0 - 90.0
        d = data.get("d", 0)

        # ── 模拟控制量（仅 AUTO_LOCK 时计算）──
        if mode == "AUTO_LOCK" and d > 0:
            if not self._prev_auto_lock:
                self._thrust_pid.reset()
                self._rudder_pd.reset()
            # PD 舵角（带距离自适应增益）
            rudder = self._rudder_pd.compute(pan_off, d, now)
            # PID 推力（带转弯减速：大舵角时降低推力）
            thrust_raw = self._thrust_pid.compute(d, now)
            cos_factor = math.cos(math.radians(abs(rudder)))
            thrust = thrust_raw * cos_factor
            self._prev_auto_lock = True
        else:
            rudder = 0.0
            thrust = 0.0
            if self._prev_auto_lock:
                self._thrust_pid.reset()
                self._rudder_pd.reset()
            self._prev_auto_lock = False

        self.cards["rudder"].set_value(rudder, "{:+.1f}")
        self.cards["thrust"].set_value(thrust, "{:.0f}")

        # ── 历史曲线（始终记录，非 AUTO_LOCK 时控制量为 0）──
        self.history["t"].append(now - self._t0)
        self.history["d"].append(d)
        self.history["rudder"].append(rudder)
        self.history["thrust"].append(thrust)

        self._write_csv(data, pan_off, tilt_off, rudder, thrust, mode)

        self.radar.update_data(data.get("d", 0), data.get("w", 0),
                               data.get("pan", 1350), data.get("tilt", 900),
                               state)

        # ── STM32 / 云台在线指示 ──
        if data.get("stm32_online", 0) == 1:
            self.stm32_dot.setStyleSheet("color:#22c55e;font-size:20px;background:transparent;")
            self.stm32_lbl.setText("云台在线")
        else:
            self.stm32_dot.setStyleSheet("color:#ef4444;font-size:20px;background:transparent;")
            self.stm32_lbl.setText("云台离线")

        # ── 标定 Tz 采样 ──
        tz = data.get("tz_x1000", 0) / 1000.0
        if self._calib_collecting and tz > 0.001:
            dist = self.calib_dist_spin.value()
            k = dist / tz
            d_measured = 62.5 * tz
            self._calib_tz_samples.append(tz)
            self._calib_raw_data.append((dist, tz, k, d_measured))
            n = len(self._calib_tz_samples)
            target = self.calib_frames_spin.value()
            self.calib_tz_lbl.setText("Tz: {:.3f}".format(tz))
            self.calib_k_lbl.setText("K: {:.3f}".format(k))
            self.calib_n_lbl.setText("采样: {}/{}".format(n, target))
            if n >= target:
                self._calib_record()

    def _on_image(self, jpg_bytes):
        img = QImage.fromData(jpg_bytes)
        if img.isNull():
            return
        pix = QPixmap.fromImage(img)
        scaled = pix.scaled(self.img_label.size(),
                            Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.img_label.setPixmap(scaled)

    def _on_disconnect(self):
        self._reset_ui("OpenMV 已断开，等待重连")

    def _reset_ui(self, conn_text):
        self.latest_data = None
        self.last_update_time = 0
        self.data_valid = False
        for card in self.cards.values():
            card.reset()
        self.conn_dot.setStyleSheet("color:#ef4444;font-size:14px;background:transparent;")
        self.conn_label.setText(conn_text)
        self.conn_frame.setStyleSheet(
            "QFrame{background:rgba(239,68,68,0.06);border-radius:14px;}"
        )
        self.img_label.clear()
        self.img_label.setText("等待图像...")
        self.radar.update_data(0, 0, 1350, 900, "LOST")
        self.rtt_label.setText("")
        self._thrust_pid.reset()
        self._rudder_pd.reset()
        self._prev_auto_lock = False

    # ────────────────────────────────────────────────────
    #  操作
    # ────────────────────────────────────────────────────
    def toggle_csv(self):
        if not self.csv_enabled:
            try:
                save_dir = self.csv_dir_telemetry
                os.makedirs(save_dir, exist_ok=True)
                fname = time.strftime("apriltag_%Y-%m-%d_%H-%M-%S.csv")
                fpath = os.path.join(save_dir, fname)
                self.csv_file = open(fpath, "w", newline="", encoding="utf-8-sig")
                self.csv_writer = csv.writer(self.csv_file)
                self.csv_writer.writerow([
                    "pc_time", "elapsed_s",
                    "state", "mode", "id", "d_mm", "x_mm", "y_mm", "w_deg",
                    "fps", "pan_raw", "tilt_raw", "lost_count",
                    "pan_offset_deg", "tilt_offset_deg",
                    "rudder_deg", "thrust_pct",
                    "rtt_ms", "tz_raw",
                ])
                self.csv_count = 0
                self.csv_start_time = time.time()
                self.csv_enabled = True
                self.csv_btn.setText("停止记录 (0)")
                self._log("CSV 记录已开启: " + fpath)
            except Exception as e:
                QMessageBox.critical(self, "错误", "无法创建 CSV：{}".format(e))
        else:
            self.csv_enabled = False
            self.csv_btn.setText("开始记录 CSV")
            if self.csv_file:
                try: self.csv_file.close()
                except: pass
            self._log("CSV 记录已停止，共 {} 条".format(self.csv_count))
            self.csv_file = None
            self.csv_writer = None
            self.csv_count = 0

    def _send_ping(self):
        self.server.send_ping()

    def _on_pong(self, rtt_ms):
        self._last_rtt_ms = rtt_ms
        self.rtt_label.setText("RTT {:.0f}ms".format(rtt_ms))

    def _send_pad_cmd(self, cmd):
        self._manual_until = time.time() + 3.0   # 手动操控期间暂停模拟控制
        self._thrust_pid.reset()
        self._rudder_pd.reset()
        self.server.send_command(cmd)

    def _on_target_dist_change(self, val):
        self._thrust_pid.setpoint = float(val)
        self._log("目标距离已设为 {}mm".format(val))

    def _on_family_change(self, family_name):
        for name, max_id in TAG_FAMILIES:
            if name == family_name:
                self.id_slider.setRange(-1, max_id)
                self.id_spin.setRange(-1, max_id)
                self.id_slider.setValue(-1)
                break

    def _send_pd_params(self):
        if not self.server.is_connected():
            self._log("未连接，无法发送")
            return
        family = self.family_combo.currentText()
        self.server.send_command("SET,TAG_FAMILY,{}".format(family))
        id_val = self.id_spin.value()
        self.server.send_command("SET,TRACK_ID,{}".format(id_val))
        vals = {k: sp.value() for k, sp in self.pd_spins.items()}
        cmd = "SET,PD,{Kp_yaw:.3f},{Kd_yaw:.3f},{Kp_pitch:.3f},{Kd_pitch:.3f}".format(**vals)
        self.server.send_command(cmd)
        id_text = "自动" if id_val == -1 else str(id_val)
        self._log("参数已发送: {}/ID={} Kp_y={Kp_yaw:.3f} Kd_y={Kd_yaw:.3f} "
                  "Kp_p={Kp_pitch:.3f} Kd_p={Kd_pitch:.3f}".format(
                      family, id_text, **vals))

    def _reset_pd_params(self):
        defaults = {"Kp_yaw": 0.14, "Kd_yaw": 0.015, "Kp_pitch": 0.12, "Kd_pitch": 0.02}
        for key, val in defaults.items():
            self.pd_spins[key].setValue(val)
        self._log("PD 参数已恢复默认")

    def clear_log(self):
        self.log_text.clear()

    def _open_csv_path_settings(self):
        dlg = CsvPathDialog(self.csv_dir_telemetry,
                            self.csv_dir_calibration, self)
        if dlg.exec() == QDialog.Accepted:
            t, c = dlg.paths()
            if t:
                self.csv_dir_telemetry = t
            if c:
                self.csv_dir_calibration = c
            self._log("CSV 路径已更新 → 遥测: {} | 标定: {}".format(
                self.csv_dir_telemetry, self.csv_dir_calibration))

    # ────────────────────────────────────────────────────
    #  标定
    # ────────────────────────────────────────────────────
    def _calib_start(self):
        self._calib_collecting = True
        self._calib_tz_samples = []
        target = self.calib_frames_spin.value()
        self.calib_start_btn.setText("采集中… 0/{}".format(target))
        self.calib_start_btn.setEnabled(False)
        self.calib_tz_lbl.setText("Tz: --")
        self.calib_k_lbl.setText("K: --")
        self.calib_n_lbl.setText("采样: 0/{}".format(target))
        self._log("标定：开始采集 {}mm × {}帧".format(
            self.calib_dist_spin.value(), target))

    def _calib_record(self):
        if not self._calib_tz_samples:
            self._log("标定：无有效采样")
            return
        dist = self.calib_dist_spin.value()
        avg_tz = sum(self._calib_tz_samples) / len(self._calib_tz_samples)
        if avg_tz < 0.001:
            self._log("标定：Tz 太小")
            return
        k_val = dist / avg_tz
        d_measured = 62.5 * avg_tz
        error_mm = d_measured - dist
        tz_min = min(self._calib_tz_samples)
        tz_max = max(self._calib_tz_samples)
        count = len(self._calib_tz_samples)
        self._calib_records.append((dist, k_val, count, avg_tz, tz_min, tz_max, d_measured, error_mm))
        row = self.calib_table.rowCount()
        self.calib_table.insertRow(row)
        self.calib_table.setItem(row, 0, QTableWidgetItem(str(dist)))
        self.calib_table.setItem(row, 1, QTableWidgetItem("{:.3f}".format(k_val)))
        self.calib_table.setItem(row, 2, QTableWidgetItem(str(count)))
        self._calib_collecting = False
        self._calib_tz_samples = []
        self.calib_start_btn.setText("开始采集")
        self.calib_start_btn.setEnabled(True)
        self._log("标定：{}mm → K={:.3f} D_est={:.1f}mm err={:+.1f}mm ({}帧, Tz={:.3f}~{:.3f})".format(
            dist, k_val, d_measured, error_mm, count, tz_min, tz_max))

    def _calib_compute(self):
        if not self._calib_records:
            self._log("标定：无记录，请先采集")
            return
        k_values = [r[1] for r in self._calib_records]
        self._calib_final_k = sum(k_values) / len(k_values)
        self.calib_result_lbl.setText("最终 K: {:.2f}".format(self._calib_final_k))
        self._log("标定：K = {:.2f} ({}组平均)".format(self._calib_final_k, len(k_values)))

    def _calib_apply(self):
        if self._calib_final_k is None:
            self._log("标定：请先计算 K")
            return
        self.server.send_command("SET,K_DIST,{:.2f}".format(self._calib_final_k))
        self._log("标定：已发送 K_DIST={:.2f}".format(self._calib_final_k))

    def _calib_export_csv(self):
        if not self._calib_raw_data:
            self._log("标定：无数据可导出")
            return
        save_dir = self.csv_dir_calibration
        os.makedirs(save_dir, exist_ok=True)
        path = os.path.join(save_dir, "calib_{}.csv".format(
            time.strftime("%Y%m%d_%H%M%S")))
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["dist_mm", "tz_raw", "k_value", "d_measured", "error_mm"])
                for row in self._calib_raw_data:
                    dist_mm, tz, k, d_meas = row
                    w.writerow([dist_mm, "{:.4f}".format(tz),
                                "{:.4f}".format(k),
                                "{:.1f}".format(d_meas),
                                "{:+.1f}".format(d_meas - dist_mm)])
                if self._calib_records:
                    w.writerow([])
                    w.writerow(["# 汇总", "dist_mm", "k_avg", "samples",
                                "tz_avg", "tz_min", "tz_max", "d_measured", "error_mm"])
                    for rec in self._calib_records:
                        dist, k, cnt, avg_tz, tz_min, tz_max, d_meas, err = rec
                        w.writerow(["", dist, "{:.4f}".format(k), cnt,
                                    "{:.4f}".format(avg_tz),
                                    "{:.4f}".format(tz_min),
                                    "{:.4f}".format(tz_max),
                                    "{:.1f}".format(d_meas),
                                    "{:+.1f}".format(err)])
                if self._calib_final_k is not None:
                    w.writerow([])
                    w.writerow(["# 最终 K", "{:.4f}".format(self._calib_final_k)])
            self._log("标定：已导出 → {}".format(path))
        except Exception as e:
            self._log("标定导出失败: {}".format(e))

    def _calib_clear(self):
        self._calib_records = []
        self._calib_tz_samples = []
        self._calib_raw_data = []
        self._calib_collecting = False
        self._calib_final_k = None
        self.calib_table.setRowCount(0)
        self.calib_result_lbl.setText("最终 K: --")
        self.calib_tz_lbl.setText("Tz: --")
        self.calib_k_lbl.setText("K: --")
        self.calib_n_lbl.setText("采样: 0/{}".format(self.calib_frames_spin.value()))
        self.calib_start_btn.setText("开始采集")
        self.calib_start_btn.setEnabled(True)
        self._last_rtt_ms = -1.0
        self._log("标定：记录已清除")

    # ────────────────────────────────────────────────────
    #  辅助
    # ────────────────────────────────────────────────────
    def _log(self, text):
        self.log_text.append("[{}] {}".format(time.strftime("%H:%M:%S"), text))
        doc = self.log_text.document()
        if doc.blockCount() > 500:
            cur = self.log_text.textCursor()
            cur.movePosition(cur.MoveOperation.Start)
            cur.movePosition(cur.MoveOperation.Down, cur.MoveMode.KeepAnchor,
                             doc.blockCount() - 500)
            cur.removeSelectedText()

    def _write_csv(self, data, pan_off, tilt_off, rudder, thrust, mode=""):
        if not self.csv_enabled or not self.csv_writer:
            return
        try:
            elapsed = time.time() - self.csv_start_time
            tz = data.get("tz_x1000", 0) / 1000.0
            rtt = "{:.1f}".format(self._last_rtt_ms) if self._last_rtt_ms >= 0 else ""
            self.csv_writer.writerow([
                time.strftime("%Y-%m-%d %H:%M:%S") + ".{:03d}".format(int(time.time() * 1000) % 1000),
                "{:.2f}".format(elapsed),
                data.get("state", ""), mode, data.get("id", ""),
                data.get("d", ""), data.get("x", ""), data.get("y", ""),
                data.get("w", ""), data.get("fps", ""),
                data.get("pan", ""), data.get("tilt", ""),
                data.get("lost_count", ""),
                "{:.1f}".format(pan_off), "{:.1f}".format(tilt_off),
                "{:.1f}".format(rudder), "{:.1f}".format(thrust),
                rtt, "{:.3f}".format(tz) if tz > 0 else "",
            ])
            self.csv_count += 1
            if self.csv_count % 10 == 0:
                self.csv_file.flush()
                self.csv_btn.setText("停止记录 ({})".format(self.csv_count))
        except Exception as e:
            self._log("CSV 写入失败: {}".format(e))

    def _update_charts(self):
        if not HAS_MPL or not hasattr(self, "fig"):
            return
        t = list(self.history["t"])
        if len(t) < 2:
            return
        for line, ax, key in zip(self.line_list, self.ax_list, ["d", "rudder", "thrust"]):
            vals = list(self.history[key])
            line.set_data(t, vals)
            ax.set_xlim(t[0], t[-1])
            if vals:
                vmin, vmax = min(vals), max(vals)
                margin = max(50, (vmax - vmin) * 0.15)
                ax.set_ylim(vmin - margin, vmax + margin)
        self.chart_canvas.draw_idle()

    def closeEvent(self, event):
        self.server.stop()
        self.server.wait(2000)
        if self.csv_file:
            try: self.csv_file.close()
            except: pass
        event.accept()


# ═════════════════════════════════════════════════════════
# 6. 入口
# ═════════════════════════════════════════════════════════
if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLESHEET)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())

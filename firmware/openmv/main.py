import sensor, image, time, math
from pyb import UART, LED

# =========================================================
#  增强版集成代码 (v11)
#  基于 v10 增加：
#    - TAG 包扩展：包含 stm32_online 和 tz_x1000（原始 Tz×1000）
#    - STM32 云台在线检测（2s 无 SRV 回传判定离线）
#    - PC 端远程标定支持：SET,K_DIST,<float> 运行时修改测距系数
#  v10 功能保留：
#    - PING/PONG 心跳回复（计算 RTT）
#    - 多 ID 追踪支持 (SET,TRACK_ID,<id>)
#    - 运行时标签家族切换 (SET,TAG_FAMILY,<name>)
#    - PD 参数远程调整转发 (SET,PD,...)
#
#  WiFi 扩展和 LCD 扩展共用 SPI 引脚，硬件上无法同时使用。
#  WIFI_ENABLED = 1 → WiFi 模式   WIFI_ENABLED = 0 → LCD 模式
#  UART→STM32 始终工作，不受模式影响。
# =========================================================

# =========================================================
# 1. WiFi / TCP 参数
# =========================================================
WIFI_ENABLED = 0          # 1 = WiFi 岸端监控, 0 = LCD 本地显示（二者互斥）

SSID = "A00000"
KEY  = "99999999"

# 填电脑（岸端）真实 IP
PC_IP   = "192.168.x.x"
PC_PORT = 9000

SEND_INTERVAL_MS      = 200    # WiFi 遥测包发送间隔（ms）
RECONNECT_INTERVAL_MS = 1000   # TCP 断线后重连最短间隔
SNAP_INTERVAL_MS      = 500    # 图像预览间隔（ms），0 = 每帧
SNAP_QUALITY          = 50     # JPEG 压缩质量
CMD_CHECK_EVERY_N     = 5      # 每 N 帧检查一次 PC 命令（含心跳）

# 调试时改 True，脱机运行保持 False（打印走 SPI 拖帧率）
ENABLE_PRINT = False

# =========================================================
# 2. AprilTag 参数
# =========================================================
TAG_FAMILY  = image.TAG36H11
K_DIST      = 62.5         # 测距系数（实测标定）：距离mm = |Tz| × K_DIST

FRAME_SIZE = sensor.QQVGA  # 160x120，与稳定版一致
IMG_W = 160
IMG_H = 120

c_x = IMG_W // 2
c_y = IMG_H // 2
f_x = (2.8 / 3.984) * IMG_W
f_y = (2.8 / 2.952) * IMG_H

# =========================================================
# 3. LCD 参数（与稳定版完全一致）
# =========================================================
LCD_W    = 128
LCD_H    = 160
TITLE_H  = 14
VIEW_W   = 128
VIEW_H   = 96
VIEW_X   = 0
VIEW_Y   = TITLE_H
BOTTOM_Y = VIEW_Y + VIEW_H
BOTTOM_H = LCD_H - BOTTOM_Y

# =========================================================
# 4. 舵机角度（由 STM32 回传更新，乘 10 的整数，如 1350 = 135.0°）
# =========================================================
pan_angle_x10  = 1350
tilt_angle_x10 = 900
stm32_state    = 0
last_stm32_ms  = 0              # 最后收到 SRV 回传的时间戳
stm32_online   = 0              # 1 = 2s 内有回传, 0 = 离线

# =========================================================
# 5. LED
# =========================================================
red_led   = LED(1)
green_led = LED(2)
blue_led  = LED(3)

last_blue_ms = 0
blue_on      = False

def led_all_off():
    red_led.off(); green_led.off(); blue_led.off()

def led_error():
    green_led.off(); blue_led.off(); red_led.on()

def led_lock():
    red_led.off(); blue_led.off(); green_led.on()

def led_lost():
    global last_blue_ms, blue_on
    red_led.off(); green_led.off()
    now = time.ticks_ms()
    if time.ticks_diff(now, last_blue_ms) >= 300:
        last_blue_ms = now
        blue_on = not blue_on
        if blue_on:
            blue_led.on()
        else:
            blue_led.off()

# =========================================================
# 6. 工具函数
# =========================================================
def norm_angle(deg):
    while deg > 180:
        deg -= 360
    while deg < -180:
        deg += 360
    return deg

# =========================================================
# 7. 全局状态
# =========================================================
wlan     = None
tcp_sock = None

last_send_ms      = 0
last_reconnect_ms = 0
last_snap_ms      = 0

lost_count = 0
cur_state  = "LOST"
cur_id     = -1

track_id    = -1             # -1 = 自动(最近), >=0 = 指定 ID
tag_family  = TAG_FAMILY     # 运行时可切换的标签家族

cur_d      = 0
cur_x      = 0
cur_y      = 0
cur_w      = 0
cur_fps    = 0
cur_tz_x1000 = 0                # 原始 |Tz| × 1000，供 PC 标定用

send_interval_ms = SEND_INTERVAL_MS

_fps_count = 0
_fps_timer = 0
_last_lost_uart_ms = 0    # LOST 时 UART 节流时间戳
_last_local_print_ms = 0  # 本地模式串口打印节流时间戳
_local_start_ms = 0       # 本地模式启动时间（用于计算 elapsed_s）

# =========================================================
# 8. WiFi / TCP 连接管理
# =========================================================
def wifi_connect():
    global wlan
    try:
        wlan = network.WINC()
        wlan.connect(SSID, key=KEY, security=wlan.WPA_PSK)
        t0 = time.ticks_ms()
        while (not wlan.isconnected()) and (time.ticks_diff(time.ticks_ms(), t0) < 10000):
            time.sleep_ms(200)
        if wlan.isconnected():
            if ENABLE_PRINT:
                print("[WiFi] ok:", wlan.ifconfig())
            return True
        return False
    except Exception as e:
        if ENABLE_PRINT:
            print("[WiFi] error:", e)
        return False

def tcp_connect():
    global tcp_sock
    try:
        tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        tcp_sock.settimeout(3)
        tcp_sock.connect((PC_IP, PC_PORT))
        tcp_sock.settimeout(0.001)
        return True
    except:
        try:
            tcp_sock.close()
        except:
            pass
        tcp_sock = None
        return False

def wifi_init_all():
    if not wifi_connect():
        return False
    return tcp_connect()

def tcp_reconnect():
    global tcp_sock, last_reconnect_ms
    now = time.ticks_ms()
    if time.ticks_diff(now, last_reconnect_ms) < RECONNECT_INTERVAL_MS:
        return False
    last_reconnect_ms = now
    try:
        if tcp_sock:
            tcp_sock.close()
    except:
        pass
    tcp_sock = None
    try:
        if wlan is None or (not wlan.isconnected()):
            wifi_connect()
    except:
        wifi_connect()
    return tcp_connect()

# =========================================================
# 9. WiFi 遥测发送
# =========================================================
_pong_ts = None            # 缓存待发 PONG 时间戳，避免在 recv 上下文中直接 send

def send_telemetry():
    global tcp_sock, last_send_ms, _pong_ts
    now = time.ticks_ms()
    if time.ticks_diff(now, last_send_ms) < send_interval_ms:
        return
    last_send_ms = now
    if tcp_sock is None:
        tcp_reconnect()
        return
    # 如果有待发的 PONG，拼到遥测包前面一起发
    prefix = ""
    if _pong_ts is not None:
        prefix = "$PONG,%s#" % _pong_ts
        _pong_ts = None
    # 判定 STM32 是否在线（2s 无 SRV 回传 → 离线）
    stm32_online = 1 if time.ticks_diff(now, last_stm32_ms) < 2000 else 0
    packet = prefix + "$TAG,%d,%s,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d#" % (
        cur_id, cur_state, cur_d, cur_x, cur_y, cur_w,
        cur_fps, pan_angle_x10, tilt_angle_x10, lost_count,
        stm32_online, cur_tz_x1000
    )
    try:
        tcp_sock.send(packet.encode())
    except:
        try:
            tcp_sock.close()
        except:
            pass
        tcp_sock = None

# =========================================================
# 10. WiFi 图像预览发送
# =========================================================
def send_snapshot(img):
    global last_snap_ms, tcp_sock
    if tcp_sock is None or img is None:
        return
    if SNAP_INTERVAL_MS > 0:
        now = time.ticks_ms()
        if time.ticks_diff(now, last_snap_ms) < SNAP_INTERVAL_MS:
            return
        last_snap_ms = now
    try:
        jpg = img.compress(quality=SNAP_QUALITY)
        tcp_sock.settimeout(2)
        tcp_sock.send(("$IMG,%d#" % jpg.size()).encode())
        tcp_sock.send(jpg)
        tcp_sock.settimeout(0.001)
    except:
        try:
            tcp_sock.close()
        except:
            pass
        tcp_sock = None

# =========================================================
# 11. WiFi 命令接收
# =========================================================
_TAG_FAMILY_MAP = {}
for _name in ("TAG16H5", "TAG25H9", "TAG36H10", "TAG36H11", "ARTOOLKIT"):
    try:
        _TAG_FAMILY_MAP[_name] = getattr(image, _name)
    except AttributeError:
        pass

def handle_command(cmd):
    global send_interval_ms, track_id, tag_family, _pong_ts, K_DIST
    cmd = cmd.strip()
    if cmd.startswith("$"):
        cmd = cmd[1:]
    parts = cmd.split(",")

    # ---- PING/PONG 心跳（只缓存，由 send_telemetry 统一发出）----
    if len(parts) >= 2 and parts[0] == "PING":
        _pong_ts = parts[1]
        return

    # ---- SET 命令 ----
    if len(parts) >= 3 and parts[0] == "SET":
        if parts[1] == "SEND_MS":
            try:
                v = int(parts[2])
                send_interval_ms = max(50, min(2000, v))
            except:
                pass
        elif parts[1] == "TRACK_ID":
            try:
                track_id = int(parts[2])
            except:
                pass
        elif parts[1] == "TAG_FAMILY":
            if parts[2] in _TAG_FAMILY_MAP:
                tag_family = _TAG_FAMILY_MAP[parts[2]]
        elif parts[1] == "PD":
            uart.write("$SET,PD,%s#" % ",".join(parts[2:]))
        elif parts[1] == "K_DIST":
            try:
                v = float(parts[2])
                if 10.0 < v < 200.0:
                    K_DIST = v
            except:
                pass

    # ---- CMD 命令（直接转发 STM32）----
    elif len(parts) >= 2 and parts[0] == "CMD":
        uart.write("$%s#" % cmd)


def check_pc_command():
    global tcp_sock
    if tcp_sock is None:
        return
    try:
        data = tcp_sock.recv(256)
    except:
        return
    if not data:
        return
    for c in data.decode("utf-8").split("#"):
        c = c.strip()
        if c:
            handle_command(c)

# =========================================================
# 12. 传感器初始化（两种模式通用）
# =========================================================
sensor.reset()
sensor.set_pixformat(sensor.RGB565)
sensor.set_framesize(FRAME_SIZE)
sensor.skip_frames(time=2000)
sensor.set_auto_gain(False)
sensor.set_auto_whitebal(False)

uart  = UART(3, 115200)
clock = time.clock()
_uart_buf = b""

def read_stm32_servo():
    global pan_angle_x10, tilt_angle_x10, stm32_state, _uart_buf, last_stm32_ms
    avail = uart.any()
    if avail <= 0:
        return
    chunk = uart.read(avail)
    if chunk is None:
        return
    _uart_buf += chunk
    while True:
        start = _uart_buf.find(b"$SRV,")
        if start < 0:
            _uart_buf = _uart_buf[-40:] if len(_uart_buf) > 40 else _uart_buf
            return
        end = _uart_buf.find(b"#", start)
        if end < 0:
            _uart_buf = _uart_buf[start:]
            return
        pkt = _uart_buf[start+5:end]
        _uart_buf = _uart_buf[end+1:]
        try:
            parts = pkt.split(b",")
            if len(parts) == 3:
                pan_angle_x10  = int(parts[0])
                tilt_angle_x10 = int(parts[1])
                stm32_state    = int(parts[2])
                last_stm32_ms  = time.ticks_ms()
        except:
            pass

# =========================================================
# 13. 模式初始化（互斥：WiFi 或 LCD，共用 SPI 不能共存）
# =========================================================
lcd = None
ui  = None

if WIFI_ENABLED:
    import network
    import socket

    led_error()
    if wifi_init_all():
        led_all_off()
        for _ in range(2):
            green_led.on();  time.sleep_ms(150)
            green_led.off(); time.sleep_ms(150)
    led_all_off()
else:
    import display
    lcd = display.SPIDisplay(vflip=True, hmirror=True)
    ui  = image.Image(LCD_W, LCD_H, sensor.RGB565)

# =========================================================
# 14. 主循环
# =========================================================
_cmd_n = 0

try:
    while True:
        clock.tick()
        img = sensor.snapshot()

        # --- FPS 统计 ---
        _fps_count += 1
        _now = time.ticks_ms()
        if time.ticks_diff(_now, _fps_timer) >= 1000:
            cur_fps = _fps_count
            _fps_count = 0
            _fps_timer = _now

        # --- AprilTag 检测（每帧都检测，QQVGA 足够快）---
        tags = img.find_apriltags(
            families=tag_family,
            fx=f_x, fy=f_y, cx=c_x, cy=c_y
        )

        locked   = False
        best_tag = None

        if tags:
            if track_id >= 0:
                for tag in tags:
                    if tag.id == track_id:
                        best_tag = tag
                        break
            else:
                best_score = 999999
                for tag in tags:
                    dx = tag.cx - c_x
                    dy = tag.cy - c_y
                    score = dx * dx + dy * dy
                    if score < best_score:
                        best_score = score
                        best_tag = tag

        if best_tag:
            locked = True
            led_lock()

            # ---- 统一距离换算（mm）----
            err_x       = best_tag.cx - c_x
            err_y       = best_tag.cy - c_y
            tz_abs      = abs(best_tag.z_translation)
            d_mm        = int(tz_abs * K_DIST)
            x_mm        = int(best_tag.x_translation * K_DIST)
            y_mm        = int(best_tag.y_translation * K_DIST)
            cur_tz_x1000 = int(tz_abs * 1000)
            yaw_angle   = math.degrees(best_tag.rotation)

            # ---- UART 数据（给 STM32 舵机控制）----
            uart.write("$%d,%d,%d,%d,%d#\n" % (
                best_tag.id,
                d_mm,
                int(err_x),
                int(err_y),
                int(yaw_angle)
            ))

            # ---- WiFi 遥测数据（毫米单位，给电脑端监控用）----
            cur_state = "LOCK"
            cur_id    = best_tag.id
            cur_d     = d_mm
            cur_x     = x_mm
            cur_y     = y_mm
            cur_w     = int(norm_angle(math.degrees(best_tag.y_rotation)))
            lost_count = 0

            # ---- 图像标注 ----
            img.draw_rectangle(best_tag.rect, color=(255, 0, 0), thickness=2)
            img.draw_cross(best_tag.cx, best_tag.cy, color=(0, 255, 0), size=10, thickness=2)
            img.draw_line(c_x, c_y, best_tag.cx, best_tag.cy, color=(0, 255, 255), thickness=1)

        else:
            led_lost()
            # LOST 时每 300ms 才发一次 UART（须 < STM32 COMM_TIMEOUT 500ms）
            if time.ticks_diff(_now, _last_lost_uart_ms) >= 300:
                uart.write("$-1,0,0,0,0#\n")
                _last_lost_uart_ms = _now

            cur_state  = "LOST"
            cur_id     = -1
            cur_d = 0; cur_x = 0; cur_y = 0; cur_w = 0
            cur_tz_x1000 = 0
            lost_count += 1

        # 画面中心十字
        img.draw_cross(c_x, c_y, color=(255, 255, 0), size=6, thickness=1)
        img.draw_circle(c_x, c_y, 8, color=(255, 255, 0), thickness=1)

        # --- 接收 STM32 回传的舵机角度 ---
        read_stm32_servo()

        # --- 模式分支 ---
        if WIFI_ENABLED:
            # WiFi 模式：遥测 + 图像预览发送到 PC
            send_telemetry()
            send_snapshot(img)
            _cmd_n += 1
            if _cmd_n >= CMD_CHECK_EVERY_N:
                _cmd_n = 0
                check_pc_command()
        else:
            # LCD 模式：本地 TFT 显示（与稳定版完全一致）
            ui.clear()
            ui.draw_rectangle(0, 0, LCD_W, TITLE_H, color=(35, 70, 120), fill=True)
            ui.draw_string(22, 3, "AprilTag View", color=(255, 255, 255), scale=1)
            ui.draw_line(0, TITLE_H - 1, LCD_W, TITLE_H - 1, color=(180, 180, 180), thickness=1)
            ui.draw_rectangle(VIEW_X, VIEW_Y, VIEW_W, VIEW_H, color=(120, 120, 120), thickness=1)
            ui.draw_image(img, VIEW_X, VIEW_Y, x_scale=VIEW_W / 160.0, y_scale=VIEW_H / 120.0)
            ui.draw_rectangle(0, BOTTOM_Y, LCD_W, BOTTOM_H, color=(18, 18, 18), fill=True)
            ui.draw_line(0, BOTTOM_Y, LCD_W, BOTTOM_Y, color=(90, 90, 90), thickness=1)
            status_y = BOTTOM_Y + 8
            if locked:
                ui.draw_circle(12, status_y + 4, 4, color=(0, 255, 0), fill=True)
                ui.draw_string(24, status_y, "LOCK", color=(255, 255, 255), scale=1)
            else:
                ui.draw_circle(12, status_y + 4, 4, color=(255, 80, 80), fill=True)
                ui.draw_string(24, status_y, "LOST", color=(255, 255, 255), scale=1)
            ui.draw_string(86, status_y, "TAG", color=(150, 200, 255), scale=1)
            ui.draw_line(8, BOTTOM_Y + 24, 120, BOTTOM_Y + 24, color=(60, 60, 60), thickness=1)
            ui.draw_string(32, BOTTOM_Y + 30, "APRILTAG", color=(180, 180, 180), scale=1)
            lcd.write(ui)

            # 本地模式串口打印（200ms 间隔，与 WiFi 遥测频率一致）
            # 输出格式: elapsed_s,state,fps,d_mm,id
            # 通过 OpenMV IDE 终端复制即可得到 CSV 数据
            if time.ticks_diff(_now, _last_local_print_ms) >= 200:
                _last_local_print_ms = _now
                if _local_start_ms == 0:
                    _local_start_ms = _now
                _elapsed = time.ticks_diff(_now, _local_start_ms) / 1000.0
                _st = "LOCK" if locked else "LOST"
                _did = cur_id if locked else -1
                _dd = cur_d if locked else 0
                print("%.2f,%s,%d,%d,%d" % (_elapsed, _st, cur_fps, _dd, _did))

            #time.sleep_ms(20)

except Exception as e:
    if ENABLE_PRINT:
        print("[CRASH]", e)
    while True:
        red_led.toggle()
        time.sleep_ms(200)

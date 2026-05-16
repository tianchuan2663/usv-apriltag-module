# 基于 AprilTag 的无人船定位模块设计与制作

本仓库是本科毕业设计项目《基于 AprilTag 的无人船定位模块设计与制作》的公开整理版。项目面向无人船近岸靠泊、双船对接等近距离相对定位场景，制作了一套基于 AprilTag 视觉基准标记的定位辅助模块。系统由 OpenMV 视觉端、STM32 云台控制端、PC 岸端监测软件、实验分析脚本、机械结构件和论文 LaTeX 源码组成。

当前系统属于桌面实验和模块级原型验证，不是完整无人船闭环控制系统。PC 端的舵角、推力等显示量用于辅助观察和算法原型验证，尚未直接接入真实船体推进器。

## 项目结构

```text
.
├── firmware/
│   ├── openmv/          # OpenMV AprilTag 识别、测距、WiFi/TFT 模式与 UART 输出
│   └── stm32-keil/      # STM32F103C8T6 Keil 工程、云台 PD 控制与状态机
├── software/
│   └── pc-monitor/      # PC 岸端监测软件、依赖和 PyInstaller 打包配置
├── analysis/
│   ├── data/            # 实验 CSV 数据
│   ├── figures/         # 分析脚本生成的实验图
│   └── scripts/         # 实验分析与绘图脚本
├── hardware/
│   └── mechanical/      # 3D 打印结构件与 OpenSCAD 文件
├── thesis/
│   └── latex/           # 当前毕业论文 LaTeX 源码与章节图片
└── README.md            # 本文件
```

`_archive/` 为本地归档目录，包含旧手册、AI 协作记录、历史备份、AIGC 报告、参考文献 PDF、临时脚本和构建产物，默认不进入 Git。

## 系统组成

### OpenMV 视觉端

入口文件：`firmware/openmv/main.py`

- 硬件：OpenMV H7 Plus + OV5640。
- 标签族：`TAG36H11`。
- 测距方式：使用 AprilTag `z_translation` 和标定系数 `K_DIST = 62.5`，距离估计为 `D = |Tz| * K_DIST`。
- 通信：UART3 以 115200 baud 向 STM32 输出目标像素偏差；WiFi TCP 向 PC 输出遥测数据。
- 显示模式：`WIFI_ENABLED = 1` 为 WiFi 岸端监测，`WIFI_ENABLED = 0` 为 TFT 本地显示；两者受扩展板 SPI 引脚限制，硬件上互斥。
- 网络默认值：热点名 `A00000`，密码 `99999999` 可以保留；烧录前需要把 `PC_IP = "192.168.x.x"` 改为 PC 当前局域网地址。

OpenMV 到 STM32 的 UART 包：

```text
$ID,D,X,Y,W#
```

其中 `X/Y` 是标签中心相对图像中心的像素偏差，供 STM32 云台控制使用。

OpenMV 到 PC 的遥测包：

```text
$TAG,ID,STATE,D,X,Y,W,FPS,PAN,TILT,LOST,STM32_ONLINE,TZx1000#
```

其中 `X/Y` 是 AprilTag 平移量换算后的毫米值，供 PC 显示和 CSV 记录使用；不要与 UART 控制链路中的像素 `X/Y` 混用。

### STM32 控制端

工程目录：`firmware/stm32-keil/project/`

- 主控：STM32F103C8T6。
- 主程序：`User/main.c`。
- 串口解析：`System/chuanko.c`、`System/chuanko.h`。
- PWM/舵机：`System/PWM.c`、`System/Servo.c`。
- 舵机初始角：水平 135 度，垂直 90 度。
- USART1：115200 baud，与 OpenMV UART3 通信。
- 状态机：启动回中、启动搜索、正常追踪、丢目标等待、重搜索、回中待机、手动控制。

用 Keil uVision 打开：

```text
firmware/stm32-keil/project/project.uvprojx
```

### PC 岸端监测软件

入口文件：`software/pc-monitor/usv_apriltag_monitor.py`

主要功能：

- 监听 OpenMV TCP 遥测，默认端口 `9000`。
- 显示目标距离、平移量、姿态角、FPS、云台角度、连接状态和 RTT。
- 提供雷达图、实时曲线、图像预览、CSV 记录、距离标定、云台 JOG 控制、PD 参数调节和 UDP 命令代理。
- 默认 CSV 输出到 `analysis/data/telemetry/` 和 `analysis/data/calibration/`。

运行源码：

```powershell
cd software\pc-monitor
py -m pip install -r requirements.txt
py usv_apriltag_monitor.py
```

打包为 Windows 单文件 exe：

```powershell
cd software\pc-monitor
.\build.bat
```

打包输出位于 `software/pc-monitor/dist/`，该目录默认不入 Git。

## 实验数据与复现

实验数据位于 `analysis/data/`，绘图脚本位于 `analysis/scripts/`。`analysis/figures/` 只保留当前实验分析结果的 PNG 图表；论文正文引用图统一放在 `thesis/latex/images/chapter*/` 下。

建议在仓库根目录运行脚本：

```powershell
py analysis\scripts\exp1_accuracy.py
py analysis\scripts\exp2_tracking.py
py analysis\scripts\exp3_recovery.py
py analysis\scripts\exp4_fps.py
py analysis\scripts\exp5_latency.py
```

实验六脚本 `exp6_range.py` 已保留，但当前数据采集尚未作为论文主结果使用。若重新生成论文图表，需要同步检查 `thesis/latex/includes/` 中的正文结论，尤其是测距误差边界值。

## 论文源码

论文工程位于 `thesis/latex/`，当前采用 XeLaTeX + biber：

```powershell
cd thesis\latex
xelatex -interaction=nonstopmode main.tex
biber main.bcf
xelatex -interaction=nonstopmode main.tex
xelatex -interaction=nonstopmode main.tex
```

论文图片由 `main.tex` 中的 `\graphicspath{{images/}}` 指向 `thesis/latex/images/`，并按章节放在 `chapter02` 至 `chapter05` 子目录中；正文插图统一使用 PNG。生成的 `main.pdf` 和 LaTeX 中间产物默认不提交到 Git。

## 硬件与结构件

机械结构文件位于 `hardware/mechanical/`，包括 OpenSCAD 标签模型、舵机底座、模块安装底架、电源模块外壳、屏幕外壳和相关 STL/3MF 文件。

典型硬件连接：

- OpenMV UART3 TX(P4) 到 STM32 USART1 RX(PA10)。
- STM32 USART1 TX(PA9) 到 OpenMV UART3 RX(P5)。
- OpenMV、STM32、舵机电源必须共地。
- 水平舵机信号接 PA1，垂直舵机信号接 PA2。
- OpenMV/STM32 使用 5V，舵机供电约 5.5V。

## 公开仓库说明

本仓库整理为公开安全版本：

- 保留源码、实验 CSV、复现实验图、机械模型和当前论文源码。
- 不提交 `_archive/`、AIGC 检测报告、参考文献 PDF、历史备份、exe、缓存和编译中间产物。
- WiFi 热点名和密码保留在源码中；真实 PC 局域网 IP 使用占位值，烧录前手动修改。

## License

本仓库暂未声明统一开源许可证；除第三方模板或库文件自带许可外，项目源码、论文、数据与图片默认保留作者权利。若后续决定采用开源许可证，建议在根目录新增 `LICENSE` 并同步更新本节说明。论文模板目录内自带的模板许可文件仅对应原 LaTeX 模板文件。

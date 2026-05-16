#include "stm32f10x.h"
#include "OLED.h"
#include "Delay.h"
#include "chuanko.h"
#include "Servo.h"

/* =====================================================================
   模式开关
   ---------------------------------------------------------------------
   OLED_ENABLE = 1  本地调试模式：OLED 显示数据（配合 OpenMV LCD 模式）
   OLED_ENABLE = 0  WiFi 部署模式：关闭 OLED，节省 I2C 通信开销
   ===================================================================== */
#define OLED_ENABLE  0

/* =====================================================================
   【一】基础配置区
   ---------------------------------------------------------------------
   这一部分放系统最基础的固定配置，不建议频繁改动。
   ===================================================================== */

/* 滤波窗口长度
   含义：
   - 对串口收到的 D / X / Y / W 做滑动平均
   - 值越大，显示和控制越稳，但响应越慢
   调参建议：
   - 追踪反应太慢：可以尝试减小到 2
   - 数据跳动太大：可以尝试增大到 4 或 5
*/
#define FILTER_N 3

/* 云台初始中心角
   含义：
   - 上电后、回中待机时，云台会回到这个角度
   - 也是启动搜索前的标准姿态

   当前设定：
   - 水平舵机 270°，中心角 = 135°
   - 垂直舵机 180°，中心角 = 90°

   调参建议：
   - 如果上电后视觉朝向不正，可微调这里
*/
#define YAW_INIT_ANGLE      135.0f
#define PITCH_INIT_ANGLE     90.0f

/* 舵机当前角度变量 */
float servo_yaw   = YAW_INIT_ANGLE;
float servo_pitch = PITCH_INIT_ANGLE;

/* 滤波缓冲区 */
int dist_buffer[FILTER_N] = {0};
int tx_buffer[FILTER_N]   = {0};
int ty_buffer[FILTER_N]   = {0};
int yaw_buffer[FILTER_N]  = {0};

/* =====================================================================
   【二】追踪控制参数区（最常微调的区域）
   ---------------------------------------------------------------------
   这部分是后面你最可能自己微调的区域。
   重点看：
   - 水平速度够不够
   - 中心附近会不会左右晃
   - 垂直追踪快不快
   - 上下方向会不会抖
   ===================================================================== */

/* -------------------- 水平轴 PD 参数 --------------------
   Kp_yaw：水平追踪力度
   - 增大：水平追踪更快
   - 过大：更容易左右来回摆、过冲
   适合在“水平太慢”时优先小幅增大

   Kd_yaw：水平阻尼
   - 增大：更能压制左右来回摆
   - 过大：动作会发紧，甚至响应变钝
   适合在“追到目标后左右晃几次才停”时小幅增大
*/
float Kp_yaw = 0.14f;
float Kd_yaw = 0.015f;

/* -------------------- 垂直轴 PD 参数 --------------------
   Kp_pitch：垂直追踪力度
   - 增大：上下追踪更快
   - 过大：更容易上下抖

   Kd_pitch：垂直阻尼
   - 增大：更能抑制上下方向的来回摆动
   - 过大：动作会显得肉、拖

   注意：
   你的实际结构中，垂直方向的正确控制方向已经确认是：
   servo_pitch -= ctrl_pitch;
   后面不要再改反。
*/
float Kp_pitch = 0.12f;
float Kd_pitch = 0.02f;

/* 上一帧误差（用于 D 项） */
int last_tx = 0;
int last_ty = 0;

/* -------------------- 水平/垂直保持区参数（滞回死区） --------------------
   作用：
   - 用来抑制目标接近中心时的微小抖动
   - 采用“进入保持区”和“退出保持区”两个阈值，避免反复开关

   含义：
   X_HOLD_IN：
       当 |X误差| <= 这个值时，认为已经足够接近中心，进入“保持不动”
   X_HOLD_OUT：
       进入保持区后，只有当 |X误差| > 这个值时，才重新开始动作

   Y_HOLD_IN / Y_HOLD_OUT 同理

   调参建议：
   - 水平接近中心后仍左右晃：增大 X_HOLD_IN / X_HOLD_OUT
   - 水平太稳导致不愿继续回中心：减小 X_HOLD_IN / X_HOLD_OUT
   - 垂直接近中心后仍上下抖：增大 Y_HOLD_IN / Y_HOLD_OUT
   - 垂直太钝：减小 Y_HOLD_IN / Y_HOLD_OUT
*/
#define X_HOLD_IN      4
#define X_HOLD_OUT     7

#define Y_HOLD_IN      5
#define Y_HOLD_OUT     9

/* -------------------- 步进限制参数 --------------------
   作用：
   - 限制单次更新时舵机最大变化量，防止某一帧突然跳太多

   PITCH_MAX_STEP：
   - 垂直轴单次最大角度变化
   - 增大：上下追踪更快，但更容易抖
   - 减小：更稳，但也更慢

   水平轴单次最大角度变化没有写死在这里，
   而是通过 GetYawMaxStep() 按误差大小分段决定。
*/
#define PITCH_MAX_STEP  2.0f

/* 保持区状态标志 */
int yaw_hold = 0;
int pitch_hold = 0;

/* 水平轴隔帧更新计数器
   作用：
   - 水平轴不是每帧都动作，而是隔 2 帧更新一次
   - 这样能明显减轻左右振荡
   一般不建议取消
*/
int yaw_update_div = 0;

/* =====================================================================
   【三】通信与超时参数区
   ---------------------------------------------------------------------
   控制 OpenMV -> STM32 串口链路的断联判断。
   ===================================================================== */

/* 通信断开判定时间（毫秒）
   含义：
   - 超过这个时间没收到新数据，就认为 OpenMV 和 STM32 通信断开

   调参建议：
   - 如果你希望更快发现断线：减小它
   - 如果你怕偶尔掉几帧就误报：增大它

   当前 500ms 比较稳妥
*/
#define COMM_TIMEOUT_MS 500

uint32_t g_soft_ms = 0;
uint32_t last_rx_ms = 0;
uint8_t  comm_lost = 0;

/* =====================================================================
   【四】搜索策略参数区
   ---------------------------------------------------------------------
   这是启动搜索和丢失目标后重搜索的核心参数。
   你的 270° 水平舵机价值主要就体现在这里。
   ===================================================================== */

/* 状态机定义 */
typedef enum
{
    STATE_INIT_CENTER = 0,   /* 启动回中 */
    STATE_STARTUP_SEARCH,    /* 启动后主动搜索 */
    STATE_TRACKING,          /* 正常追踪 */
    STATE_NO_TAG_WAIT,       /* 丢目标后短暂等待 */
    STATE_REACQUIRE_SEARCH,  /* 超时后重搜索 */
    STATE_IDLE_CENTER,       /* 搜索失败后回中待机 */
    STATE_MANUAL             /* PC 手动控制模式 */
} SystemState;

SystemState current_state = STATE_INIT_CENTER;
uint32_t state_enter_ms = 0;

/* 回中后等待时间
   含义：
   - 上电后不要立刻搜索，先让云台稳定一下
   - 搜索失败回中后也可作为短暂稳定时间参考
*/
#define INIT_CENTER_WAIT_MS   500

/* 丢目标等待时间
   含义：
   - 追踪中丢目标后，不要立刻开始乱搜
   - 先等一小段时间，看是否只是短暂掉帧/遮挡
*/
#define NO_TAG_WAIT_MS        2000

/* -------------------- 搜索扫描范围参数 --------------------
   水平搜索范围：
   - 采用 10° ~ 260°
   - 基本覆盖接近整段 270° 舵机有效搜索范围
   - 比直接写 0° ~ 270° 略保守一点，给边缘留一点安全余量

   调参建议：
   - 如果你后面线束管理做得更好，也可改成 0° ~ 270°
   - 如果边缘位置线太紧，可再收窄一点
*/
#define SEARCH_YAW_MIN        10.0f
#define SEARCH_YAW_MAX       260.0f

/* 水平搜索步进角
   含义：
   - 搜索时每次水平转多少度
   - 增大：搜索更快，但漏检风险上升
   - 减小：搜索更细，但一轮搜索更慢

   当前 10° 是比较稳妥的折中值
*/
#define SEARCH_YAW_STEP       10.0f

/* 搜索每步停顿时间
   含义：
   - 每走到一个搜索点后停一会儿，让 OpenMV 有时间识别
   - 太短：图像还没稳定就继续走，不利于识别
   - 太长：搜索效率低

   当前 200ms 较稳
*/
#define SEARCH_STEP_WAIT_MS   200

/* 垂直搜索层数
   含义：
   - 采用少量层级搜索，而不是大幅上下乱扫
   - 因为无人船主要工作在水平面附近，垂直只做辅助搜索
*/
#define SEARCH_PITCH_LEVELS    3

/* 垂直搜索层级
   当前顺序：
   - 90°：中心层
   - 80°：略向下一层
   - 100°：略向上一层

   调参建议：
   - 如果目标常偏低，可改成 {90, 75, 105}
   - 如果目标高度变化不大，这组值已经足够
*/
float search_pitch_table[SEARCH_PITCH_LEVELS] = {90.0f, 80.0f, 100.0f};

/* 搜索过程变量 */
uint8_t  search_layer = 0;
int8_t   search_dir = 1;              /* +1 向右扫，-1 向左扫 */
float    search_yaw_pos = SEARCH_YAW_MIN;
uint32_t search_last_step_ms = 0;

/* 进入 TRACKING 时重新初始化滤波，避免搜索态切追踪时数据突跳 */
uint8_t tracking_reinit = 0;

/* =====================================================================
   【五】基础工具函数区
   ===================================================================== */

int Moving_Average(int *buffer, int new_val)
{
    int sum = 0;
    int i;

    for (i = 0; i < FILTER_N - 1; i++)
    {
        buffer[i] = buffer[i + 1];
        sum += buffer[i];
    }

    buffer[FILTER_N - 1] = new_val;
    sum += new_val;

    return sum / FILTER_N;
}

void Reset_Filter_Buffers(int dist_val, int tx_val, int ty_val, int yaw_val)
{
    int i;
    for (i = 0; i < FILTER_N; i++)
    {
        dist_buffer[i] = dist_val;
        tx_buffer[i]   = tx_val;
        ty_buffer[i]   = ty_val;
        yaw_buffer[i]  = yaw_val;
    }
}

void Reset_Control_State(void)
{
    last_tx = 0;
    last_ty = 0;
    yaw_hold = 0;
    pitch_hold = 0;
    yaw_update_div = 0;
}

int AbsInt(int x)
{
    return (x >= 0) ? x : (-x);
}

float LimitStep(float val, float max_step)
{
    if (val > max_step)  return max_step;
    if (val < -max_step) return -max_step;
    return val;
}

float ClampFloat(float val, float min_val, float max_val)
{
    if (val > max_val) return max_val;
    if (val < min_val) return min_val;
    return val;
}

/* =====================================================================
   【六】水平轴分段步进函数
   ---------------------------------------------------------------------
   作用：
   - 目标偏得很远时，水平动作快一点
   - 接近中心时，动作轻一点，避免左右来回摆

   调参建议：
   - 水平远离中心时追踪还是太慢：增大大误差段的返回值
   - 水平接近中心又开始左右摆：减小小误差段的返回值
   ===================================================================== */
float GetYawMaxStep(int err_abs)
{
    if (err_abs >= 30) return 6.0f;
    if (err_abs >= 15) return 3.5f;
    return 1.6f;
}

/* =====================================================================
   【七】OLED 显示函数区
   ---------------------------------------------------------------------
   0.96寸 OLED 通常按 4 行 x 16 字符使用。
   OLED_ENABLE = 0 时整段不编译，节省 Flash 和 I2C 开销。
   ===================================================================== */

#if OLED_ENABLE

void OLED_ShowDisconnect(void)
{
    OLED_ShowString(2, 1, "DISCONNECT     ");
    OLED_ShowString(3, 1, "Check Wire!    ");
    OLED_ShowString(4, 1, "OpenMV -> STM32");
}

void OLED_ShowTrackingData(int id, int dist, int x, int y, int yw)
{
    OLED_ShowString(2, 1, "Linked! ID:    ");
    OLED_ShowNum(2, 13, id, 3);

    OLED_ShowString(3, 1, "X:     Y:       ");
    OLED_ShowSignedNum(3, 3, x, 3);
    OLED_ShowSignedNum(3, 10, y, 3);

    OLED_ShowString(4, 1, "D:     W:       ");
    OLED_ShowNum(4, 3, dist, 4);
    OLED_ShowSignedNum(4, 10, yw, 3);
}

void OLED_ShowNoTag(void)
{
    OLED_ShowString(2, 1, "Linked! NO TAG ");
    OLED_ShowString(3, 1, "X:--- Y:---    ");
    OLED_ShowString(4, 1, "D:---- W:---   ");
}

void OLED_ShowInitCenter(void)
{
    OLED_ShowString(2, 1, "Init Center    ");
    OLED_ShowString(3, 1, "Please Wait... ");
    OLED_ShowString(4, 1, "                ");
}

void OLED_ShowStartupSearch(void)
{
    OLED_ShowString(2, 1, "Searching...   ");
    OLED_ShowString(3, 1, "Startup Scan   ");
    OLED_ShowString(4, 1, "                ");
}

void OLED_ShowNoTagWait(void)
{
    OLED_ShowString(2, 1, "Linked! NO TAG ");
    OLED_ShowString(3, 1, "No Tag Wait    ");
    OLED_ShowString(4, 1, "Hold Position  ");
}

void OLED_ShowReacquireSearch(void)
{
    OLED_ShowString(2, 1, "Linked! NO TAG ");
    OLED_ShowString(3, 1, "ReSearch...    ");
    OLED_ShowString(4, 1, "Scan Recover   ");
}

void OLED_ShowIdleCenter(void)
{
    OLED_ShowString(2, 1, "Standby Center ");
    OLED_ShowString(3, 1, "Wait Target... ");
    OLED_ShowString(4, 1, "                ");
}

#endif /* OLED_ENABLE */

/* =====================================================================
   【八】云台动作函数区
   ===================================================================== */

void MoveToCenterPose(void)
{
    servo_yaw   = YAW_INIT_ANGLE;
    servo_pitch = PITCH_INIT_ANGLE;

    Servo_SetAngle1(servo_yaw);
    Servo_SetAngle2(servo_pitch);
}

/* 启动或重搜索开始时初始化搜索轨迹 */
void Search_Start(void)
{
    search_layer = 0;
    search_dir = 1;
    search_yaw_pos = SEARCH_YAW_MIN;
    search_last_step_ms = g_soft_ms;

    servo_pitch = search_pitch_table[0];
    servo_yaw   = SEARCH_YAW_MIN;

    Servo_SetAngle2(servo_pitch);
    Servo_SetAngle1(servo_yaw);
}

/* 搜索步进更新
   返回值：
   0 = 搜索还没结束
   1 = 搜索一整轮结束
*/
uint8_t Search_Update(void)
{
    uint8_t next_layer;

    if ((g_soft_ms - search_last_step_ms) < SEARCH_STEP_WAIT_MS)
    {
        return 0;
    }

    search_last_step_ms = g_soft_ms;

    if (search_dir > 0)
    {
        search_yaw_pos += SEARCH_YAW_STEP;

        if (search_yaw_pos > SEARCH_YAW_MAX)
        {
            next_layer = search_layer + 1;
            if (next_layer >= SEARCH_PITCH_LEVELS)
            {
                return 1; /* 搜索结束 */
            }

            search_layer = next_layer;
            search_dir = -1;
            search_yaw_pos = SEARCH_YAW_MAX;

            servo_pitch = search_pitch_table[search_layer];
            servo_yaw   = search_yaw_pos;

            Servo_SetAngle2(servo_pitch);
            Servo_SetAngle1(servo_yaw);
            return 0;
        }
    }
    else
    {
        search_yaw_pos -= SEARCH_YAW_STEP;

        if (search_yaw_pos < SEARCH_YAW_MIN)
        {
            next_layer = search_layer + 1;
            if (next_layer >= SEARCH_PITCH_LEVELS)
            {
                return 1; /* 搜索结束 */
            }

            search_layer = next_layer;
            search_dir = 1;
            search_yaw_pos = SEARCH_YAW_MIN;

            servo_pitch = search_pitch_table[search_layer];
            servo_yaw   = search_yaw_pos;

            Servo_SetAngle2(servo_pitch);
            Servo_SetAngle1(servo_yaw);
            return 0;
        }
    }

    servo_yaw = search_yaw_pos;
    Servo_SetAngle1(servo_yaw);

    return 0;
}

/* =====================================================================
   【九】状态机切换函数区
   ===================================================================== */

void EnterState(SystemState new_state)
{
    current_state = new_state;
    state_enter_ms = g_soft_ms;

    switch (new_state)
    {
        case STATE_INIT_CENTER:
            MoveToCenterPose();
            Reset_Control_State();
            Reset_Filter_Buffers(0, 0, 0, 0);
#if OLED_ENABLE
            OLED_ShowInitCenter();
#endif
            break;

        case STATE_STARTUP_SEARCH:
            Reset_Control_State();
            Reset_Filter_Buffers(0, 0, 0, 0);
            Search_Start();
#if OLED_ENABLE
            OLED_ShowStartupSearch();
#endif
            break;

        case STATE_TRACKING:
            Reset_Control_State();
            tracking_reinit = 1;
            break;

        case STATE_NO_TAG_WAIT:
            Reset_Control_State();
#if OLED_ENABLE
            OLED_ShowNoTagWait();
#endif
            break;

        case STATE_REACQUIRE_SEARCH:
            Reset_Control_State();
            Reset_Filter_Buffers(0, 0, 0, 0);
            Search_Start();
#if OLED_ENABLE
            OLED_ShowReacquireSearch();
#endif
            break;

        case STATE_IDLE_CENTER:
            MoveToCenterPose();
            Reset_Control_State();
#if OLED_ENABLE
            OLED_ShowIdleCenter();
#endif
            break;

        case STATE_MANUAL:
            Reset_Control_State();
#if OLED_ENABLE
            OLED_ShowString(2, 1, "Manual Control ");
            OLED_ShowString(3, 1, "PC JOG Mode    ");
            OLED_ShowString(4, 1, "                ");
#endif
            break;

        default:
            break;
    }
}

/* =====================================================================
   【十】追踪控制函数区
   ---------------------------------------------------------------------
   这里是正常 TRACKING 状态下真正执行舵机追踪的核心逻辑。
   当前设计：
   - X / Y 直接作为控制误差
   - W 只显示，不参与云台控制
   ===================================================================== */
void ProcessTrackingPacket(int id, int dist, int x, int y, int yw)
{
    int smooth_dist, smooth_tx, smooth_ty, smooth_yaw;
    int error_yaw, error_pitch;
    int abs_yaw, abs_pitch;
    float P_out_yaw, D_out_yaw, ctrl_yaw;
    float P_out_pitch, D_out_pitch, ctrl_pitch;
    float yaw_max_step;

    /* 刚从搜索进入追踪时，先用当前数据重置滤波，避免突跳 */
    if (tracking_reinit)
    {
        Reset_Filter_Buffers(dist, x, y, yw);
        Reset_Control_State();
        tracking_reinit = 0;
    }

    smooth_dist = Moving_Average(dist_buffer, dist);
    smooth_tx   = Moving_Average(tx_buffer, x);
    smooth_ty   = Moving_Average(ty_buffer, y);
    smooth_yaw  = Moving_Average(yaw_buffer, yw);

#if OLED_ENABLE
    OLED_ShowTrackingData(id, smooth_dist, smooth_tx, smooth_ty, smooth_yaw);
#endif

    /* -------------------- 水平轴控制 -------------------- */
    error_yaw = smooth_tx;
    abs_yaw = AbsInt(error_yaw);

    if (yaw_hold)
    {
        if (abs_yaw > X_HOLD_OUT)
        {
            yaw_hold = 0;
        }
    }
    else
    {
        if (abs_yaw <= X_HOLD_IN)
        {
            yaw_hold = 1;
        }
    }

    if (yaw_hold)
    {
        last_tx = 0;
    }
    else
    {
        yaw_update_div++;
        if (yaw_update_div >= 2) /* 水平轴隔2帧更新一次 */
        {
            yaw_update_div = 0;

            P_out_yaw = Kp_yaw * error_yaw;
            D_out_yaw = Kd_yaw * (error_yaw - last_tx);
            ctrl_yaw = P_out_yaw + D_out_yaw;

            yaw_max_step = GetYawMaxStep(abs_yaw);
            ctrl_yaw = LimitStep(ctrl_yaw, yaw_max_step);

            /* 若左右方向反了，把 -= 改成 += */
            servo_yaw -= ctrl_yaw;
            servo_yaw = ClampFloat(servo_yaw, 0.0f, 270.0f);

            Servo_SetAngle1(servo_yaw);
            last_tx = error_yaw;
        }
    }

    /* -------------------- 垂直轴控制 --------------------*/
    error_pitch = smooth_ty;
    abs_pitch = AbsInt(error_pitch);

    if (pitch_hold)
    {
        if (abs_pitch > Y_HOLD_OUT)
        {
            pitch_hold = 0;
        }
    }
    else
    {
        if (abs_pitch <= Y_HOLD_IN)
        {
            pitch_hold = 1;
        }
    }

    if (pitch_hold)
    {
        last_ty = 0;
    }
    else
    {
        P_out_pitch = Kp_pitch * error_pitch;
        D_out_pitch = Kd_pitch * (error_pitch - last_ty);
        ctrl_pitch = P_out_pitch + D_out_pitch;

        ctrl_pitch = LimitStep(ctrl_pitch, PITCH_MAX_STEP);

        /* 若上下方向反了，把 -= 改成 += */
        servo_pitch -= ctrl_pitch;
        servo_pitch = ClampFloat(servo_pitch, 0.0f, 180.0f);

        Servo_SetAngle2(servo_pitch);
        last_ty = error_pitch;
    }
}

void ApplyPendingPdParams(void)
{
    int kp_yaw_x1000;
    int kd_yaw_x1000;
    int kp_pitch_x1000;
    int kd_pitch_x1000;

    if (!pd_update_pending)
        return;

    __disable_irq();
    kp_yaw_x1000 = pd_kp_yaw_x1000;
    kd_yaw_x1000 = pd_kd_yaw_x1000;
    kp_pitch_x1000 = pd_kp_pitch_x1000;
    kd_pitch_x1000 = pd_kd_pitch_x1000;
    pd_update_pending = 0;
    __enable_irq();

    Kp_yaw = (float)kp_yaw_x1000 / 1000.0f;
    Kd_yaw = (float)kd_yaw_x1000 / 1000.0f;
    Kp_pitch = (float)kp_pitch_x1000 / 1000.0f;
    Kd_pitch = (float)kd_pitch_x1000 / 1000.0f;

    Reset_Control_State();
}

/* =====================================================================
   【十一】主函数区
   ===================================================================== */

int main(void)
{
    uint8_t recovered_from_disconnect;

#if OLED_ENABLE
    OLED_Init();
    OLED_ShowString(1, 1, "Vision Locate  ");
#endif
    USART1_Init();
    NVIC_EnableIRQ(USART1_IRQn);
    Servo_Init();

    /* 启动先进入回中状态 */
    EnterState(STATE_INIT_CENTER);

    while (1)
    {
        Delay_ms(1);
        g_soft_ms++;

        ApplyPendingPdParams();

        /* -------------------- 通信超时检测 --------------------
           超过 COMM_TIMEOUT_MS 没收到新串口数据，
           判定 OpenMV -> STM32 通信断开。
        */
        if ((comm_lost == 0) && ((g_soft_ms - last_rx_ms) >= COMM_TIMEOUT_MS))
        {
            comm_lost = 1;
            Reset_Control_State();
            Reset_Filter_Buffers(0, 0, 0, 0);
#if OLED_ENABLE
            OLED_ShowDisconnect();
#endif
        }

        /* -------------------- 处理 OpenMV 转发的 PC 命令 -------------------- */
        if (cmd_received != CMD_NONE)
        {
            switch (cmd_received)
            {
                case CMD_CENTER:
                    EnterState(STATE_INIT_CENTER);
                    break;
                case CMD_JOG_PAN:
                    if (current_state != STATE_MANUAL)
                        EnterState(STATE_MANUAL);
                    servo_yaw += (float)jog_step;
                    servo_yaw = ClampFloat(servo_yaw, 0.0f, 270.0f);
                    Servo_SetAngle1(servo_yaw);
                    break;
                case CMD_JOG_TILT:
                    if (current_state != STATE_MANUAL)
                        EnterState(STATE_MANUAL);
                    servo_pitch += (float)jog_step;
                    servo_pitch = ClampFloat(servo_pitch, 0.0f, 180.0f);
                    Servo_SetAngle2(servo_pitch);
                    break;
                default:
                    break;
            }
            cmd_received = CMD_NONE;
        }

        /* -------------------- 处理收到的新数据 -------------------- */
        if (data_received == 1)
        {
            recovered_from_disconnect = comm_lost;

            data_received = 0;
            last_rx_ms = g_soft_ms;
            comm_lost = 0;

            /* 如果刚从断联中恢复 */
            if (recovered_from_disconnect)
            {
                if (tag_id != -1)
                {
                    EnterState(STATE_TRACKING);
                    ProcessTrackingPacket(tag_id, tag_dist, tag_tx, tag_ty, tag_yaw);
                }
                else
                {
                    EnterState(STATE_INIT_CENTER);
                }
                continue;
            }

            /* 回传舵机角度给 OpenMV（乘10保留一位小数，整数传输） */
            USART1_SendServo((int)(servo_yaw * 10), (int)(servo_pitch * 10),
                             (uint8_t)current_state);

            /* 统一数据驱动逻辑（原 7 个 case 合并）：
               - 检测到 tag → 非 TRACKING/MANUAL 则切入，然后执行追踪
               - TRACKING 中丢失 → 进入等待状态
               - MANUAL 模式不受 tag 数据影响，仅响应 PC JOG 命令 */
            if (current_state != STATE_MANUAL)
            {
                if (tag_id != -1)
                {
                    if (current_state != STATE_TRACKING)
                        EnterState(STATE_TRACKING);
                    ProcessTrackingPacket(tag_id, tag_dist, tag_tx, tag_ty, tag_yaw);
                }
                else if (current_state == STATE_TRACKING)
                {
                    EnterState(STATE_NO_TAG_WAIT);
                }
            }
        }

        /* 通信断联时，不执行正常状态机动作 */
        if (comm_lost)
        {
            continue;
        }

        /* -------------------- 状态机定时动作 -------------------- */
        switch (current_state)
        {
            case STATE_INIT_CENTER:
                if ((g_soft_ms - state_enter_ms) >= INIT_CENTER_WAIT_MS)
                {
                    EnterState(STATE_STARTUP_SEARCH);
                }
                break;

            case STATE_STARTUP_SEARCH:
                if (Search_Update())
                {
                    EnterState(STATE_IDLE_CENTER);
                }
                break;

            case STATE_TRACKING:
                /* TRACKING 主要由收到的数据驱动，这里不做定时动作 */
                break;

            case STATE_NO_TAG_WAIT:
                if ((g_soft_ms - state_enter_ms) >= NO_TAG_WAIT_MS)
                {
                    EnterState(STATE_REACQUIRE_SEARCH);
                }
                break;

            case STATE_REACQUIRE_SEARCH:
                if (Search_Update())
                {
                    EnterState(STATE_IDLE_CENTER);
                }
                break;

            case STATE_IDLE_CENTER:
                /* 回中待机，等待目标重新进入视场 */
                break;

            case STATE_MANUAL:
                /* 手动模式，仅响应 JOG 命令，不做定时动作 */
                break;

            default:
                break;
        }
    }
}

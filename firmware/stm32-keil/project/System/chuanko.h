#ifndef _CHUANKO_H
#define _CHUANKO_H

#include "stm32f10x.h"

#define RX_BUFFER_SIZE 64

extern int tag_id;
extern int tag_dist;
extern int tag_tx;
extern int tag_ty;  // 【新增】Y轴偏差
extern int tag_yaw;
extern uint8_t data_received;

extern volatile uint8_t pd_update_pending;
extern volatile int pd_kp_yaw_x1000;
extern volatile int pd_kd_yaw_x1000;
extern volatile int pd_kp_pitch_x1000;
extern volatile int pd_kd_pitch_x1000;

/* 命令通道：OpenMV 转发 PC 命令 */
typedef enum {
    CMD_NONE = 0,
    CMD_CENTER,        /* 云台回中 */
    CMD_JOG_PAN,       /* 水平微调 */
    CMD_JOG_TILT,      /* 俯仰微调 */
} UartCmdType;

extern volatile UartCmdType cmd_received;
extern volatile int jog_step;  /* JOG 步进角度（带符号） */

void USART1_Init(void);
void USART1_IRQHandler(void);
void USART1_SendString(const char *str);
void USART1_SendServo(int yaw_x10, int pitch_x10, uint8_t state_code);

#endif

#include "stm32f10x.h"
#include <string.h>
#include <stdio.h>
#include <stdlib.h>
#include "chuanko.h"

int tag_id = 0;
int tag_dist = 0;
int tag_tx = 0;
int tag_ty = 0; // 【新增】实体的定义
int tag_yaw = 0;
uint8_t data_received = 0;
volatile UartCmdType cmd_received = CMD_NONE;
volatile int jog_step = 0;
volatile uint8_t pd_update_pending = 0;
volatile int pd_kp_yaw_x1000 = 140;
volatile int pd_kd_yaw_x1000 = 15;
volatile int pd_kp_pitch_x1000 = 120;
volatile int pd_kd_pitch_x1000 = 20;

char RxBuffer[RX_BUFFER_SIZE];  
volatile uint8_t RxIndex = 0;   

typedef enum {
    STATE_WAIT_HEADER, 
    STATE_RECEIVE_DATA 
} ReceiveState;

ReceiveState state = STATE_WAIT_HEADER;

static uint8_t ParseScaled1000(const char **pp, int *out)
{
    const char *p = *pp;
    int sign = 1;
    int int_part = 0;
    int frac_part = 0;
    int frac_digits = 0;
    uint8_t has_digit = 0;

    if (*p == '-')
    {
        sign = -1;
        p++;
    }
    else if (*p == '+')
    {
        p++;
    }

    while (*p >= '0' && *p <= '9')
    {
        has_digit = 1;
        int_part = int_part * 10 + (*p - '0');
        p++;
    }

    if (*p == '.')
    {
        p++;
        while (*p >= '0' && *p <= '9')
        {
            has_digit = 1;
            if (frac_digits < 3)
            {
                frac_part = frac_part * 10 + (*p - '0');
                frac_digits++;
            }
            p++;
        }
    }

    if (!has_digit)
        return 0;

    while (frac_digits < 3)
    {
        frac_part *= 10;
        frac_digits++;
    }

    if (*p != ',' && *p != '\0')
        return 0;

    *out = sign * (int_part * 1000 + frac_part);
    if (*p == ',')
        p++;
    *pp = p;
    return 1;
}

static uint8_t ParsePdCommand(const char *p)
{
    int kp_yaw, kd_yaw, kp_pitch, kd_pitch;

    if (!ParseScaled1000(&p, &kp_yaw)) return 0;
    if (!ParseScaled1000(&p, &kd_yaw)) return 0;
    if (!ParseScaled1000(&p, &kp_pitch)) return 0;
    if (!ParseScaled1000(&p, &kd_pitch)) return 0;
    if (*p != '\0') return 0;

    if (kp_yaw < 0 || kp_yaw > 2000) return 0;
    if (kd_yaw < 0 || kd_yaw > 1000) return 0;
    if (kp_pitch < 0 || kp_pitch > 2000) return 0;
    if (kd_pitch < 0 || kd_pitch > 1000) return 0;

    pd_kp_yaw_x1000 = kp_yaw;
    pd_kd_yaw_x1000 = kd_yaw;
    pd_kp_pitch_x1000 = kp_pitch;
    pd_kd_pitch_x1000 = kd_pitch;
    pd_update_pending = 1;
    return 1;
}

void USART1_Init(void) {
    USART_InitTypeDef USART_InitStructure;
    GPIO_InitTypeDef GPIO_InitStructure;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_USART1 | RCC_APB2Periph_GPIOA, ENABLE);

    GPIO_InitStructure.GPIO_Pin = GPIO_Pin_9;           
    GPIO_InitStructure.GPIO_Mode = GPIO_Mode_AF_PP;     
    GPIO_InitStructure.GPIO_Speed = GPIO_Speed_50MHz;
    GPIO_Init(GPIOA, &GPIO_InitStructure);

    GPIO_InitStructure.GPIO_Pin = GPIO_Pin_10;          
    GPIO_InitStructure.GPIO_Mode = GPIO_Mode_IN_FLOATING; 
    GPIO_Init(GPIOA, &GPIO_InitStructure);

    USART_InitStructure.USART_BaudRate = 115200;          
    USART_InitStructure.USART_WordLength = USART_WordLength_8b;  
    USART_InitStructure.USART_StopBits = USART_StopBits_1; 
    USART_InitStructure.USART_Parity = USART_Parity_No;  
    USART_InitStructure.USART_HardwareFlowControl = USART_HardwareFlowControl_None;  
    USART_InitStructure.USART_Mode = USART_Mode_Rx | USART_Mode_Tx;  
    USART_Init(USART1, &USART_InitStructure);

    USART_Cmd(USART1, ENABLE);
    USART_ITConfig(USART1, USART_IT_RXNE, ENABLE);
}

void USART1_IRQHandler(void) {
    if (USART_GetITStatus(USART1, USART_IT_RXNE) != RESET) {
        char received = USART_ReceiveData(USART1);  

        if(state == STATE_WAIT_HEADER && received == '$') 
        {
            state = STATE_RECEIVE_DATA;
            RxIndex = 0;
        } 
        else if(state == STATE_RECEIVE_DATA) 
        {
            if(received == '#') 
            {
                RxBuffer[RxIndex] = '\0'; 
                state = STATE_WAIT_HEADER; 
                
                if(strncmp(RxBuffer, "CMD,", 4) == 0)
                {
                    if(strcmp(RxBuffer + 4, "CENTER") == 0)
                        cmd_received = CMD_CENTER;
                    else if(strncmp(RxBuffer + 4, "JOG,PAN,", 8) == 0)
                    {
                        jog_step = atoi(RxBuffer + 12);
                        cmd_received = CMD_JOG_PAN;
                    }
                    else if(strncmp(RxBuffer + 4, "JOG,TILT,", 9) == 0)
                    {
                        jog_step = atoi(RxBuffer + 13);
                        cmd_received = CMD_JOG_TILT;
                    }
                }
                else if(strncmp(RxBuffer, "SET,PD,", 7) == 0)
                {
                    ParsePdCommand(RxBuffer + 7);
                }
                else if(sscanf(RxBuffer, "%d,%d,%d,%d,%d", &tag_id, &tag_dist, &tag_tx, &tag_ty, &tag_yaw) == 5)
                {
                    data_received = 1; 
                }
            } 
            else 
            {
                if(RxIndex < (RX_BUFFER_SIZE - 1)) {
                    RxBuffer[RxIndex++] = received;
                } else {
                    state = STATE_WAIT_HEADER;
                    RxIndex = 0;
                }
            }
        }
        USART_ClearITPendingBit(USART1, USART_IT_RXNE); 
    }
}

void USART1_SendString(const char *str)
{
    while (*str)
    {
        while (USART_GetFlagStatus(USART1, USART_FLAG_TXE) == RESET);
        USART_SendData(USART1, (uint16_t)*str++);
    }
    while (USART_GetFlagStatus(USART1, USART_FLAG_TC) == RESET);
}

void USART1_SendServo(int yaw_x10, int pitch_x10, uint8_t state_code)
{
    char buf[40];
    sprintf(buf, "$SRV,%d,%d,%d#", yaw_x10, pitch_x10, state_code);
    USART1_SendString(buf);
}

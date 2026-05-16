#include "stm32f10x.h"
#include "PWM.h"
#include "Servo.h"
#include "Delay.h"

void Servo_Init(void)
{
    PWM_Init();
}

void Servo_SetAngle1(float Angle1)
{
    /* 水平轴：270°舵机 */
    Angle1 = (Angle1 > MAX_ANGLE_X) ? MAX_ANGLE_X : ((Angle1 < MIN_ANGLE_X) ? MIN_ANGLE_X : Angle1);
    PWM_SetCompare2((uint16_t)(Angle1 / 270.0f * 2000.0f + 500.0f));
}

void Servo_SetAngle2(float Angle2)
{
    /* 垂直轴：180°舵机 */
    Angle2 = (Angle2 > MAX_ANGLE_Y) ? MAX_ANGLE_Y : ((Angle2 < MIN_ANGLE_Y) ? MIN_ANGLE_Y : Angle2);
    PWM_SetCompare3((uint16_t)(Angle2 / 180.0f * 2000.0f + 500.0f));
}

uint16_t PWM_GetCompare2(void)
{
    return (uint16_t)(TIM2->CCR2);
}

uint16_t PWM_GetCompare3(void)
{
    return (uint16_t)(TIM2->CCR3);
}

float ReadServoAngle1(void)
{
    uint16_t pwmValue = PWM_GetCompare2();
    float angle = (pwmValue - 500) / 2000.0f * 270.0f;
    return angle;
}

float ReadServoAngle2(void)
{
    uint16_t pwmValue = PWM_GetCompare3();
    float angle = (pwmValue - 500) / 2000.0f * 180.0f;
    return angle;
}
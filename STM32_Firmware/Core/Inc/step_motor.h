#ifndef STEP_MOTOR_H
#define STEP_MOTOR_H

#include <stdint.h>

void    motor_hiz_ver(float step_saniye);   /* + ileri, - geri, 0 dur          */
int32_t motor_konum(void);                  /* şimdiye kadar atılan step sayısı */
void    motor_konum_yaz(int32_t konum);
void    motor_yon_ters(int ters);           /* motor ters dönüyorsa 1           */

#endif

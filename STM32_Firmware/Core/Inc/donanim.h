/* donanim.h — kartın çevre birimleri (saat, pinler, timer, UART).
 * Ayrıntılar src/sistem/donanim.c içinde; sunumda "kartı hazırlayan kısım" olarak geçilebilir. */
#ifndef DONANIM_H
#define DONANIM_H

#include "stm32f4xx.h"
#include <stdint.h>
#include "ayarlar.h"

void donanim_baslat(void);

/* ---- Kullanılan timerlar ve kesme fonksiyonlarının adları
 *      TIM6 : step üreteci   (50 kHz)  -> step_motor.c
 *      TIM9 : kontrol döngüsü (1 kHz)  -> kontrol.c
 *      TIM5 : enkoder sayacı (donanım) -> enkoder.c                          */
#define STEP_TIMER_KESMESI     TIM6_DAC_IRQHandler
#define KONTROL_TIMER_KESMESI  TIM1_BRK_TIM9_IRQHandler

/* ---- Pinler (tek satırlık işlemler) */
#define STEP_PIN_1()      (GPIOA->BSRR = (1u << 10))
#define STEP_PIN_0()      (GPIOA->BSRR = (1u << 26))
#define DIR_PIN_YAZ(x)    (GPIOB->BSRR = (x) ? (1u << 5) : (1u << 21))
#define SURUCU_AC()       (GPIOB->BSRR = (1u << 20))       /* EN = 0 */
#define SURUCU_KAPAT()    (GPIOB->BSRR = (1u << 4))        /* EN = 1 */

#define LIMIT_MIN_BASILI() (LIMIT_ANAHTARI_VAR && !(GPIOA->IDR & (1u << 8)))
#define LIMIT_MAX_BASILI() (LIMIT_ANAHTARI_VAR && !(GPIOA->IDR & (1u << 9)))
#define ESTOP_BUTONU()     (MAVI_BUTON_ESTOP && !(GPIOC->IDR & (1u << 13)))   /* basınca 0 */

#define ENKODER_SAYAC()   ((int32_t)TIM5->CNT)             /* donanım sayıyor */

void led_yak(int acik);

/* ---- Seri port */
void seri_yaz(const char *metin);
int  seri_bos_yer(void);
int  seri_satir_oku(char *tampon, int boyut);   /* satır yoksa -1 */

/* ---- Kesmeler arası koruma: kontrol döngüsünü kısa süre durdur */
void kontrol_kilitle(void);
void kontrol_kilit_ac(void);

extern volatile int32_t z_indeks_sayisi;

#endif

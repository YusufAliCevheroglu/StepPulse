/* =============================================================================
 *  ayarlar.h  —  Pin bağlantıları ve varsayılan parametreler
 *  Kart: NUCLEO-F410RB
 * =============================================================================
 *
 *   BAĞLANTI       ARDUINO   PİN     AÇIKLAMA
 *   -------------  -------   -----   ---------------------------------------
 *   A4988 STEP     D2        PA10    her darbe = motor 1 (mikro)adım atar
 *   A4988 DIR      D4        PB5     dönüş yönü
 *   A4988 EN       D5        PB4     0 = sürücü açık, 1 = kapalı
 *   Enkoder A      A0        PA0     TIM5 enkoder girişi 1
 *   Enkoder B      A1        PA1     TIM5 enkoder girişi 2
 *   Enkoder Z      A2        PA4     tur başına 1 darbe (opsiyonel)
 *   Limit MIN      D7        PA8     anahtar GND'ye çeker (opsiyonel)
 *   Limit MAX      D8        PA9     anahtar GND'ye çeker (opsiyonel)
 *   INA219 SDA     D14       PB9     I2C1 akım sensörü
 *   INA219 SCL     D15       PB8     I2C1
 *   DHT11 DATA     A3        PB0     sıcaklık/nem (tek kablo, pull-up)
 *   Mavi buton     B1        PC13    kart üstü ACİL STOP
 *   Yeşil LED      LD2       PA5     yanık = hazır, hızlı yanıp söner = hareket
 *   Bilgisayar     USB       PA2/PA3 ST-LINK sanal COM portu (ek kablo yok)
 */
#ifndef AYARLAR_H
#define AYARLAR_H

#define YAZILIM_SURUMU      "SLIDE-FW 1.0"

/* ---- Zamanlama -------------------------------------------------------------- */
#define STEP_TIK_HZ         200000UL    /* step üreteci kesme frekansı            */
#define KONTROL_HZ          1000UL      /* kontrol döngüsü frekansı (1 ms)        */
#define DT                  0.001f      /* kontrol periyodu (saniye)              */
#define MAKS_STEP_HIZI      96000.0f    /* step/s, donanım sınırı (STEP_TIK_HZ/2) = 30 tur/s = 1800 rpm = 240 mm/s */
#define UART_BAUD           230400UL

/* ---- Opsiyonel donanım -------------------------------------------------------- */
#define LIMIT_ANAHTARI_VAR  1           /* anahtar takılı değilse de zararsız     */
#define MAVI_BUTON_ESTOP    1           /* kart üstü mavi buton acil stop olsun   */

/* ---- Varsayılan parametreler (PC arayüzünden "SET" ile değiştirilir) ---------- */
#define VARS_STEP_TUR       3200        /* 200 tam adım x 16 mikroadım            */
#define VARS_SAYIM_TUR      1440        /* 360 P/R enkoder x 4 kenar              */
#define VARS_ENK_YON        (-1)        /* bu kurulumda enkoder motora göre ters  */
#define VARS_VMAX           4000.0f     /* step/s                                 */
#define VARS_AMAX           20000.0f    /* step/s^2                               */
#define VARS_KP             40.0f       /* konum hatası -> hız kazancı            */
#define VARS_KAYMA_ESIK     200.0f      /* bu kadar step fark = adım kaçırma      */
#define VARS_HOME_HIZ       800.0f      /* step/s                                 */
#define VARS_GERI_CEKIL     400.0f      /* home sonrası geri çekilme (step)       */
#define VARS_SONT_MOHM      100.0f      /* INA219 modül şöntü: R100 = 0.1 Ω       */

#endif

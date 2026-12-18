#ifndef KONTROL_H
#define KONTROL_H

#include <stdint.h>
#include "sinyal_uretec.h"

/* ---- Ayarlanabilir parametreler (PC'den "SET anahtar değer") */
typedef struct {
    float step_tur;      /* spr    : step / tur                         */
    float sayim_tur;     /* cpr    : enkoder sayım / tur                */
    int   enk_yon;       /* encdir : +1 / -1                            */
    int   mot_yon;       /* motdir : +1 / -1                            */
    float vmax;          /* vmax   : maks hız (step/s)                  */
    float amax;          /* amax   : maks ivme (step/s²)                */
    float kp, ki;        /* kp, ki : konum kontrolcü kazançları         */
    float ff;            /* ff     : hız ileri besleme (0..1)           */
    float olu_bant;      /* dband  : kapalı çevrimde kabul edilen hata  */
    float kayma_esik;    /* ferr   : adım kaçırma eşiği (step)          */
    int   kaymada_dur;   /* stallstop                                   */
    float home_hiz;      /* homev                                       */
    int   home_yon;      /* homedir: -1 / +1                            */
    int   home_yontem;   /* homem  : 0 limit anahtarı, 1 sensörsüz      */
    float home_esik;     /* hstall : sensörsüz home takılma eşiği       */
    float geri_cekil;    /* backoff                                     */
    int   yazilim_limit; /* slim                                        */
    float limit_min;     /* smin                                        */
    float limit_max;     /* smax                                        */
    int   telemetri_hz;  /* tele                                        */
    int   bekci_ms;      /* wdog   : PC sessiz kalırsa dur              */
    float sont_mohm;     /* rshunt : INA219 şönt direnci (mΩ)           */
} ayar_t;

extern ayar_t ayar;

/* ---- Çalışma modları */
enum { BOSTA = 0, JOG = 1, KONUMA_GIT = 2, SINYAL = 3, HOME = 4 };

/* ---- PC'ye bildirilen olaylar */
enum { OLAY_DONE = 1, OLAY_STALL, OLAY_LIMIT, OLAY_HOMED, OLAY_TRAVEL, OLAY_CALDONE,
       OLAY_HOMEFAIL, OLAY_SIGEND, OLAY_WDOG, OLAY_ESTOP, OLAY_START, OLAY_STOP, OLAY_RECOVER };

/* ---- Telemetri: PC'ye 100 Hz gönderilen anlık durum */
typedef struct {
    uint32_t zaman_ms;
    uint8_t  mod;
    uint16_t bayrak;     /* bit: 0 sürücü, 1 kapalı ç., 2 homed, 3 limMin, 4 limMax,
                                 5 estop, 6 kayma, 7 hareket, 8 yazılım limiti,
                                 10 akım sensörü bağlı, 11 sıcaklık sensörü bağlı */
    int32_t  referans;   /* olması gereken konum (step) */
    int32_t  komut;      /* gönderilen step sayısı      */
    int32_t  enkoder;    /* ölçülen konum (sayım)       */
    int32_t  v_komut;    /* step/s                      */
    int32_t  v_enkoder;  /* sayım/s                     */
    int32_t  z_indeks;
    int32_t  akim_mA;    /* INA219: sürücü besleme akımı  */
    int32_t  gerilim_mV; /* INA219: besleme gerilimi      */
    int32_t  sicaklik;   /* DHT11: °C x 10                */
    int32_t  nem;        /* DHT11: %RH x 10               */
} telemetri_t;

/* ---- Komutlar (dönüş: 0 tamam, -1 sürücü kapalı/estop, -2 meşgul, -3 hatalı) */
void kontrol_baslat(void);
void surucu(int ac);
void acil_stop(void);
int  acil_stop_kaldir(void);
void dur(void);
int  jog(float hiz);
int  konuma_git(float hedef, int goreli);
int  sinyal_baslat(const sinyal_t *s);
int  home_baslat(int kurs_olc);
int  sifirla(void);
int  esitle(void);
void cevrim_sec(int kapali);
void ayar_degisti(int geometri);
void pc_canli(void);
uint32_t kontrol_zaman_ms(void);

int  telemetri_al(telemetri_t *t);
int  olay_al(int *olay, int32_t *deger);

#endif

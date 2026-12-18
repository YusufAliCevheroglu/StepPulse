/* =============================================================================
 *  step_motor.c — A4988 sürücüsüne STEP darbesi üretir
 * =============================================================================
 *
 *  A4988'in mantığı çok basit:
 *     - DIR pini  : dönüş yönü
 *     - STEP pini : her yükselen kenarda motor 1 mikroadım ilerler
 *  Yani motorun HIZI = saniyedeki STEP darbesi sayısıdır.
 *
 *  Darbeleri nasıl üretiyoruz?  (faz akümülatörü yöntemi)
 *     Timer saniyede 200 000 kez kesme üretir. Her kesmede "akümülatör"e
 *     hız ile orantılı bir sayı eklenir. Akümülatör taşınca bir STEP atılır.
 *
 *        hız = 1000 step/s  ->  her 200 kesmede bir taşar -> 1000 darbe/s
 *        hız = 5000 step/s  ->  her 40 kesmede bir taşar  -> 5000 darbe/s
 *  En yüksek hız: her iki kesmede bir darbe (1 kesme 1, 1 kesme 0) = 100 000 step/s;
 *  sınır 96 000 step/s = 30 tur/s = 1800 rpm (datasheet tork-hız grafiğinin üst ucu)
 *  = 240 mm/s (8 mm hatve, 1/16 mikroadım).
 *
 *  Böylece hız her milisaniye değiştirilebilir ve hızlanma/yavaşlama pürüzsüz olur.
 */
#include "donanim.h"
#include "step_motor.h"

static volatile int32_t  konum = 0;          /* atılan toplam step (+ ileri, - geri) */
static volatile int32_t  artis = 0;          /* her kesmede eklenecek sayı (işaretli) */
static volatile uint8_t  yon_ters = 0;
static uint32_t akumulator = 0;
static uint8_t  step_yuksek = 0;             /* STEP pini şu an 1 mi?                */
static uint8_t  mevcut_yon = 2;              /* 2 = henüz yazılmadı                  */
static uint8_t  yon_bekle = 0;               /* yön değişince kısa bekleme           */

/* hız (step/s) -> kesme başına artış.  2^32 / STEP_TIK_HZ */
#define ARTIS_KATSAYI  (4294967296.0f / (float)STEP_TIK_HZ)

void motor_hiz_ver(float step_saniye)
{
    if (step_saniye >  MAKS_STEP_HIZI) step_saniye =  MAKS_STEP_HIZI;
    if (step_saniye < -MAKS_STEP_HIZI) step_saniye = -MAKS_STEP_HIZI;
    artis = (int32_t)(step_saniye * ARTIS_KATSAYI);
}

int32_t motor_konum(void) { return konum; }

void motor_konum_yaz(int32_t yeni)
{
    __disable_irq();          /* kesme ortasında yarım yazılmasın */
    konum = yeni;
    __enable_irq();
}

void motor_yon_ters(int ters) { yon_ters = ters ? 1 : 0; mevcut_yon = 2; }

/* ---- Saniyede 200 000 kez çalışan kesme ------------------------------------ */
void STEP_TIMER_KESMESI(void)
{
    TIM6->SR = ~TIM_SR_UIF;

    /* 1) Önceki kesmede STEP'i 1 yaptıysak şimdi 0 yap (darbe = 5 µs; A4988 en az 1 µs ister) */
    if (step_yuksek) { STEP_PIN_0(); step_yuksek = 0; }

    int32_t a = artis;
    if (a == 0) return;                               /* hız sıfır: step yok */

    /* 2) Yön değiştiyse önce DIR pinini yaz, sürücüye zaman tanı */
    uint8_t ileri = (a > 0);
    if (ileri != mevcut_yon) {
        mevcut_yon = ileri;
        DIR_PIN_YAZ(ileri ^ yon_ters);
        yon_bekle = 2;
        return;
    }
    if (yon_bekle) { yon_bekle--; return; }

    /* 3) Akümülatöre ekle; taşarsa bir step at */
    uint32_t eski = akumulator;
    akumulator += ileri ? (uint32_t)a : (uint32_t)(-a);
    if (akumulator < eski) {                          /* taştı */
        if (ileri ? LIMIT_MAX_BASILI() : LIMIT_MIN_BASILI()) return;   /* limite doğru gitme */
        STEP_PIN_1();
        step_yuksek = 1;
        konum += ileri ? 1 : -1;
    }
}

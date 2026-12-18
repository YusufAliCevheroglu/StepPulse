/* =============================================================================
 *  enkoder.c — E38S6G5 artımsal enkoderden gerçek konum ve hız
 * =============================================================================
 *
 *  Enkoder A ve B adında 90° kaydırılmış iki kare dalga verir:
 *
 *        A  _|‾‾|__|‾‾|__        A önde  -> ileri
 *        B  __|‾‾|__|‾‾|_        B önde  -> geri
 *
 *  STM32'nin TIM5 timer'ı "enkoder modunda" bu kenarları DONANIMLA sayar
 *  (işlemciyi hiç meşgul etmez). 360 P/R enkoder x 4 kenar = 1440 sayım/tur.
 *
 *  Step motor 3200 step/tur (1/16 mikroadım) olduğundan:
 *        konum_step = sayım x 3200 / 1440
 */
#include "donanim.h"
#include "enkoder.h"
#include "kontrol.h"

static int32_t sifir = 0;          /* sayacın "0" kabul edildiği değer */
static int32_t sayim = 0;
static int32_t gecmis[10];         /* son 10 ms'nin sayımları (hız için) */
static int     sira = 0;
static int32_t hiz = 0;

void enkoder_guncelle(void)
{
    sayim = ENKODER_SAYAC() * ayar.enk_yon - sifir;

    /* hız = son 10 ms'deki değişim x 100  (sayım/saniye) */
    int32_t on_ms_once = gecmis[sira];
    gecmis[sira] = sayim;
    sira = (sira + 1) % 10;
    hiz = (sayim - on_ms_once) * 100;
}

int32_t enkoder_sayim(void) { return sayim; }
int32_t enkoder_hiz(void)   { return hiz; }
float   enkoder_step(void)  { return (float)sayim * ayar.step_tur / ayar.sayim_tur; }

void enkoder_hizala(int32_t step_konum)
{
    int32_t hedef_sayim = (int32_t)((float)step_konum * ayar.sayim_tur / ayar.step_tur);
    sifir = ENKODER_SAYAC() * ayar.enk_yon - hedef_sayim;
    sayim = hedef_sayim;
    for (int i = 0; i < 10; i++) gecmis[i] = sayim;   /* hızda sıçrama olmasın */
    hiz = 0;
}

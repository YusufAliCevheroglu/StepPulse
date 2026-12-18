/* =============================================================================
 *  sinyal_uretec.c — Motora uygulanan test sinyalleri
 * =============================================================================
 *
 *  p = periyot içindeki konum (0 ... 1),  A = genlik,  d = duty
 *
 *    KARE         p < d ise +A, değilse -A                   ‾|_|‾|_
 *    SINUS        A·sin(2πp)                                 ∿∿∿
 *    UCGEN        d sürede -A'dan +A'ya çık, sonra in         /\/\
 *    TESTERE      -A'dan +A'ya doğrusal, sonra başa           /|/|
 *    TERS_TESTERE +A'dan -A'ya doğrusal, sonra başa           |\|\
 *    BASAMAK      sabit +A                                    _|‾‾‾
 *    RAMPA        bir periyotta 0'dan A'ya çık, orada kal     _/‾‾
 *    TRAPEZ       çık - bekle - in - bekle                    _/‾\_
 *    DARBE        p < d ise +A, değilse 0                     _|‾|__
 *    CHIRP        frekansı f'den f2'ye artan sinüs            ∿∿∿∿∿
 *    RASTGELE     her periyotta rastgele yeni bir seviye      _‾_‾‾_
 *
 *  Sinyalin ne anlama geldiğini kontrol.c belirler:
 *    hedef = KONUM  → değer, kızağın olması gereken KONUMU (ofset etrafında)
 *    hedef = HIZ    → değer, kızağın HIZI (ofset = taban hız); kızak ilerler
 */
#include <math.h>
#include <stdint.h>
#include "sinyal_uretec.h"

#define IKI_PI 6.2831853f

static float    rastgele_seviye = 0;
static int      rastgele_periyot = -1;
static uint32_t tohum = 12345;

static float rastgele(void)              /* -1 ... +1 arası basit rastgele sayı */
{
    tohum = tohum * 1103515245u + 12345u;
    return ((tohum >> 8) & 0xFFFF) / 32767.5f - 1.0f;
}

void sinyal_sifirla(void)
{
    rastgele_periyot = -1;
}

float sinyal_suresi(const sinyal_t *s)
{
    if (s->tekrar <= 0 || s->frekans <= 0) return 0;      /* sonsuz */
    return s->tekrar / s->frekans;
}

float sinyal_deger(const sinyal_t *s, float t)
{
    float A = s->genlik;
    float f = s->frekans;
    float d = s->duty;
    if (d < 0.01f) d = 0.01f;
    if (d > 0.99f) d = 0.99f;

    float x = t * f + s->faz;
    float p = x - floorf(x);                               /* 0..1 */

    switch (s->tur) {
    case KARE:          return (p < d) ? A : -A;
    case SINUS:         return A * sinf(IKI_PI * p);
    case UCGEN:         return (p < d) ? -A + 2 * A * p / d : A - 2 * A * (p - d) / (1 - d);
    case TESTERE:       return A * (2 * p - 1);
    case TERS_TESTERE:  return A * (1 - 2 * p);
    case BASAMAK:       return A;
    case RAMPA:         return A * fminf(t * f, 1.0f);
    case TRAPEZ:
        if (p < 0.25f) return -A + 2 * A * (p / 0.25f);           /* çık  */
        if (p < 0.50f) return A;                                   /* bekle */
        if (p < 0.75f) return A - 2 * A * ((p - 0.5f) / 0.25f);    /* in   */
        return -A;                                                 /* bekle */
    case DARBE:         return (p < d) ? A : 0;
    case CHIRP: {
        float T = sinyal_suresi(s);
        if (T <= 0) T = 10.0f;
        float faz = f * t + (s->frekans2 - f) * t * t / (2 * T);  /* frekans doğrusal artar */
        return A * sinf(IKI_PI * faz);
    }
    case RASTGELE: {
        int periyot = (int)floorf(x);
        if (periyot != rastgele_periyot) {                         /* yeni periyot: yeni seviye */
            rastgele_periyot = periyot;
            rastgele_seviye = A * rastgele();
        }
        return rastgele_seviye;
    }
    }
    return 0;
}

/* =============================================================================
 *  sicaklik_sensoru.c — DHT11 sıcaklık ve nem sensörü (Arduino A3 = PB0)
 * =============================================================================
 *
 *  DHT11 tek kabloyla haberleşir:
 *
 *   STM32:   ‾‾‾‾\______________/‾‾‾‾          (20 ms LOW = "ölç" komutu)
 *   DHT11:                        \__/‾‾\_/‾\_/‾‾‾\ ...   (40 bit)
 *                                 80µs 80µs  bit0  bit1
 *
 *   Her bit: 50 µs LOW + HIGH.   HIGH ≈ 27 µs → 0,   HIGH ≈ 70 µs → 1
 *   40 bit = nem (2 bayt) + sıcaklık (2 bayt) + kontrol toplamı (1 bayt)
 *
 *  Mikrosaniye ölçümü için kesmeleri KAPATMIYORUZ (motor adım kaçırırdı).
 *  Bunun yerine pinin her kenarında bir kesme (EXTI) oluşur ve o anki işlemci
 *  saat sayacı (DWT, 100 MHz → 1 µs = 100 sayım) kaydedilir. Kod çözme sonra
 *  ana döngüde yapılır. Okuma her 2 saniyede bir arka planda tekrarlanır.
 */
#include "donanim.h"
#include "kontrol.h"
#include "sicaklik_sensoru.h"

#define OKUMA_ARALIGI_MS  2000
#define SAAT_US           100u            /* 100 MHz: 1 µs = 100 saat sayımı */
#define MAKS_KENAR        100

static volatile uint32_t kenar_zamani[MAKS_KENAR];
static volatile uint8_t  kenar_seviye[MAKS_KENAR];
static volatile int      kenar_sayisi = 0;

static enum { BEKLE, BASLAT, DINLE } durum = BEKLE;
static uint32_t durum_zamani = 0;
static int      hata_sayisi = 3;
static int32_t  sicaklik = 0, nem = 0;

/* ---- pin: PB0 open-drain (1 yazınca hat serbest, pull-up yukarı çeker) */
#define HAT_BIRAK()   (GPIOB->BSRR = (1u << 0))
#define HAT_CEK()     (GPIOB->BSRR = (1u << 16))
#define HAT_OKU()     (GPIOB->IDR & 1u)

void sicaklik_sensoru_baslat(void)
{
    /* işlemci saat sayacı (DWT) */
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CYCCNT = 0;
    DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;

    /* PB0: çıkış, open-drain, pull-up */
    RCC->AHB1ENR |= RCC_AHB1ENR_GPIOBEN;
    HAT_BIRAK();
    GPIOB->OTYPER |= 1u;
    GPIOB->PUPDR = (GPIOB->PUPDR & ~3u) | 1u;
    GPIOB->MODER = (GPIOB->MODER & ~3u) | 1u;

    /* EXTI0 <- PB0, iki kenar; kesme yalnız dinleme sırasında açılır */
    RCC->APB2ENR |= RCC_APB2ENR_SYSCFGEN;
    SYSCFG->EXTICR[0] = (SYSCFG->EXTICR[0] & ~SYSCFG_EXTICR1_EXTI0) | SYSCFG_EXTICR1_EXTI0_PB;
    EXTI->RTSR |= EXTI_RTSR_TR0;
    EXTI->FTSR |= EXTI_FTSR_TR0;
    EXTI->IMR &= ~EXTI_IMR_MR0;
    NVIC_SetPriority(EXTI0_IRQn, 1);       /* kontrol döngüsünden önce çalışsın */
    NVIC_EnableIRQ(EXTI0_IRQn);
}

/* Her kenarda: zamanı ve seviyeyi kaydet */
void EXTI0_IRQHandler(void)
{
    uint32_t an = DWT->CYCCNT;
    EXTI->PR = EXTI_PR_PR0;
    if (kenar_sayisi < MAKS_KENAR) {
        kenar_zamani[kenar_sayisi] = an;
        kenar_seviye[kenar_sayisi] = (uint8_t)HAT_OKU();
        kenar_sayisi++;
    }
}

/* Kaydedilen kenarlardan 40 biti çöz. Başarılıysa 1 döner. */
static int coz(void)
{
    uint8_t bayt[5] = {0};
    int bit = 0;
    int n = kenar_sayisi;

    /* Her HIGH darbesinin süresi = düşen kenar - önceki yükselen kenar.
     * Son 40 HIGH darbesi veri bitleridir. */
    uint32_t sure[MAKS_KENAR];
    int darbe = 0;
    for (int i = 1; i < n; i++) {
        if (kenar_seviye[i] == 0 && kenar_seviye[i - 1] == 1)
            sure[darbe++] = (kenar_zamani[i] - kenar_zamani[i - 1]) / SAAT_US;
    }
    if (darbe < 40) return 0;

    for (int i = darbe - 40; i < darbe; i++, bit++) {
        bayt[bit / 8] <<= 1;
        if (sure[i] > 48) bayt[bit / 8] |= 1;            /* 27 µs → 0, 70 µs → 1 */
    }
    if ((uint8_t)(bayt[0] + bayt[1] + bayt[2] + bayt[3]) != bayt[4]) return 0;   /* kontrol toplamı */

    nem = bayt[0] * 10 + (bayt[1] % 10);
    sicaklik = (bayt[2] & 0x7F) * 10 + (bayt[3] % 10);
    if (bayt[3] & 0x80) sicaklik = -sicaklik;                                  /* eksi sıcaklık */
    return 1;
}

void sicaklik_sensoru_guncelle(void)
{
    uint32_t simdi = kontrol_zaman_ms();
    switch (durum) {
    case BEKLE:                                    /* 2 sn'de bir ölçüm başlat */
        if (simdi - durum_zamani >= OKUMA_ARALIGI_MS) {
            HAT_CEK();
            durum = BASLAT;
            durum_zamani = simdi;
        }
        break;
    case BASLAT:                                   /* 20 ms LOW tuttuktan sonra bırak */
        if (simdi - durum_zamani >= 20) {
            kenar_sayisi = 0;
            EXTI->PR = EXTI_PR_PR0;
            EXTI->IMR |= EXTI_IMR_MR0;
            HAT_BIRAK();
            durum = DINLE;
            durum_zamani = simdi;
        }
        break;
    case DINLE:                                    /* cevap ~5 ms sürer */
        if (simdi - durum_zamani >= 10) {
            EXTI->IMR &= ~EXTI_IMR_MR0;
            if (coz()) hata_sayisi = 0;
            else if (hata_sayisi < 3) hata_sayisi++;
            durum = BEKLE;
        }
        break;
    }
}

int     sicaklik_sensoru_var(void) { return hata_sayisi < 3; }
int32_t sicaklik_x10(void)         { return sicaklik; }
int32_t nem_x10(void)              { return nem; }

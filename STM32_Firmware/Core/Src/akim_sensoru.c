/* =============================================================================
 *  akim_sensoru.c — INA219 ile motor besleme akımı ve gerilimi
 * =============================================================================
 *
 *  Bağlantı (yüksek taraf ölçümü):
 *
 *     9 V (+) ──► INA219 Vin+ ──[0.1 Ω şönt]── Vin- ──► A4988 VMOT
 *
 *  INA219 şönt direnç üzerindeki küçük gerilimi ölçer:
 *        akım = şönt gerilimi / şönt direnci        (Ohm kanunu)
 *  Ayrıca Vin- ucundaki gerilimi (besleme gerilimi) ölçer.
 *
 *  Not: Bu, A4988'in kaynaktan çektiği akımdır (bobin faz akımı değil).
 *  Motor zorlanınca, sürtünme artınca veya bir arıza olunca bu akım değişir;
 *  sağlık izlemede bu değişim kullanılır.
 *
 *  INA219 registerları:   0x00 ayar   0x01 şönt gerilimi (1 bit = 10 µV)
 *                         0x02 hat gerilimi (bit 15..3, 1 bit = 4 mV)
 */
#include "donanim.h"
#include "i2c.h"
#include "kontrol.h"
#include "akim_sensoru.h"

#define INA219_ADRES   0x40        /* A0 = A1 = GND (modüllerde varsayılan) */
#define REG_AYAR       0x00
#define REG_SONT       0x01
#define REG_HAT        0x02

/* Ayar: 32 V aralık, ±320 mV şönt (0.1 Ω ile ±3.2 A), 12 bit, 8 ölçüm ortalaması,
 *       şönt + hat sürekli ölçüm. A4988'in PWM dalgalanması ortalamayla yumuşar.   */
#define INA219_AYAR    0x39DF

static int     bulundu = 0;
static int32_t akim_mA = 0;
static int32_t gerilim_mV = 0;
static uint32_t son_deneme = 0;

static int ayarla(void)
{
    return i2c_yaz16(INA219_ADRES, REG_AYAR, INA219_AYAR) == 0;
}

void akim_sensoru_baslat(void)
{
    i2c_baslat();
    bulundu = ayarla();
}

void akim_sensoru_guncelle(void)
{
    if (!bulundu) {                                   /* sonradan takılırsa yakala */
        if (kontrol_zaman_ms() - son_deneme > 1000) {
            son_deneme = kontrol_zaman_ms();
            i2c_kurtar();                             /* kilitli kaldıysa I2C'yi sıfırla */
            bulundu = ayarla();
        }
        return;
    }

    uint16_t sont, hat;
    if (i2c_oku16(INA219_ADRES, REG_SONT, &sont) || i2c_oku16(INA219_ADRES, REG_HAT, &hat)) {
        bulundu = 0;                                  /* kablo çıktı */
        akim_mA = 0;
        gerilim_mV = 0;
        return;
    }

    float sont_uV = (int16_t)sont * 10.0f;            /* işaretli, 10 µV adım */
    akim_mA = (int32_t)(sont_uV / ayar.sont_mohm);    /* µV / mΩ = mA */
    gerilim_mV = (int32_t)(hat >> 3) * 4;
}

int     akim_sensoru_var(void)    { return bulundu; }
int32_t motor_akimi_mA(void)      { return akim_mA; }
int32_t besleme_gerilimi_mV(void) { return gerilim_mV; }

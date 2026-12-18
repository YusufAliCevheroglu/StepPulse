/* =============================================================================
 *  KIZAKLI STEP MOTOR KONTROLÜ  —  NUCLEO-F410RB + A4988 + E38S6G5 enkoder + INA219
 * =============================================================================
 *
 *  Dosyalar:
 *    ayarlar.h        pin bağlantıları ve varsayılan değerler
 *    step_motor.c     A4988'e STEP darbeleri (50 kHz kesme)
 *    enkoder.c        gerçek konum ve hız ölçümü (TIM5 enkoder modu)
 *    akim_sensoru.c   INA219 ile motor besleme akımı ve gerilimi (I2C)
 *    sicaklik_sensoru.c DHT11 ile sıcaklık ve nem (tek kablo, 2 sn'de bir)
 *    sinyal_uretec.c  kare / sinüs / testere / üçgen / basamak referanslar
 *    kontrol.c        açık-kapalı çevrim kontrol, home, güvenlik (1 kHz kesme)
 *    haberlesme.c     PC arayüzü ile seri haberleşme
 *    sistem/          kartı hazırlayan kodlar (saat, pin, timer, UART, I2C)
 *
 *  Çalışma şekli:
 *    - Zaman kritik işler kesmelerde:  step üretimi (50 kHz), kontrol (1 kHz)
 *    - Ana döngü PC ile konuşur ve akım sensörünü okur (100 Hz)
 */
#include "donanim.h"
#include "kontrol.h"
#include "haberlesme.h"
#include "akim_sensoru.h"
#include "sicaklik_sensoru.h"

int main(void)
{
    kontrol_baslat();          /* varsayılan parametreler      */
    donanim_baslat();          /* saat, pinler, timerlar, UART  */
    akim_sensoru_baslat();     /* INA219 (I2C)                  */
    sicaklik_sensoru_baslat(); /* DHT11 (tek kablo)             */

    seri_yaz("READY " YAZILIM_SURUMU "\n");
    seri_yaz(akim_sensoru_var() ? "INFO INA219 bulundu\n" : "INFO INA219 bulunamadi\n");

    uint32_t son_akim_okuma = 0;

    while (1) {
        komutlari_isle();      /* PC'den gelen komutlar        */
        olaylari_gonder();     /* olaylar: DONE, STALL, ...    */
        telemetri_gonder();    /* anlık konum/hız/akım (100 Hz) */

        if (kontrol_zaman_ms() - son_akim_okuma >= 10) {    /* her 10 ms */
            son_akim_okuma = kontrol_zaman_ms();
            akim_sensoru_guncelle();
        }
        sicaklik_sensoru_guncelle();   /* kendi zamanlamasını kendisi yapar */
    }
}

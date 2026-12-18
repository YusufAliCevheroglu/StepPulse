/* =============================================================================
 *  haberlesme.c — PC arayüzü ile seri haberleşme (230400 baud, metin satırları)
 * =============================================================================
 *
 *  PC -> STM32 (komutlar)                 STM32 -> PC
 *  ---------------------------------      ------------------------------------
 *  EN 1            sürücüyü aç            OK EN              komut tamam
 *  JOG 2000        2000 step/s ile git    ERR JOG BUSY       komut reddedildi
 *  MOVE 16000      16000. step'e git      EV DONE 0          olay (hedefe varıldı)
 *  LOOP 1          kapalı çevrim          T,1234,2,3,...     telemetri (100 Hz)
 *  SIG tür hedef genlik ofset frekans duty faz tekrar frekans2
 *      ör. SIG 2 1 800 2000 0.5 0.5 0 3 0
 *          → sinüs, HIZ hedefi: hız = 2000 ± 800 step/s, 0.5 Hz, 3 periyot
 *  ESTOP / RESET   acil stop / kilidi kaldır
 *  HOME / CALIB    referansa git / kurs uzunluğunu ölç
 *  SET vmax 6000   parametre değiştir       GET  tüm parametreleri oku
 *
 *  Telemetri: T,zaman,mod,bayrak,referans,komut,enkoder,v_komut,v_enkoder,z,akim_mA,gerilim_mV,
 *             sicaklik(°C x10),nem(% x10)
 */
#include <string.h>
#include <stdlib.h>
#include <stdio.h>
#include "donanim.h"
#include "kontrol.h"
#include "haberlesme.h"

/* ---- SET/GET ile erişilen parametre tablosu */
typedef struct { const char *ad; char tip; void *adres; } parametre_t;   /* tip: 'f' ondalık, 'i' tam sayı */

static const parametre_t parametreler[] = {
    {"spr", 'f', &ayar.step_tur},     {"cpr", 'f', &ayar.sayim_tur},   {"encdir", 'i', &ayar.enk_yon},
    {"motdir", 'i', &ayar.mot_yon},   {"vmax", 'f', &ayar.vmax},       {"amax", 'f', &ayar.amax},
    {"kp", 'f', &ayar.kp},            {"ki", 'f', &ayar.ki},           {"ff", 'f', &ayar.ff},
    {"dband", 'f', &ayar.olu_bant},   {"ferr", 'f', &ayar.kayma_esik}, {"stallstop", 'i', &ayar.kaymada_dur},
    {"homev", 'f', &ayar.home_hiz},   {"homedir", 'i', &ayar.home_yon},{"homem", 'i', &ayar.home_yontem},
    {"hstall", 'f', &ayar.home_esik}, {"backoff", 'f', &ayar.geri_cekil}, {"slim", 'i', &ayar.yazilim_limit},
    {"smin", 'f', &ayar.limit_min},   {"smax", 'f', &ayar.limit_max},  {"tele", 'i', &ayar.telemetri_hz},
    {"wdog", 'i', &ayar.bekci_ms},    {"rshunt", 'f', &ayar.sont_mohm},
};
#define PARAMETRE_SAYISI (sizeof(parametreler) / sizeof(parametreler[0]))

/* küçük printf %f desteklemez: ondalığı elle yaz */
static char *ondalik_yaz(char *p, float v)
{
    if (v < 0) { *p++ = '-'; v = -v; }
    if (v > 2e9f) v = 2e9f;
    unsigned long tam = (unsigned long)v;
    unsigned long kesir = (unsigned long)((v - (float)tam) * 1000.0f + 0.5f);
    if (kesir >= 1000) { tam++; kesir -= 1000; }
    return p + sprintf(p, "%lu.%03lu", tam, kesir);
}

static void parametreleri_gonder(void)
{
    char b[640], *p = b;
    p += sprintf(p, "CFG");
    for (unsigned i = 0; i < PARAMETRE_SAYISI; i++) {
        p += sprintf(p, " %s=", parametreler[i].ad);
        if (parametreler[i].tip == 'f') p = ondalik_yaz(p, *(float *)parametreler[i].adres);
        else p += sprintf(p, "%d", *(int *)parametreler[i].adres);
    }
    strcpy(p, "\n");
    seri_yaz(b);
}

static int parametre_yaz(const char *ad, float deger)
{
    for (unsigned i = 0; i < PARAMETRE_SAYISI; i++) {
        if (strcmp(ad, parametreler[i].ad) != 0) continue;
        if (parametreler[i].tip == 'f') *(float *)parametreler[i].adres = deger;
        else *(int *)parametreler[i].adres = (int)deger;
        int geometri = !strcmp(ad, "spr") || !strcmp(ad, "cpr") || !strcmp(ad, "encdir");
        ayar_degisti(geometri);
        return 0;
    }
    return -3;
}

static void cevap(int sonuc, const char *komut)
{
    char b[64];
    const char *neden[] = {"", " DISABLED_OR_ESTOP", " BUSY", " ARG"};
    snprintf(b, sizeof b, "%s %s%s\n", sonuc == 0 ? "OK" : "ERR", komut, neden[-sonuc]);
    seri_yaz(b);
}

/* ---- Tek bir komut satırını çalıştır */
static void komut_calistir(char *satir)
{
    char *k[10];
    int n = 0;
    for (char *t = strtok(satir, " ,"); t && n < 10; t = strtok(NULL, " ,")) k[n++] = t;
    if (n == 0) return;
    for (char *c = k[0]; *c; c++) if (*c >= 'a' && *c <= 'z') *c -= 32;   /* büyük harfe çevir */
    float sayi[10] = {0};
    for (int i = 1; i < n; i++) sayi[i] = strtof(k[i], NULL);
    const char *komut = k[0];

    if (!strcmp(komut, "PING")) { kontrol_kilitle(); pc_canli(); kontrol_kilit_ac(); seri_yaz("PONG\n"); return; }
    if (!strcmp(komut, "VER"))  { seri_yaz("VER " YAZILIM_SURUMU "\n"); return; }
    if (!strcmp(komut, "GET"))  { parametreleri_gonder(); return; }

    int s = 0;
    kontrol_kilitle();                          /* kontrol döngüsü değişkenlere dokunmasın */
    pc_canli();
    if      (!strcmp(komut, "ESTOP")) acil_stop();
    else if (!strcmp(komut, "RESET")) s = acil_stop_kaldir();
    else if (!strcmp(komut, "EN"))    surucu((int)sayi[1]);
    else if (!strcmp(komut, "STOP"))  dur();
    else if (!strcmp(komut, "JOG"))   s = jog(sayi[1]);
    else if (!strcmp(komut, "MOVE"))  s = konuma_git(sayi[1], 0);
    else if (!strcmp(komut, "MOVR"))  s = konuma_git(sayi[1], 1);
    else if (!strcmp(komut, "LOOP"))  cevrim_sec((int)sayi[1]);
    else if (!strcmp(komut, "HOME"))  s = home_baslat(0);
    else if (!strcmp(komut, "CALIB")) s = home_baslat(1);
    else if (!strcmp(komut, "ZERO"))  s = sifirla();
    else if (!strcmp(komut, "SYNC"))  s = esitle();
    else if (!strcmp(komut, "SET"))   s = (n >= 3) ? parametre_yaz(k[1], sayi[2]) : -3;
    else if (!strcmp(komut, "SIG")) {
        sinyal_t sg;
        sg.tur      = (int)sayi[1];
        sg.hedef    = (int)sayi[2];
        sg.genlik   = sayi[3];
        sg.ofset    = sayi[4];
        sg.frekans  = sayi[5];
        sg.duty     = sayi[6];
        sg.faz      = sayi[7];
        sg.tekrar   = sayi[8];
        sg.frekans2 = sayi[9];
        s = (n >= 10) ? sinyal_baslat(&sg) : -3;
    }
    else { kontrol_kilit_ac(); seri_yaz("ERR UNKNOWN\n"); return; }
    kontrol_kilit_ac();
    cevap(s, komut);
}

void komutlari_isle(void)
{
    char satir[128];
    while (seri_satir_oku(satir, sizeof satir) >= 0) komut_calistir(satir);
}

void olaylari_gonder(void)
{
    static const char *adlar[] = {"?", "DONE", "STALL", "LIMIT", "HOMED", "TRAVEL", "CALDONE",
                                  "HOMEFAIL", "SIGEND", "WDOG", "ESTOP", "START", "STOP", "RECOVER"};
    int o; int32_t d; char b[48];
    while (olay_al(&o, &d)) {
        snprintf(b, sizeof b, "EV %s %ld\n", adlar[o], (long)d);
        seri_yaz(b);
    }
}

void telemetri_gonder(void)
{
    telemetri_t t;
    char b[128];
    if (!telemetri_al(&t)) return;
    int n = snprintf(b, sizeof b, "T,%lu,%u,%u,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld\n",
                     (unsigned long)t.zaman_ms, t.mod, t.bayrak, (long)t.referans, (long)t.komut,
                     (long)t.enkoder, (long)t.v_komut, (long)t.v_enkoder, (long)t.z_indeks,
                     (long)t.akim_mA, (long)t.gerilim_mV, (long)t.sicaklik, (long)t.nem);
    if (seri_bos_yer() > n + 64) seri_yaz(b);     /* komut cevaplarına yer bırak */
}

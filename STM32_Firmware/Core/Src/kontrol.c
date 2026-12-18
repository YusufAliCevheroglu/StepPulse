/* =============================================================================
 *  kontrol.c — Hareket kontrolü (her 1 ms'de bir çalışır)
 * =============================================================================
 *
 *  Her milisaniyede şu sıra izlenir  (en alttaki TIM4_IRQHandler):
 *
 *     1. Sensörleri oku          (enkoder, limit anahtarları, acil stop butonu)
 *     2. Moda göre hız hesapla   (JOG / KONUMA GİT / SİNYAL / HOME)
 *     3. Güvenlik sınırları      (yazılım limiti, hız ve ivme sınırı, limit anahtarı)
 *     4. Hızı step motora ver
 *     5. Adım kaçırma kontrolü   (gönderilen step ile enkoder karşılaştırılır)
 *     6. Telemetri hazırla
 *
 *  AÇIK ÇEVRİM  : "Motor gönderdiğim kadar step attı" varsayılır. Konum = step sayısı.
 *  KAPALI ÇEVRİM: Konum enkoderden ölçülür. Hata = hedef - ölçülen; bu hata sıfırlanana
 *                 kadar motor sürülür. Adım kaçırılsa bile hedefe ulaşılır.
 */
#include <math.h>
#include "donanim.h"
#include "kontrol.h"
#include "step_motor.h"
#include "enkoder.h"
#include "akim_sensoru.h"
#include "sicaklik_sensoru.h"

ayar_t ayar;

/* ============================================================ durum değişkenleri */
static volatile int mod = BOSTA;
static int surucu_acik = 0, estop = 0, kapali_cevrim = 0, homed = 0;
static int kayma = 0, hareket_var = 0;
static int limit_min = 0, limit_max = 0;

static float v_komut = 0;          /* motora verilen hız (step/s)            */
static float ref_konum = 0;        /* referans: olması gereken konum (step)  */
static float ref_hiz = 0;          /* referans hız (step/s)                  */
static float integral = 0;
static float hiz_olcek = 1.0f;     /* kayma sonrası hız düşürme oranı        */
static int   ani_dur = 0;          /* bu döngüde rampasız dur                */

static float jog_hizi = 0;
static float hedef = 0;            /* KONUMA GİT hedefi                      */
static float profil_vmax = 0;
static int   profil_bitti = 0, oturma_ms = 0, bekleme_ms = 0;

static sinyal_t sinyal;
static float sinyal_t0 = 0;        /* sinyalin başlangıcından beri geçen süre */
static float sinyal_bitis = 0;     /* toplam süre (s), 0 = sonsuz             */

static int   home_adim = 0;        /* 0 ara, 1 geri çekil, 2 karşı ucu ara, 3 dön */
static int   kurs_olc = 0;
static uint32_t home_t0 = 0;
static float ara_step0 = 0, ara_enk0 = 0;

static uint32_t zaman_ms = 0, son_pc_ms = 0;

/* ============================================================ olay kuyruğu */
#define KUYRUK 16
static volatile struct { uint8_t olay; int32_t deger; } kuyruk[KUYRUK];
static volatile uint32_t k_bas = 0, k_son = 0;

static void olay(int o, int32_t deger)
{
    uint32_t n = (k_bas + 1u) % KUYRUK;
    if (n == k_son) return;
    kuyruk[k_bas].olay = (uint8_t)o;
    kuyruk[k_bas].deger = deger;
    k_bas = n;
}

int olay_al(int *o, int32_t *deger)
{
    if (k_son == k_bas) return 0;
    *o = kuyruk[k_son].olay;
    *deger = kuyruk[k_son].deger;
    k_son = (k_son + 1u) % KUYRUK;
    return 1;
}

/* ============================================================ yardımcılar */
static float sinirla(float x, float alt, float ust) { return x < alt ? alt : (x > ust ? ust : x); }
static int32_t yuvarla(float x) { return (int32_t)(x >= 0 ? x + 0.5f : x - 0.5f); }

/* Geri besleme: açık çevrimde step sayısı, kapalı çevrimde enkoder */
static float olculen_konum(void)
{
    return kapali_cevrim ? enkoder_step() : (float)motor_konum();
}

static void step_sayacini_enkodere_esitle(void) { motor_konum_yaz(yuvarla(enkoder_step())); }

static void burayi_sifir_yap(void)
{
    motor_konum_yaz(0);
    enkoder_hizala(0);
    ref_konum = 0;
    ref_hiz = 0;
}

static void bosta(void) { mod = BOSTA; jog_hizi = 0; }

static void hemen_dur(void)
{
    v_komut = 0;
    ref_hiz = 0;
    motor_hiz_ver(0);
    ani_dur = 1;
}

/* ============================================================ KONUM KONTROLCÜSÜ
 *   hız = ff·ref_hız  +  Kp·hata  +  Ki·∫hata
 *   hata = ref_konum - ölçülen_konum
 */
static float takip_hizi(float ref_k, float ref_v, int hedefte_bekliyor)
{
    float hata = ref_k - olculen_konum();

    if (kapali_cevrim) {
        /* enkoder çözünürlüğü sınırlı: küçük hatada motoru titretme */
        if (hedefte_bekliyor && fabsf(hata) < ayar.olu_bant) hata = 0;
        integral = sinirla(integral + ayar.ki * hata * DT, -0.5f * ayar.vmax, 0.5f * ayar.vmax);
    } else {
        integral = 0;
    }
    return ayar.ff * ref_v + ayar.kp * hata + integral;
}

/* ============================================================ TRAPEZ HIZ PROFİLİ
 *   hız
 *    ^    ______
 *    |   /      \       hızlan (amax) -> sabit hız (vmax) -> yavaşla
 *    |__/        \___> zaman
 *
 *   Durma mesafesi formülü:  v = √(2·a·kalan_yol)
 */
static void profil_baslat(float hedef_konum, float vmax)
{
    hedef = (float)yuvarla(hedef_konum);
    profil_vmax = vmax;
    ref_konum = kapali_cevrim ? (float)yuvarla(enkoder_step()) : (float)motor_konum();
    ref_hiz = 0;
    profil_bitti = 0;
    oturma_ms = 0;
    bekleme_ms = 0;
    integral = 0;
}

static int profil_ilerlet(float vmax)       /* bitince 1 döner */
{
    float kalan = hedef - ref_konum;
    float a = ayar.amax;

    float istenen = sqrtf(2.0f * a * fabsf(kalan));      /* durabilmek için izin verilen hız */
    if (istenen > vmax) istenen = vmax;
    if (kalan < 0) istenen = -istenen;

    ref_hiz += sinirla(istenen - ref_hiz, -a * DT, a * DT);   /* ivme sınırı */
    float yeni = ref_konum + ref_hiz * DT;

    if ((kalan >= 0 && yeni >= hedef) || (kalan <= 0 && yeni <= hedef)) {   /* hedefe vardı */
        ref_konum = hedef;
        ref_hiz = 0;
        return 1;
    }
    ref_konum = yeni;
    return 0;
}

/* ============================================================ MODLAR
 * Her mod fonksiyonu o anda istenen hızı (step/s) döndürür. */

static float mod_jog(void)
{
    return jog_hizi;
}

static float mod_konuma_git(void)
{
    if (!profil_bitti) profil_bitti = profil_ilerlet(profil_vmax * hiz_olcek);
    float v = takip_hizi(ref_konum, ref_hiz, profil_bitti);

    if (profil_bitti) {                    /* hedefe yerleşti mi? */
        float hata = hedef - olculen_konum();
        float tolerans = kapali_cevrim ? fmaxf(ayar.olu_bant, 1.0f) : 0.5f;
        oturma_ms = (fabsf(hata) <= tolerans) ? oturma_ms + 1 : 0;
        bekleme_ms++;
        if (oturma_ms >= 20 || bekleme_ms > 3000) {
            bosta();
            olay(OLAY_DONE, yuvarla(hedef - enkoder_step()));   /* gerçek hedef hatası */
            return 0;
        }
    }
    return v;
}

/* SİNYAL modu:
 *   hedef = KONUM → ref_konum = ofset + sinyal         (kızak ileri-geri gider)
 *   hedef = HIZ   → ref_hiz   = ofset + sinyal         (kızak tek yönde ilerler,
 *                   ref_konum = hızın zamanla toplamı   hızı sinyale göre değişir) */
static float mod_sinyal(void)
{
    sinyal_t0 += DT;
    if (sinyal_bitis > 0 && sinyal_t0 >= sinyal_bitis) {        /* süre doldu */
        bosta();
        olay(OLAY_SIGEND, 0);
        return 0;
    }

    float deger = sinyal_deger(&sinyal, sinyal_t0);

    if (sinyal.hedef == HEDEF_KONUM) {
        float yeni_konum = sinyal.ofset + deger;
        ref_hiz = (yeni_konum - ref_konum) / DT;                  /* konumun türevi = hız */
        ref_konum = yeni_konum;
    } else {
        ref_hiz = sinyal.ofset + deger;
        ref_konum += ref_hiz * DT;                                /* hızın integrali = konum */
    }

    if (ayar.yazilim_limit && (ref_konum < ayar.limit_min || ref_konum > ayar.limit_max)) {
        if (sinyal.hedef == HEDEF_HIZ) {                          /* kızak uca geldi: bitir */
            bosta();
            olay(OLAY_SIGEND, 2);
            return 0;
        }
        ref_konum = sinirla(ref_konum, ayar.limit_min, ayar.limit_max);
        ref_hiz = 0;
    }
    return takip_hizi(ref_konum, ref_hiz, 0);
}

/* HOME: uca git -> dokununca dur -> biraz geri çekil -> orası 0 olsun.
 * Kurs ölçümünde ayrıca karşı uca gidilir, aradaki mesafe ölçülür.          */
static float mod_home(void)
{
    uint32_t gecen = zaman_ms - home_t0;
    float konum = (float)motor_konum();

    if (home_adim == 0 || home_adim == 2) {          /* ---- uca doğru ara */
        int yon = (home_adim == 0) ? ayar.home_yon : -ayar.home_yon;
        float hiz = (home_adim == 2 && ayar.home_yontem == 0) ? fminf(3 * ayar.home_hiz, ayar.vmax)
                                                               : ayar.home_hiz;
        int anahtar = (yon < 0) ? limit_min : limit_max;
        int ters_anahtar = (yon < 0) ? limit_max : limit_min;
        int buldu = anahtar;

        if (ayar.home_yontem == 0 && ters_anahtar && home_adim == 0) {
            bosta(); hemen_dur(); olay(OLAY_HOMEFAIL, 1);           /* yanlış uç */
            return 0;
        }
        if (ayar.home_yontem == 1) {
            /* SENSÖRSÜZ: step gidiyor ama enkoder ilerlemiyorsa kızak uca dayanmıştır */
            float fark = (konum - ara_step0) - (enkoder_step() - ara_enk0);
            if (gecen > 300 && fabsf(fark) > ayar.home_esik) buldu = 1;
        }
        if (gecen > 300000) { bosta(); hemen_dur(); olay(OLAY_HOMEFAIL, 2); return 0; }

        if (!buldu) return yon * hiz;

        hemen_dur();
        step_sayacini_enkodere_esitle();
        konum = (float)motor_konum();
        if (home_adim == 0) {
            profil_baslat(konum - ayar.home_yon * ayar.geri_cekil, ayar.home_hiz);
            home_adim = 1;
        } else {                                         /* karşı uç bulundu: kurs */
            olay(OLAY_TRAVEL, yuvarla(fabsf(konum)));
            if (ayar.home_yon < 0) { ayar.limit_min = 0; ayar.limit_max = konum - ayar.geri_cekil; }
            else                   { ayar.limit_max = 0; ayar.limit_min = konum + ayar.geri_cekil; }
            ayar.yazilim_limit = 1;
            profil_baslat(0, ayar.vmax);
            home_adim = 3;
        }
        home_t0 = zaman_ms;
        return 0;
    }

    /* ---- geri çekil (1) veya sıfıra dön (3): açık çevrim profil */
    int eski = kapali_cevrim;
    kapali_cevrim = 0;
    if (!profil_bitti) profil_bitti = profil_ilerlet(profil_vmax);
    float v = takip_hizi(ref_konum, ref_hiz, profil_bitti);
    kapali_cevrim = eski;

    if (profil_bitti && fabsf(hedef - konum) < 0.5f) {
        ani_dur = 1;
        if (home_adim == 1) {
            burayi_sifir_yap();
            homed = 1;
            olay(OLAY_HOMED, 0);
            if (kurs_olc) { home_adim = 2; home_t0 = zaman_ms; ara_step0 = 0; ara_enk0 = 0; }
            else bosta();
        } else {
            bosta();
            olay(OLAY_CALDONE, yuvarla(ayar.limit_max - ayar.limit_min));
        }
        return 0;
    }
    return v;
}

/* ============================================================ GÜVENLİK */
static float yazilim_limiti_uygula(float v)
{
    /* sınıra kalan yolda durabileceğimiz hızdan hızlı gitme */
    if (!ayar.yazilim_limit || mod == HOME) return v;
    float konum = (float)motor_konum();
    float v_ust =  sqrtf(2.0f * ayar.amax * fmaxf(ayar.limit_max - konum, 0));
    float v_alt = -sqrtf(2.0f * ayar.amax * fmaxf(konum - ayar.limit_min, 0));
    return sinirla(v, v_alt, v_ust);
}

static void rampa_uygula(float istenen)
{
    float vmax = (mod == HOME) ? fmaxf(3 * ayar.home_hiz, ayar.vmax) : ayar.vmax * hiz_olcek;
    if (vmax > MAKS_STEP_HIZI) vmax = MAKS_STEP_HIZI;
    istenen = sinirla(istenen, -vmax, vmax);

    if (ani_dur) v_komut = istenen;
    else         v_komut += sinirla(istenen - v_komut, -ayar.amax * DT, ayar.amax * DT);  /* ivme sınırı */

    if (mod == BOSTA && fabsf(v_komut) < ayar.amax * DT) v_komut = 0;
}

static void limit_anahtari_kontrol(void)
{
    if (mod == HOME) return;
    if (limit_min && v_komut < 0) { hemen_dur(); bosta(); olay(OLAY_LIMIT, -1); }
    if (limit_max && v_komut > 0) { hemen_dur(); bosta(); olay(OLAY_LIMIT, 1); }
}

/* Adım kaçırma: gönderilen step ile enkoderin gördüğü arasındaki fark */
static void kayma_kontrol(void)
{
    float fark = (float)motor_konum() - enkoder_step();

    if (fabsf(fark) < 0.5f * ayar.kayma_esik) { kayma = 0; return; }
    if (fabsf(fark) <= ayar.kayma_esik || kayma) return;

    kayma = 1;
    olay(OLAY_STALL, yuvarla(fark));

    if (kapali_cevrim && (mod == KONUMA_GIT || mod == SINYAL || mod == JOG)) {
        /* KAPALI ÇEVRİM KURTARMA: dur, gerçek konumu esas al, %80 hızla devam et */
        hemen_dur();
        step_sayacini_enkodere_esitle();
        hiz_olcek = fmaxf(0.2f, hiz_olcek * 0.8f);
        if (mod == KONUMA_GIT) { ref_konum = enkoder_step(); profil_bitti = 0; oturma_ms = 0; bekleme_ms = 0; }
        kayma = 0;
        olay(OLAY_RECOVER, yuvarla(hiz_olcek * 100));
    } else if (ayar.kaymada_dur && mod != HOME) {
        hemen_dur();
        bosta();
    }
}

/* ============================================================ TELEMETRİ */
static volatile telemetri_t tel;
static volatile int tel_hazir = 0;
static int tel_sayac = 0;

static void telemetri_hazirla(void)
{
    int bolen = ayar.telemetri_hz > 0 ? (int)(KONTROL_HZ / (uint32_t)ayar.telemetri_hz) : 0;
    if (bolen == 0 || ++tel_sayac < bolen) return;
    tel_sayac = 0;
    tel.zaman_ms = zaman_ms;
    tel.mod = (uint8_t)mod;
    tel.bayrak = (uint16_t)(surucu_acik << 0 | kapali_cevrim << 1 | homed << 2 | limit_min << 3 |
                            limit_max << 4 | estop << 5 | kayma << 6 | hareket_var << 7 |
                            ayar.yazilim_limit << 8 | akim_sensoru_var() << 10 |
                            sicaklik_sensoru_var() << 11);
    tel.referans = (mod == BOSTA || mod == JOG) ? motor_konum() : yuvarla(ref_konum);
    tel.komut = motor_konum();
    tel.enkoder = enkoder_sayim();
    tel.v_komut = yuvarla(v_komut);
    tel.v_enkoder = enkoder_hiz();
    tel.z_indeks = z_indeks_sayisi;
    tel.akim_mA = motor_akimi_mA();
    tel.gerilim_mV = besleme_gerilimi_mV();
    tel.sicaklik = sicaklik_x10();
    tel.nem = nem_x10();
    tel_hazir = 1;
}

int telemetri_al(telemetri_t *t)
{
    if (!tel_hazir) return 0;
    kontrol_kilitle();
    *t = *(telemetri_t *)&tel;
    tel_hazir = 0;
    kontrol_kilit_ac();
    return 1;
}

/* ============================================================ ANA DÖNGÜ (1 kHz) */
void KONTROL_TIMER_KESMESI(void)
{
    TIM9->SR = ~TIM_SR_UIF;
    zaman_ms++;
    ani_dur = 0;

    /* 1) Sensörler */
    enkoder_guncelle();
    limit_min = LIMIT_MIN_BASILI();
    limit_max = LIMIT_MAX_BASILI();
    if (ESTOP_BUTONU() && !estop) acil_stop();

    /* PC sessiz kaldıysa (kablo koptu, program kapandı) dur */
    if (ayar.bekci_ms > 0 && mod != BOSTA && zaman_ms - son_pc_ms > (uint32_t)ayar.bekci_ms) {
        bosta();
        olay(OLAY_WDOG, 0);
    }

    /* 2) Moda göre istenen hız */
    float istenen = 0;
    switch (mod) {
    case JOG:        istenen = mod_jog();        break;
    case KONUMA_GIT: istenen = mod_konuma_git(); break;
    case SINYAL:     istenen = mod_sinyal();     break;
    case HOME:       istenen = mod_home();       break;
    default:         istenen = 0;                break;
    }

    /* 3) Güvenlik */
    istenen = yazilim_limiti_uygula(istenen);
    rampa_uygula(istenen);
    limit_anahtari_kontrol();
    if (estop || !surucu_acik) { hemen_dur(); if (mod != BOSTA) bosta(); }

    /* 4) Motora ver */
    motor_hiz_ver(v_komut);

    /* 5) Adım kaçırma */
    kayma_kontrol();

    /* 6) Başlama / durma zamanı, LED'ler, telemetri */
    int hareketli = (v_komut != 0.0f);
    if (hareketli && !hareket_var) olay(OLAY_START, (int32_t)zaman_ms);
    if (!hareketli && hareket_var && mod == BOSTA) olay(OLAY_STOP, (int32_t)zaman_ms);
    if (hareketli) hareket_var = 1; else if (mod == BOSTA) hareket_var = 0;

    /* LED: sürekli = hazır, hızlı = hareket, yavaş = sürücü kapalı / acil stop */
    led_yak(surucu_acik && !estop ? (hareketli ? (zaman_ms / 100) & 1 : 1) : (zaman_ms / 500) & 1);
    telemetri_hazirla();
}

/* ============================================================ KOMUTLAR
 * haberlesme.c bu fonksiyonları PC'den gelen komutlarla çağırır. */
static int hareket_edebilir(void) { return surucu_acik && !estop; }
static int mesgul(void) { return mod != BOSTA || v_komut != 0.0f; }

void kontrol_baslat(void)
{
    ayar.step_tur = VARS_STEP_TUR;   ayar.sayim_tur = VARS_SAYIM_TUR;
    ayar.enk_yon = VARS_ENK_YON;     ayar.mot_yon = 1;
    ayar.vmax = VARS_VMAX;           ayar.amax = VARS_AMAX;
    ayar.kp = VARS_KP;               ayar.ki = 0;            ayar.ff = 1.0f;
    ayar.olu_bant = 2;               ayar.kayma_esik = VARS_KAYMA_ESIK;
    ayar.kaymada_dur = 0;
    ayar.home_hiz = VARS_HOME_HIZ;   ayar.home_yon = -1;     ayar.home_yontem = 0;
    ayar.home_esik = 64;             ayar.geri_cekil = VARS_GERI_CEKIL;
    ayar.yazilim_limit = 0;          ayar.limit_min = -1e9f; ayar.limit_max = 1e9f;
    ayar.telemetri_hz = 100;         ayar.bekci_ms = 1500;
    ayar.sont_mohm = VARS_SONT_MOHM;
}

void pc_canli(void) { son_pc_ms = zaman_ms; }
uint32_t kontrol_zaman_ms(void) { return zaman_ms; }

void surucu(int ac)
{
    if (ac && estop) return;
    if (ac && !surucu_acik) step_sayacini_enkodere_esitle();   /* elle oynatıldıysa */
    surucu_acik = ac ? 1 : 0;
    if (surucu_acik) SURUCU_AC();
    else { hemen_dur(); bosta(); SURUCU_KAPAT(); }
}

void acil_stop(void)
{
    estop = 1;
    hemen_dur();
    bosta();
    surucu_acik = 0;
    SURUCU_KAPAT();
    olay(OLAY_ESTOP, 0);
}

int acil_stop_kaldir(void)
{
    if (ESTOP_BUTONU()) return -1;
    estop = 0;
    kayma = 0;
    return 0;
}

void dur(void) { bosta(); }

int jog(float hiz)
{
    if (!hareket_edebilir()) return -1;
    if (mod != JOG && mod != BOSTA) return -2;
    if (mod != JOG) hiz_olcek = 1.0f;
    jog_hizi = hiz;
    mod = JOG;
    return 0;
}

int konuma_git(float deger, int goreli)
{
    if (!hareket_edebilir()) return -1;
    if (mod == HOME) return -2;
    float hedef_konum = goreli ? olculen_konum() + deger : deger;
    if (ayar.yazilim_limit) hedef_konum = sinirla(hedef_konum, ayar.limit_min, ayar.limit_max);
    profil_baslat(hedef_konum, ayar.vmax);
    hiz_olcek = 1.0f;
    if (v_komut != 0.0f) ref_hiz = v_komut;        /* hareket halindeyse mevcut hızdan devam */
    mod = KONUMA_GIT;
    return 0;
}

int sinyal_baslat(const sinyal_t *s)
{
    if (!hareket_edebilir()) return -1;
    if (mod == HOME) return -2;
    if (s->tur < KARE || s->tur > RASTGELE || s->frekans <= 0) return -3;
    sinyal = *s;
    sinyal_t0 = 0;
    sinyal_bitis = sinyal_suresi(s);
    sinyal_sifirla();
    ref_konum = olculen_konum();                  /* sinyal bulunduğu yerden başlar */
    ref_hiz = 0;
    integral = 0;
    hiz_olcek = 1.0f;
    mod = SINYAL;
    return 0;
}

int home_baslat(int kurs)
{
    if (!hareket_edebilir()) return -1;
    if (mesgul()) return -2;
    kurs_olc = kurs;
    home_adim = 0;
    home_t0 = zaman_ms;
    homed = 0;
    if (kurs) ayar.yazilim_limit = 0;
    step_sayacini_enkodere_esitle();
    ara_step0 = (float)motor_konum();
    ara_enk0 = enkoder_step();
    if (ayar.home_yontem == 0 && ((ayar.home_yon < 0 && limit_min) || (ayar.home_yon > 0 && limit_max))) {
        profil_baslat(ara_step0 - ayar.home_yon * ayar.geri_cekil, ayar.home_hiz);   /* zaten uçta */
        home_adim = 1;
    }
    mod = HOME;
    return 0;
}

int sifirla(void)
{
    if (mesgul()) return -2;
    burayi_sifir_yap();
    kayma = 0;
    return 0;
}

int esitle(void)
{
    if (mesgul()) return -2;
    step_sayacini_enkodere_esitle();
    kayma = 0;
    return 0;
}

void cevrim_sec(int kapali)
{
    if (kapali && !kapali_cevrim) step_sayacini_enkodere_esitle();
    kapali_cevrim = kapali ? 1 : 0;
    integral = 0;
    if (mod == KONUMA_GIT) ref_konum = olculen_konum();
}

void ayar_degisti(int geometri)
{
    if (ayar.step_tur < 1) ayar.step_tur = 1;
    if (ayar.sayim_tur < 1) ayar.sayim_tur = 1;
    if (ayar.amax < 1) ayar.amax = 1;
    if (ayar.vmax > MAKS_STEP_HIZI) ayar.vmax = MAKS_STEP_HIZI;
    if (ayar.telemetri_hz > 500) ayar.telemetri_hz = 500;
    if (ayar.sont_mohm < 1) ayar.sont_mohm = 1;
    ayar.enk_yon = ayar.enk_yon < 0 ? -1 : 1;
    ayar.mot_yon = ayar.mot_yon < 0 ? -1 : 1;
    motor_yon_ters(ayar.mot_yon < 0);
    if (geometri) enkoder_hizala(motor_konum());   /* oran/yön değişti: enkoderi yeniden hizala */
}

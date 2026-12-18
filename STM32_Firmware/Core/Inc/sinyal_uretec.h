#ifndef SINYAL_URETEC_H
#define SINYAL_URETEC_H

/* Sinyal türleri */
enum { KARE = 1, SINUS, UCGEN, TESTERE, TERS_TESTERE, BASAMAK, RAMPA, TRAPEZ, DARBE, CHIRP, RASTGELE };

/* Sinyal neyi kontrol ediyor? */
enum { HEDEF_KONUM = 0,   /* sinyal = kızağın konumu  (ileri-geri hareket)        */
       HEDEF_HIZ   = 1 }; /* sinyal = kızağın hızı    (tek yönde ilerlerken tepki) */

typedef struct {
    int   tur;        /* KARE, SINUS, ...                                         */
    int   hedef;      /* HEDEF_KONUM veya HEDEF_HIZ                               */
    float genlik;     /* tepe değer: konumda step, hızda step/s                   */
    float ofset;      /* konumda merkez konum, hızda taban hız                    */
    float frekans;    /* Hz                                                       */
    float duty;       /* 0..1  (kare, üçgen, darbe)                               */
    float faz;        /* 0..1  (periyodun kesri)                                  */
    float tekrar;     /* periyot sayısı, 0 = durdurulana kadar                    */
    float frekans2;   /* yalnız CHIRP: bitiş frekansı (Hz)                        */
} sinyal_t;

void  sinyal_sifirla(void);
float sinyal_deger(const sinyal_t *s, float t);   /* t anındaki değer, -genlik..+genlik */
float sinyal_suresi(const sinyal_t *s);           /* toplam süre (s), 0 = sonsuz         */

#endif

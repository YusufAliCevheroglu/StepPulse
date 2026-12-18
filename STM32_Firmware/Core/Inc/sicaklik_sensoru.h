#ifndef SICAKLIK_SENSORU_H
#define SICAKLIK_SENSORU_H

#include <stdint.h>

void    sicaklik_sensoru_baslat(void);
void    sicaklik_sensoru_guncelle(void);   /* ana döngüden sık sık çağrılır */
int     sicaklik_sensoru_var(void);        /* 1 = son okumalar başarılı      */
int32_t sicaklik_x10(void);                /* °C x 10  (ör. 253 = 25.3 °C)   */
int32_t nem_x10(void);                     /* %RH x 10                       */

#endif

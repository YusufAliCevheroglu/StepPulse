#ifndef AKIM_SENSORU_H
#define AKIM_SENSORU_H

#include <stdint.h>

void    akim_sensoru_baslat(void);
void    akim_sensoru_guncelle(void);     /* ana döngüden ~100 Hz çağrılır */
int     akim_sensoru_var(void);          /* 1 = INA219 cevap veriyor      */
int32_t motor_akimi_mA(void);            /* sürücünün çektiği akım        */
int32_t besleme_gerilimi_mV(void);       /* VMOT gerilimi                 */

#endif

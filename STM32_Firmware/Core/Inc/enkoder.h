#ifndef ENKODER_H
#define ENKODER_H

#include <stdint.h>

void    enkoder_guncelle(void);            /* her 1 ms'de çağrılır                 */
int32_t enkoder_sayim(void);               /* gerçek konum, enkoder sayımı         */
float   enkoder_step(void);                /* gerçek konum, step cinsinden         */
int32_t enkoder_hiz(void);                 /* sayım / saniye                       */
void    enkoder_hizala(int32_t step_konum);/* enkoderi verilen step konumuna eşitle */

#endif

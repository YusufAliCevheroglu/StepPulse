/* i2c.h — I2C1 (PB8 = SCL / D15, PB9 = SDA / D14), 100 kHz, basit bekleyerek çalışan sürücü */
#ifndef I2C_H
#define I2C_H

#include <stdint.h>

void i2c_baslat(void);
void i2c_kurtar(void);    /* kilitlenen I2C'yi sıfırla (parazit sonrası) */
int  i2c_yaz16(uint8_t adres, uint8_t reg, uint16_t deger);    /* 0 = tamam, -1 = cevap yok */
int  i2c_oku16(uint8_t adres, uint8_t reg, uint16_t *deger);   /* 0 = tamam, -1 = cevap yok */

#endif

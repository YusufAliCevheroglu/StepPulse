/* =============================================================================
 *  i2c.c — I2C1 sürücüsü (register seviyesi, 100 kHz)
 *  PB8 = SCL (Arduino D15), PB9 = SDA (Arduino D14)
 *  Cihaz bağlı değilse her işlem kısa bir zaman aşımıyla -1 döner (program takılmaz).
 * ============================================================================= */
#include "donanim.h"
#include "i2c.h"

#define ZAMAN_ASIMI 20000u

static int bekle(uint32_t bayrak)
{
    for (uint32_t i = 0; i < ZAMAN_ASIMI; i++) {
        uint32_t sr1 = I2C1->SR1;
        if (sr1 & bayrak) return 0;
        if (sr1 & (I2C_SR1_AF | I2C_SR1_BERR | I2C_SR1_ARLO)) break;   /* cevap yok / hata */
    }
    I2C1->SR1 &= ~(I2C_SR1_AF | I2C_SR1_BERR | I2C_SR1_ARLO);
    I2C1->CR1 |= I2C_CR1_STOP;
    return -1;
}

static void adres_bayragini_temizle(void) { (void)I2C1->SR1; (void)I2C1->SR2; }

void i2c_baslat(void)
{
    RCC->AHB1ENR |= RCC_AHB1ENR_GPIOBEN;
    RCC->APB1ENR |= RCC_APB1ENR_I2C1EN;
    (void)RCC->APB1ENR;

    /* PB8, PB9: alternatif fonksiyon 4, open-drain, pull-up */
    for (int pin = 8; pin <= 9; pin++) {
        GPIOB->MODER   = (GPIOB->MODER & ~(3u << (pin * 2))) | (2u << (pin * 2));
        GPIOB->OTYPER |= (1u << pin);
        GPIOB->PUPDR   = (GPIOB->PUPDR & ~(3u << (pin * 2))) | (1u << (pin * 2));
        GPIOB->OSPEEDR |= (2u << (pin * 2));
        GPIOB->AFR[1]  = (GPIOB->AFR[1] & ~(0xFu << ((pin - 8) * 4))) | (4u << ((pin - 8) * 4));
    }

    I2C1->CR1 = I2C_CR1_SWRST;            /* temiz başlangıç */
    I2C1->CR1 = 0;
    I2C1->CR2 = 50;                       /* APB1 = 50 MHz */
    I2C1->CCR = 250;                      /* 50 MHz / (2 x 100 kHz) */
    I2C1->TRISE = 51;                     /* 1000 ns / 20 ns + 1 */
    I2C1->CR1 = I2C_CR1_PE;
}

/* Parazit sonrası I2C birimi "meşgul" durumunda kilitlenebilir (STM32F4'te bilinen durum).
 * Çözüm: birimi kapat, SCL'ye elle 9 darbe vererek sensörü serbest bırak, STOP üret,
 * sonra her şeyi baştan kur. */
void i2c_kurtar(void)
{
    I2C1->CR1 = 0;                                            /* birimi kapat */
    for (int pin = 8; pin <= 9; pin++)                        /* PB8, PB9 -> GPIO çıkış */
        GPIOB->MODER = (GPIOB->MODER & ~(3u << (pin * 2))) | (1u << (pin * 2));
    GPIOB->BSRR = (1u << 8) | (1u << 9);                      /* ikisi de serbest */

    for (int i = 0; i < 9; i++) {                             /* 9 saat darbesi */
        GPIOB->BSRR = (1u << (8 + 16));
        for (volatile int d = 0; d < 300; d++) {}
        GPIOB->BSRR = (1u << 8);
        for (volatile int d = 0; d < 300; d++) {}
    }
    GPIOB->BSRR = (1u << (9 + 16));                           /* STOP: SCL=1 iken SDA 0 -> 1 */
    for (volatile int d = 0; d < 300; d++) {}
    GPIOB->BSRR = (1u << 9);

    i2c_baslat();                                             /* yeniden kur (SWRST dahil) */
}

int i2c_yaz16(uint8_t adres, uint8_t reg, uint16_t deger)
{
    I2C1->CR1 |= I2C_CR1_START;
    if (bekle(I2C_SR1_SB)) return -1;
    I2C1->DR = (uint8_t)(adres << 1);                 /* yazma */
    if (bekle(I2C_SR1_ADDR)) return -1;
    adres_bayragini_temizle();
    I2C1->DR = reg;
    if (bekle(I2C_SR1_TXE)) return -1;
    I2C1->DR = (uint8_t)(deger >> 8);
    if (bekle(I2C_SR1_TXE)) return -1;
    I2C1->DR = (uint8_t)(deger & 0xFF);
    if (bekle(I2C_SR1_BTF)) return -1;
    I2C1->CR1 |= I2C_CR1_STOP;
    return 0;
}

int i2c_oku16(uint8_t adres, uint8_t reg, uint16_t *deger)
{
    /* 1) okunacak register numarasını yaz */
    I2C1->CR1 |= I2C_CR1_START;
    if (bekle(I2C_SR1_SB)) return -1;
    I2C1->DR = (uint8_t)(adres << 1);
    if (bekle(I2C_SR1_ADDR)) return -1;
    adres_bayragini_temizle();
    I2C1->DR = reg;
    if (bekle(I2C_SR1_BTF)) return -1;

    /* 2) yeniden başlat ve 2 bayt oku (referans kılavuzundaki 2 bayt yöntemi) */
    I2C1->CR1 |= I2C_CR1_START;
    if (bekle(I2C_SR1_SB)) return -1;
    I2C1->DR = (uint8_t)((adres << 1) | 1);           /* okuma */
    if (bekle(I2C_SR1_ADDR)) return -1;
    I2C1->CR1 = (I2C1->CR1 & ~I2C_CR1_ACK) | I2C_CR1_POS;
    adres_bayragini_temizle();
    if (bekle(I2C_SR1_BTF)) { I2C1->CR1 &= ~I2C_CR1_POS; return -1; }
    I2C1->CR1 |= I2C_CR1_STOP;
    uint8_t yuksek = (uint8_t)I2C1->DR;
    uint8_t dusuk  = (uint8_t)I2C1->DR;
    I2C1->CR1 &= ~I2C_CR1_POS;
    *deger = (uint16_t)((yuksek << 8) | dusuk);
    return 0;
}

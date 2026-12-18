/* =============================================================================
 *  donanim.c — Kartı hazırlar: saat, pinler, timerlar, UART
 *  (Register seviyesinde; HAL kütüphanesi kullanılmadı.)
 * ============================================================================= */
#include "donanim.h"

volatile int32_t z_indeks_sayisi = 0;

/* ---------------------------------------------------------------- 1) SAAT
 * Dahili 16 MHz osilatör -> PLL -> 100 MHz işlemci saati */
static void saat_ayarla(void)
{
    RCC->APB1ENR |= RCC_APB1ENR_PWREN;
    PWR->CR |= PWR_CR_VOS;
    FLASH->ACR = FLASH_ACR_ICEN | FLASH_ACR_DCEN | FLASH_ACR_PRFTEN | FLASH_ACR_LATENCY_3WS;

    RCC->PLLCFGR = (16u << RCC_PLLCFGR_PLLM_Pos) | (200u << RCC_PLLCFGR_PLLN_Pos) |
                   (0u << RCC_PLLCFGR_PLLP_Pos) | RCC_PLLCFGR_PLLSRC_HSI | (4u << RCC_PLLCFGR_PLLQ_Pos);
    RCC->CR |= RCC_CR_PLLON;
    while (!(RCC->CR & RCC_CR_PLLRDY)) {}

    RCC->CFGR = RCC_CFGR_PPRE1_DIV2 | RCC_CFGR_SW_PLL;      /* APB1 = 50 MHz */
    while ((RCC->CFGR & RCC_CFGR_SWS) != RCC_CFGR_SWS_PLL) {}
    SystemCoreClockUpdate();
}

/* ---------------------------------------------------------------- 2) PİNLER */
enum { GIRIS = 0, CIKIS = 1, ALTERNATIF = 2 };
enum { DIRENC_YOK = 0, PULL_UP = 1 };

static void pin_ayarla(GPIO_TypeDef *port, int pin, int mod, int direnc, int af)
{
    port->MODER   = (port->MODER & ~(3u << (pin * 2))) | ((uint32_t)mod << (pin * 2));
    port->PUPDR   = (port->PUPDR & ~(3u << (pin * 2))) | ((uint32_t)direnc << (pin * 2));
    port->OSPEEDR |= (2u << (pin * 2));
    volatile uint32_t *afr = &port->AFR[pin / 8];
    *afr = (*afr & ~(0xFu << ((pin % 8) * 4))) | ((uint32_t)af << ((pin % 8) * 4));
}

static void pinleri_ayarla(void)
{
    RCC->AHB1ENR |= RCC_AHB1ENR_GPIOAEN | RCC_AHB1ENR_GPIOBEN | RCC_AHB1ENR_GPIOCEN;
    (void)RCC->AHB1ENR;

    SURUCU_KAPAT();                                   /* açılışta motor serbest */
    STEP_PIN_0();
    pin_ayarla(GPIOA, 10, CIKIS, DIRENC_YOK, 0);      /* STEP  D2 */
    pin_ayarla(GPIOB, 5,  CIKIS, DIRENC_YOK, 0);      /* DIR   D4 */
    pin_ayarla(GPIOB, 4,  CIKIS, DIRENC_YOK, 0);      /* EN    D5 */

    pin_ayarla(GPIOA, 0, ALTERNATIF, PULL_UP, 2);     /* Enkoder A  A0 -> TIM5 */
    pin_ayarla(GPIOA, 1, ALTERNATIF, PULL_UP, 2);     /* Enkoder B  A1 -> TIM5 */
    pin_ayarla(GPIOA, 4, GIRIS, PULL_UP, 0);          /* Enkoder Z  A2         */

    pin_ayarla(GPIOA, 2, ALTERNATIF, PULL_UP, 7);     /* UART TX -> ST-LINK USB */
    pin_ayarla(GPIOA, 3, ALTERNATIF, PULL_UP, 7);     /* UART RX <- ST-LINK USB */

    pin_ayarla(GPIOA, 8, GIRIS, PULL_UP, 0);          /* Limit MIN  D7 */
    pin_ayarla(GPIOA, 9, GIRIS, PULL_UP, 0);          /* Limit MAX  D8 */
    pin_ayarla(GPIOC, 13, GIRIS, DIRENC_YOK, 0);      /* Mavi buton (kartta pull-up var) */

    pin_ayarla(GPIOA, 5, CIKIS, DIRENC_YOK, 0);       /* Yeşil LED LD2 */
}

void led_yak(int acik) { GPIOA->BSRR = acik ? (1u << 5) : (1u << 21); }

/* ---------------------------------------------------------------- 3) TİMERLAR */
static void enkoder_timer_ayarla(void)
{
    /* TIM5 "enkoder modu": A ve B sinyallerinin her kenarında donanım kendisi sayar (x4) */
    RCC->APB1ENR |= RCC_APB1ENR_TIM5EN;
    (void)RCC->APB1ENR;
    TIM5->SMCR  = 3u << TIM_SMCR_SMS_Pos;
    TIM5->CCMR1 = (1u << TIM_CCMR1_CC1S_Pos) | (1u << TIM_CCMR1_CC2S_Pos) |
                  (6u << TIM_CCMR1_IC1F_Pos) | (6u << TIM_CCMR1_IC2F_Pos);   /* parazit filtresi */
    TIM5->ARR   = 0xFFFFFFFFu;
    TIM5->CNT   = 0;
    TIM5->CR1   = TIM_CR1_CEN;

    /* Z darbesi: PA4 yükselen kenarda kesme */
    RCC->APB2ENR |= RCC_APB2ENR_SYSCFGEN;
    (void)RCC->APB2ENR;
    SYSCFG->EXTICR[1] &= ~SYSCFG_EXTICR2_EXTI4;
    EXTI->RTSR |= EXTI_RTSR_TR4;
    EXTI->IMR  |= EXTI_IMR_MR4;
    NVIC_SetPriority(EXTI4_IRQn, 1);
    NVIC_EnableIRQ(EXTI4_IRQn);
}

void EXTI4_IRQHandler(void)
{
    EXTI->PR = EXTI_PR_PR4;
    z_indeks_sayisi++;
}

static void periyodik_timer(TIM_TypeDef *tim, uint32_t frekans, IRQn_Type irq, int oncelik)
{
    tim->PSC  = 1;                                   /* 100 MHz / 2 = 50 MHz (TIM9 16 bit) */
    tim->ARR  = 50000000UL / frekans - 1u;
    tim->DIER = TIM_DIER_UIE;
    tim->EGR  = TIM_EGR_UG;
    tim->SR   = 0;
    NVIC_SetPriority(irq, oncelik);
    NVIC_EnableIRQ(irq);
    tim->CR1  = TIM_CR1_CEN;
}

/* ---------------------------------------------------------------- 4) UART */
#define TX_BOYUT 4096u
#define RX_BOYUT 512u
static volatile uint8_t  tx[TX_BOYUT], rx[RX_BOYUT];
static volatile uint32_t tx_bas, tx_son, rx_bas, rx_son;

static void uart_ayarla(void)
{
    RCC->APB1ENR |= RCC_APB1ENR_USART2EN;
    (void)RCC->APB1ENR;
    USART2->BRR = (50000000UL + UART_BAUD / 2) / UART_BAUD;
    USART2->CR1 = USART_CR1_TE | USART_CR1_RE | USART_CR1_RXNEIE | USART_CR1_UE;
    NVIC_SetPriority(USART2_IRQn, 3);
    NVIC_EnableIRQ(USART2_IRQn);
}

void USART2_IRQHandler(void)
{
    uint32_t sr = USART2->SR;
    if (sr & (USART_SR_RXNE | USART_SR_ORE)) {                 /* bayt geldi */
        uint8_t c = (uint8_t)USART2->DR;
        uint32_t n = (rx_bas + 1u) % RX_BOYUT;
        if (n != rx_son) { rx[rx_bas] = c; rx_bas = n; }
    }
    if ((USART2->CR1 & USART_CR1_TXEIE) && (sr & USART_SR_TXE)) {  /* sıradaki baytı gönder */
        if (tx_son != tx_bas) { USART2->DR = tx[tx_son]; tx_son = (tx_son + 1u) % TX_BOYUT; }
        else USART2->CR1 &= ~USART_CR1_TXEIE;
    }
}

int seri_bos_yer(void) { return (int)((tx_son + TX_BOYUT - tx_bas - 1u) % TX_BOYUT); }

void seri_yaz(const char *s)
{
    while (*s) {
        uint32_t n = (tx_bas + 1u) % TX_BOYUT;
        if (n == tx_son) break;                                 /* tampon dolu */
        tx[tx_bas] = (uint8_t)*s++;
        tx_bas = n;
    }
    USART2->CR1 |= USART_CR1_TXEIE;
}

int seri_satir_oku(char *tampon, int boyut)
{
    static char satir[128];
    static int uzunluk = 0;
    while (rx_son != rx_bas) {
        char c = (char)rx[rx_son];
        rx_son = (rx_son + 1u) % RX_BOYUT;
        if (c == '\r') continue;
        if (c == '\n') {
            int n = uzunluk < boyut - 1 ? uzunluk : boyut - 1;
            for (int i = 0; i < n; i++) tampon[i] = satir[i];
            tampon[n] = 0;
            uzunluk = 0;
            return n;
        }
        if (uzunluk < (int)sizeof(satir) - 1) satir[uzunluk++] = c;
    }
    return -1;
}

void kontrol_kilitle(void)  { NVIC_DisableIRQ(TIM1_BRK_TIM9_IRQn); __DSB(); __ISB(); }
void kontrol_kilit_ac(void) { NVIC_EnableIRQ(TIM1_BRK_TIM9_IRQn); }

/* ---------------------------------------------------------------- */
void donanim_baslat(void)
{
    saat_ayarla();
    pinleri_ayarla();
    uart_ayarla();
    enkoder_timer_ayarla();
    RCC->APB1ENR |= RCC_APB1ENR_TIM6EN;
    RCC->APB2ENR |= RCC_APB2ENR_TIM9EN;
    (void)RCC->APB2ENR;
    periyodik_timer(TIM6, STEP_TIK_HZ, TIM6_DAC_IRQn, 0);       /* step üreteci   (step_motor.c) */
    periyodik_timer(TIM9, KONTROL_HZ,  TIM1_BRK_TIM9_IRQn, 2);  /* kontrol döngüsü (kontrol.c)  */
}

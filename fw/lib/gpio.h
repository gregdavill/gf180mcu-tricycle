/* SPDX-FileCopyrightText: © 2026 XXX Authors
 * SPDX-License-Identifier: Apache-2.0 */

#ifndef GPIO_H
#define GPIO_H

#include "soc_map.h"

#define GPIO_OUT        0x00
#define GPIO_OUT_SET    0x04
#define GPIO_OUT_CLR    0x08
#define GPIO_OUT_TOG    0x0C
#define GPIO_DIR        0x10
#define GPIO_DIR_SET    0x14
#define GPIO_DIR_CLR    0x18
#define GPIO_DIR_TOG    0x1C
#define GPIO_PU         0x20
#define GPIO_PD         0x30
#define GPIO_IN         0x40
#define GPIO_SLEW       0x80
#define GPIO_SCHMIT     0x84
#define GPIO_ALT        0x88
#define GPIO_ALT_SET    0x8C
#define GPIO_ALT_CLR    0x90
#define GPIO_IRQ_PEND   0xA0
#define GPIO_IRQ_CFG0   0x100

#define GPIO_IRQ_OFF    0
#define GPIO_IRQ_HIGH   1
#define GPIO_IRQ_LOW    5
#define GPIO_IRQ_RISE   2
#define GPIO_IRQ_FALL   6
#define GPIO_IRQ_BOTH   3

#define GPIO_IRQ_CFG(line, mode)  (GPIO_IRQ_CFG0 + ((((line) << 3) | (mode)) << 2))

#define GPIOA_IRQ(line) (16 + (line))
#define GPIOB_IRQ(line) (20 + (line))

#endif

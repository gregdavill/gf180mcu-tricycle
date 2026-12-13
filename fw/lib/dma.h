/* SPDX-FileCopyrightText: © 2026 XXX Authors
 * SPDX-License-Identifier: Apache-2.0 */

#ifndef DMA_H
#define DMA_H

#include "soc_map.h"

#define DMA_CH(c)               (DMA_BASE + 0x20 * (c))

#define DMA_SRC                 0x00
#define DMA_DST                 0x04
#define DMA_COUNT               0x08
#define DMA_CTRL                0x0C
#define DMA_STATUS              0x10

#define DMA_CTRL_EN             0x001
#define DMA_CTRL_SINC           0x002
#define DMA_CTRL_DINC           0x004
#define DMA_CTRL_TRIG(t)        ((t) << 3)
#define DMA_CTRL_IE             0x040
#define DMA_CTRL_SIZE_WORD      0x000
#define DMA_CTRL_SIZE_BYTE      0x080
#define DMA_CTRL_SIZE_HALF      0x100
#define DMA_CTRL_SIZE_MASK      0x180

#define DMA_TRIG_NONE           0
#define DMA_TRIG_UART_RXV       1
#define DMA_TRIG_UART_TXE       2
#define DMA_TRIG_SPI_IDLE       3
#define DMA_TRIG_I2C_IDLE       4

#define DMA_STATUS_BUSY         0x01
#define DMA_STATUS_DONE         0x02
#define DMA_STATUS_ERR          0x04
#define DMA_STATUS_ERRW         0x08
#define DMA_STATUS_ALGN         0x10

#endif

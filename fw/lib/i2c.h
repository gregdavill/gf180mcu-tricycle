/* SPDX-FileCopyrightText: © 2026 XXX Authors
 * SPDX-License-Identifier: Apache-2.0 */

#ifndef I2C_H
#define I2C_H

#include "soc_map.h"

#define I2C_CMD                 0x00
#define I2C_STAT                0x04
#define I2C_CTRL                0x08
#define I2C_DIV                 0x0C

#define I2C_CMD_START           0x0100
#define I2C_CMD_WRITE           0x0200
#define I2C_CMD_READ            0x0400
#define I2C_CMD_STOP            0x0800
#define I2C_CMD_NACK            0x1000

#define I2C_STAT_BUSY           0x01
#define I2C_STAT_NACK           0x02
#define I2C_STAT_AL             0x04
#define I2C_STAT_DONE           0x08
#define I2C_STAT_HELD           0x10
#define I2C_STAT_TO             0x20
#define I2C_STAT_BBUSY          0x40

#define I2C_CTRL_IE             0x0001
#define I2C_CTRL_TOUT(n)        ((n) << 8)
#define I2C_CTRL_TOUT_MASK      0xFF00
#define I2C_CTRL_TOUT_RESET     0xA0

#endif

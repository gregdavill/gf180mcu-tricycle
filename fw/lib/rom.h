/* SPDX-FileCopyrightText: © 2026 XXX Authors
 * SPDX-License-Identifier: Apache-2.0 */

#ifndef ROM_H
#define ROM_H

#include "soc_map.h"

#define ROM_HEADER      (ROM_BASE + 0x7A0)
#define ROM_FLASH_DEV   (ROM_BASE + 0x78C)
#define ROM_MAGIC       0x4D4F5254u
#define ROM_VERSION     1

#define ROM_ETIMEOUT    (-1)
#define ROM_EARG        (-2)

#define ROM_FLASH_SEM   7

#ifndef __ASSEMBLER__
#include <stddef.h>
#include <stdint.h>

void rom_trap_m(void);

int __mulsi3(int a, int b);
int __divsi3(int a, int b);
unsigned __udivsi3(unsigned a, unsigned b);
int __modsi3(int a, int b);
unsigned __umodsi3(unsigned a, unsigned b);

void *memcpy(void *dst, const void *src, size_t n);
void *memset(void *dst, int c, size_t n);

#define ROM_FLASH_MODE  0x100u
uint32_t rom_flash_cmd(unsigned op, uint32_t addr, unsigned addr_bytes,
                       const void *tx, uint32_t tx_len, unsigned rx_len,
                       unsigned mode, unsigned cfg);

struct rom_flash_dev {
    uint8_t  wren;
    uint8_t  rdsr;
    uint8_t  busy_mask;
    uint8_t  busy_val;
    uint8_t  pp;
    uint8_t  page_log2;
    uint8_t  addr_bytes;
    uint8_t  rdid;
    uint8_t  erase_log2[3];
    uint8_t  erase_op[3];
    uint8_t  _pad[2];
    uint32_t poll_limit;
};

void rom_flash_init(void);
int rom_flash_read_id(const struct rom_flash_dev *d);
int rom_flash_read_status(const struct rom_flash_dev *d);
int rom_flash_wait_busy(const struct rom_flash_dev *d);
int rom_flash_erase(const struct rom_flash_dev *d, uint32_t addr, unsigned size_log2);
int rom_flash_program(const struct rom_flash_dev *d, uint32_t addr, const void *src, uint32_t len);
extern const struct rom_flash_dev rom_flash_default;

void rom_uart_init(unsigned div);
void rom_putc(int c);
int rom_getc(void);
int rom_getc_nb(void);
void rom_puts(const char *s);

#endif

#endif

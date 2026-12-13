# SPDX-License-Identifier: Apache-2.0
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
source $::env(SCRIPTS_DIR)/openroad/common/resizer.tcl
read_current_odb
source [file join [file dirname [info script]] tap_guard.tcl]

set_dont_touch_objects
source $::env(SCRIPTS_DIR)/openroad/common/set_rc.tcl

set taps [tricycle_offset_taps]
tricycle_pad_offset_taps $taps
source $::env(SCRIPTS_DIR)/openroad/common/dpl.tcl
unset_dont_touch_objects
source $::env(SCRIPTS_DIR)/openroad/common/grt.tcl
tricycle_count_abutting $taps

write_views

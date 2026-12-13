# SPDX-License-Identifier: Apache-2.0
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
read_current_odb
source [file join [file dirname [info script]] tap_guard.tcl]

set taps [tricycle_offset_taps]
tricycle_pad_offset_taps $taps
source $::env(SCRIPTS_DIR)/openroad/common/dpl.tcl
tricycle_count_abutting $taps

write_views
report_design_area_metrics

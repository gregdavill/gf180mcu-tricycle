# SPDX-License-Identifier: Apache-2.0
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
set ::env(CURRENT_ODB) $::env(_TRI_DETECT_ODB)
read_current_odb
source $::env(SCRIPTS_DIR)/openroad/common/set_rc.tcl
set_propagated_clock [all_clocks]

define_process_corner -ext_model_index 0 TRI_MAX
set_extraction_rules_file $::env(_TRI_RCX_RULESET)
if { $::env(_TRI_RCX_MERGE_VIA) } {
    extract_parasitics -lef_res
} else {
    extract_parasitics -lef_res -no_merge_via_res
}
set spef $::env(_TRI_DRV_OUT).spef
write_spef $spef
set scenes {}
foreach corner $::env(_TRI_MAX_CORNERS) {
    if { ![catch {read_spef -corner $corner $spef}] } {
        lappend scenes $corner
    }
}

if { [info exists ::env(MAX_TRANSITION_CONSTRAINT)] } {
    set_max_transition [expr {$::env(MAX_TRANSITION_CONSTRAINT) * (100.0 - $::env(_TRI_DRV_SLEW_MARGIN_PCT)) / 100.0}] [current_design]
}
set rpt $::env(_TRI_DRV_OUT).rpt
report_check_types -scenes $scenes -max_slew -max_capacitance -violators -no_line_splits > $rpt
set fh [open $rpt]
set text [read $fh]
close $fh
set block [ord::get_db_block]
set nets [dict create]
set pins 0
foreach line [split $text "\n"] {
    if { ![regexp {^(\S+)\s+\S+\s+\S+\s+\S+\s+\(VIOLATED\)} $line -> name] } continue
    incr pins
    set iterm [$block findITerm $name]
    if { $iterm eq "NULL" || $iterm eq "" } {
        set slash [string last "/" $name]
        if { $slash < 0 } continue
        set inst [$block findInst [string map {[ \\[ ] \\]} [string range $name 0 [expr {$slash - 1}]]]]
        if { $inst eq "NULL" || $inst eq "" } continue
        set iterm [$inst findITerm [string range $name [expr {$slash + 1}] end]]
        if { $iterm eq "NULL" || $iterm eq "" } continue
    }
    set net [$iterm getNet]
    if { $net eq "NULL" || $net eq "" } continue
    dict set nets [$net getName] 1
}
set fh [open $::env(_TRI_DRV_OUT).nets w]
puts $fh [join [dict keys $nets] "\n"]
close $fh
puts "\[INFO TRI-0003\] [file tail $::env(_TRI_DRV_OUT)]: $pins max slew/cap violations on [dict size $nets] nets at $scenes"

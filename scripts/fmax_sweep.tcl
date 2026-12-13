source $::env(FMAX_ENV)

set corner $::env(FMAX_CORNER)
define_corners $corner
foreach lib $::env(FMAX_LIBS) {
    read_liberty -corner $corner $lib
}
read_verilog $::env(FMAX_NETLIST)
link_design $::env(DESIGN_NAME)
read_spef -corner $corner $::env(FMAX_SPEF)

set_cmd_units -time ns -capacitance pF -current mA -voltage V -resistance kOhm -distance um

proc setup_slack_at {period} {
    set ::env(CLOCK_PERIOD) $period
    read_sdc $::env(SIGNOFF_SDC_FILE)
    if { [info exists ::env(FMAX_REG2REG)] && $::env(FMAX_REG2REG) } {
        set_false_path -from [all_inputs]
        set_false_path -to [all_outputs]
    }
    return [sta::worst_slack_cmd max]
}

set hi $::env(CLOCK_PERIOD)
set slack [setup_slack_at $hi]
puts [format "FMAX: slack %.3f ns at the configured period %.3f ns" $slack $hi]
if { $slack < 0 } {
    exit 1
}

set lo 1.0
while { [expr {$hi - $lo}] > 0.05 } {
    set mid [expr {($lo + $hi) / 2.0}]
    if { [setup_slack_at $mid] >= 0 } {
        set hi $mid
    } else {
        set lo $mid
    }
}

set slack [setup_slack_at $hi]
set mode [expr {[info exists ::env(FMAX_REG2REG)] && $::env(FMAX_REG2REG) ? "reg2reg" : "all"}]
puts [format "FMAX: %s corner %s min_period %.3f ns fmax %.1f MHz (slack %.3f)" \
    $mode $corner $hi [expr {1000.0 / $hi}] $slack]
report_checks -path_delay max -group_path_count 1 -format full_clock_expanded -digits 3

set srams [get_cells -hierarchical -filter "ref_name =~ R1W8T_Block_*" *]
if { [llength $srams] > 0 } {
    puts "FMAX: worst SRAM-launched path at the minimum period:"
    report_checks -path_delay max -from $srams -format full_clock_expanded -digits 3
}

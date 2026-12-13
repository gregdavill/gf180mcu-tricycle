current_design $::env(DESIGN_NAME)
set_units -time ns

set clock_port __VIRTUAL_CLK__
if { [info exists ::env(CLOCK_PORT)] } {
    set port_count [llength $::env(CLOCK_PORT)]

    if { $port_count == "0" } {
        puts "\[WARNING] No CLOCK_PORT found. A dummy clock will be used."
    } elseif { $port_count != "1" } {
        puts "\[WARNING] Multi-clock files are not currently supported by the base SDC file. Only the first clock will be constrained."
    }

    if { $port_count > "0" } {
        set ::clock_port [lindex $::env(CLOCK_PORT) 0]
    }
}

if { $::env(CLOCK_PORT) == $::env(CLOCK_NET) } {
    set port_args [get_ports $clock_port]
} else {
    set port_args [get_pins [lindex $::env(CLOCK_NET) 0]]
}

puts "\[INFO] Using clock $clock_port…"
create_clock {*}$port_args -name $clock_port -period $::env(CLOCK_PERIOD)

set input_delay_value [expr $::env(CLOCK_PERIOD) * $::env(IO_DELAY_CONSTRAINT) / 100]
set output_delay_value [expr $::env(CLOCK_PERIOD) * $::env(IO_DELAY_CONSTRAINT) / 100]
puts "\[INFO] Setting output delay to: $output_delay_value"
puts "\[INFO] Setting input delay to: $input_delay_value"

set_max_fanout $::env(MAX_FANOUT_CONSTRAINT) [current_design]
if { [info exists ::env(MAX_TRANSITION_CONSTRAINT)] } {
    set_max_transition $::env(MAX_TRANSITION_CONSTRAINT) [current_design]
}

set clocks [get_clocks $clock_port]

set qspi_bases {2 30}
set qspi_pad_ids {}
foreach base $qspi_bases {
    for {set k 0} {$k < 6} {incr k} { lappend qspi_pad_ids [expr {$base + $k}] }
}

set jtag_pad_ids {52 53}
set gpio_names {}
foreach port [get_ports {bidir_PAD[*]}] {
    set name [get_full_name $port]
    regexp {\[([0-9]+)\]} $name -> id
    if {[lsearch $qspi_pad_ids $id] < 0 && [lsearch $jtag_pad_ids $id] < 0} {
        lappend gpio_names $name
    }
}
set clk_core_inout_ports [get_ports $gpio_names]

set_input_delay -min $input_delay_value -clock $clocks $clk_core_inout_ports
set_input_delay -max $input_delay_value -clock $clocks $clk_core_inout_ports
set_output_delay -min $output_delay_value -clock $clocks $clk_core_inout_ports
set_output_delay -max $output_delay_value -clock $clocks $clk_core_inout_ports

set_false_path -fall_from $clocks -to $clk_core_inout_ports
set_false_path -from $clk_core_inout_ports -fall_to $clocks

set_false_path -through [get_pins *pad/IE]

set qspi_tsu 2.0  ;# data/CS setup to SCK rising (flash tDVCH, PSRAM tSP)
set qspi_th  2.0  ;# data/CS hold after SCK rising (tCHDX, tHD)
set qspi_tv  6.0  ;# output valid after SCK falling (tCLQV, tACLK)
set qspi_tho 1.5  ;# output hold after SCK falling (tCLQX, tKOH)
set qspi_rt_max 13.1
set qspi_rt_min 11.0
set qspi_rx_half [expr {int(round((($qspi_rt_max + $qspi_tv + $qspi_rt_min + $qspi_tho
    + $::env(CLOCK_PERIOD)) / 2.0 - 2.0) / ($::env(CLOCK_PERIOD) / 2.0)))}]

set qspi_clocks {}
foreach base $qspi_bases {
    set q [lsearch $qspi_bases $base]
    set sck_clk qspi${q}_sck
    lappend qspi_clocks $sck_clk
    create_generated_clock -name $sck_clk -source [get_pins clk_pad/Y] \
        -master_clock $clock_port -invert -divide_by 1 \
        [get_ports "bidir_PAD\[[expr {$base + 1}]\]"]
    set_false_path -from [get_ports "bidir_PAD\[[expr {$base + 1}]\]"]
    set cs [get_ports "bidir_PAD\[$base\]"]
    set io {}
    for {set k 2} {$k < 6} {incr k} { lappend io "bidir_PAD\[[expr {$base + $k}]\]" }
    set io [get_ports $io]

    set_output_delay -clock $sck_clk -max $qspi_tsu [concat $cs $io]
    set_output_delay -clock $sck_clk -min [expr {-$qspi_th}] [concat $cs $io]
    set_false_path -fall_from $clocks -to [concat $cs $io]
    set_multicycle_path -setup 2 -to $cs
    set_multicycle_path -hold 1 -to $cs
    set_false_path -hold -through [get_pins *pad/OE] -to [concat $cs $io]

    set_input_delay -clock $sck_clk -clock_fall -max $qspi_tv $io
    set_input_delay -clock $sck_clk -clock_fall -min $qspi_tho $io
    if {$qspi_rx_half % 2 == 0} {
        set_multicycle_path -setup [expr {$qspi_rx_half / 2}] -from $io -rise_to $clocks
        set_false_path -from $io -fall_to $clocks
    } else {
        set_multicycle_path -setup [expr {($qspi_rx_half + 1) / 2}] -from $io -fall_to $clocks
        set_false_path -from $io -rise_to $clocks
    }
}

set clk_core_input_ports [get_ports rst_n_PAD]

set_input_delay -min 0 -clock $clocks $clk_core_input_ports
set_input_delay -max $input_delay_value -clock $clocks $clk_core_input_ports

set jtag_tckc_period 100
create_clock [get_pins {bidir\[52\].pad/Y}] -name tckc -period $jtag_tckc_period
create_clock [get_pins {bidir\[53\].pad/Y}] -name tmsc_pad -period $jtag_tckc_period
set tmsc_sinks [all_registers -clock tmsc_pad -clock_pins]
delete_clock [get_clocks tmsc_pad]
create_clock $tmsc_sinks -name tmsc -period $jtag_tckc_period
set_clock_groups -asynchronous -group [get_clocks [concat $clock_port $qspi_clocks]] \
    -group [get_clocks tckc] -group [get_clocks tmsc]

set jtag_io_delay [expr $jtag_tckc_period * 0.2]
set_input_delay  $jtag_io_delay -clock tckc [get_ports {bidir_PAD[53]}]
set_output_delay $jtag_io_delay -clock tckc -clock_fall [get_ports {bidir_PAD[53]}]

set cap_load [expr $::env(OUTPUT_CAP_LOAD) / 1000.0]
puts "\[INFO] Setting load to: $cap_load"
set_load $cap_load [all_outputs]

puts "\[INFO] Setting clock uncertainty to: $::env(CLOCK_UNCERTAINTY_CONSTRAINT)"
set_clock_uncertainty $::env(CLOCK_UNCERTAINTY_CONSTRAINT) $clocks

puts "\[INFO] Setting clock transition to: $::env(CLOCK_TRANSITION_CONSTRAINT)"
set_clock_transition $::env(CLOCK_TRANSITION_CONSTRAINT) $clocks

puts "\[INFO] Setting timing derate to: $::env(TIME_DERATING_CONSTRAINT)%"
set_timing_derate -early [expr 1-[expr $::env(TIME_DERATING_CONSTRAINT) / 100]]
set_timing_derate -late [expr 1+[expr $::env(TIME_DERATING_CONSTRAINT) / 100]]

if { [info exists ::env(OPENLANE_SDC_IDEAL_CLOCKS)] && $::env(OPENLANE_SDC_IDEAL_CLOCKS) } {
    unset_propagated_clock [all_clocks]
    set_clock_latency -source 6.4 [get_clocks $qspi_clocks]
} else {
    set_propagated_clock [all_clocks]
}


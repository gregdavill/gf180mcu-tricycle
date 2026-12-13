# SPDX-License-Identifier: Apache-2.0
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
read_current_odb
set ::tri_dir [file dirname [info script]]
source [file join $::tri_dir tap_guard.tcl]
source $::env(SCRIPTS_DIR)/openroad/common/set_rc.tcl
set_propagated_clock [all_clocks]

set ::tri_block [ord::get_db_block]
set ::tri_buf_idx 0
set ::tri_new_nets {}

proc tri_detect {tag odb} {
    set out $::env(STEP_DIR)/$tag
    set ::env(_TRI_DETECT_ODB) $odb
    set ::env(_TRI_DRV_OUT) $out
    exec openroad -exit -no_splash -threads max \
        [file join $::tri_dir drv_detect.tcl] >@ stdout 2>@ stderr
    set nets {}
    set fh [open $out.nets]
    foreach name [split [read $fh] "\n"] {
        if { $name eq "" } continue
        set net [$::tri_block findNet $name]
        if { $net ne "NULL" } { lappend nets $net }
    }
    close $fh
    return $nets
}

proc tri_driver {net} {
    foreach it [$net getITerms] {
        if { [$it isOutputSignal] } { return $it }
    }
    return ""
}

proc tri_buffer_net {net} {
    if { [$net getSigType] ne "SIGNAL" || [$net isSpecial] || [$net isDoNotTouch] } { return "" }
    if { [llength [$net getBTerms]] } { return "" }
    set drv [tri_driver $net]
    if { $drv eq "" } { return "" }
    if { [[$drv getInst] isDoNotTouch] } { return "" }
    set loads {}
    foreach it [$net getITerms] {
        if { $it ne $drv } { lappend loads $it }
    }
    if { ![llength $loads] } { return "" }
    if { [llength $loads] == 1 && [string match "tri_drv_buf_*" [[[lindex $loads 0] getInst] getName]] } { return "" }
    lassign [$drv getAvgXY] ok x y
    if { !$ok } {
        lassign [[[$drv getInst] getBBox] getBox] x y
    }
    set name [$net getName]
    set master [[ord::get_db] findMaster $::env(_TRI_DRV_BUFFER)]
    set in_term ""
    set out_term ""
    foreach mt [$master getMTerms] {
        if { [$mt getSigType] ne "SIGNAL" } continue
        if { [$mt getIoType] eq "INPUT" } { set in_term [$mt getName] }
        if { [$mt getIoType] eq "OUTPUT" } { set out_term [$mt getName] }
    }
    while { [$::tri_block findInst "tri_drv_buf_$::tri_buf_idx"] ne "NULL" } { incr ::tri_buf_idx }
    set bname "tri_drv_buf_$::tri_buf_idx"
    incr ::tri_buf_idx
    set buf [odb::dbInst_create $::tri_block $master $bname]
    set out_net [odb::dbNet_create $::tri_block "${bname}_out"]
    $out_net setSigType SIGNAL
    foreach it [$net getITerms] {
        if { $it eq $drv } continue
        $it disconnect
        $it connect $out_net
    }
    [$buf findITerm $in_term] connect $net
    [$buf findITerm $out_term] connect $out_net
    $buf setLocation $x $y
    $buf setPlacementStatus PLACED
    lappend ::tri_new_nets $out_net
    return $name
}

proc tri_placements {} {
    set pos [dict create]
    foreach inst [$::tri_block getInsts] {
        dict set pos [$inst getName] [list {*}[$inst getLocation] [$inst getOrient]]
    }
    return $pos
}

proc tri_rip_nets {nets} {
    set n 0
    foreach net $nets {
        if { [$net isSpecial] } continue
        set wire [$net getWire]
        if { $wire ne "NULL" && $wire ne "" } {
            odb::dbWire_destroy $wire
            incr n
        }
    }
    return $n
}

proc tri_route {pass} {
    set directory "$::env(STEP_DIR)/drt-eco-$pass"
    file mkdir $directory
    log_cmd detailed_route -droute_end_iter $::env(DRT_OPT_ITERS) -or_seed 42 -verbose 1 \
        -output_drc $directory/$::env(DESIGN_NAME).drc
    foreach drc_file [glob -nocomplain $directory/*.drc] {
        file copy -force $drc_file $::env(STEP_DIR)/[file tail $drc_file]
    }
}

source $::env(SCRIPTS_DIR)/openroad/common/set_routing_layers.tcl
source $::env(SCRIPTS_DIR)/openroad/common/set_layer_adjustments.tcl
set_macro_extension $::env(GRT_MACRO_EXTENSION)

set taps [tricycle_offset_taps]
set nets [tri_detect pass0 $::env(CURRENT_ODB)]

for {set pass 1} {$pass <= $::env(_TRI_DRV_PASSES) && [llength $nets]} {incr pass} {
    log_cmd global_route -start_incremental
    set before [tri_placements]
    set buffered {}
    foreach net $nets {
        set name [tri_buffer_net $net]
        if { $name ne "" } { lappend buffered $name }
    }
    puts "\[INFO TRI-0005\] pass $pass: buffered [llength $buffered] of [llength $nets] nets with $::env(_TRI_DRV_BUFFER)"
    if { ![llength $buffered] } {
        log_cmd global_route -end_incremental
        break
    }

    global_connect
    set probe [$::tri_block findInst "tri_drv_buf_[expr {$::tri_buf_idx - 1}]"]
    set pg {}
    foreach it [$probe getITerms] {
        if { [[$it getMTerm] getSigType] in {POWER GROUND} } {
            set pn [$it getNet]
            lappend pg [[$it getMTerm] getName]=[expr {$pn eq "NULL" ? "open" : [$pn getName]}]
        }
    }
    puts "\[INFO TRI-0008\] [$probe getName] power pins: $pg"

    tricycle_pad_offset_taps $taps
    log_cmd detailed_placement -incremental -use_diamond_legalizer \
        -max_displacement [subst { $::env(PL_MAX_DISPLACEMENT_X) $::env(PL_MAX_DISPLACEMENT_Y) }]
    check_placement -verbose
    tricycle_count_abutting $taps

    set touched [dict create]
    foreach net $::tri_new_nets { dict set touched [$net getName] $net }
    set ::tri_new_nets {}
    foreach name $buffered {
        set net [$::tri_block findNet $name]
        if { $net ne "NULL" } { dict set touched $name $net }
    }
    set moved 0
    set restored 0
    foreach inst [$::tri_block getInsts] {
        set iname [$inst getName]
        if { [dict exists $before $iname] } {
            lassign [dict get $before $iname] x0 y0 o0
            if { [list $x0 $y0] eq [$inst getLocation] } {
                if { $o0 ne [$inst getOrient] } {
                    $inst setOrient $o0
                    incr restored
                }
                continue
            }
        }
        incr moved
        foreach it [$inst getITerms] {
            set net [$it getNet]
            if { $net ne "NULL" && $net ne "" && ![$net isSpecial] } {
                dict set touched [$net getName] $net
            }
        }
    }
    set ripped [tri_rip_nets [dict values $touched]]
    puts "\[INFO TRI-0006\] pass $pass: $moved instances new or moved, $restored orientations restored, $ripped nets ripped up for re-routing"

    log_cmd global_route -end_incremental
    tri_route $pass

    write_db $::env(STEP_DIR)/pass$pass.odb
    set nets [tri_detect pass$pass $::env(STEP_DIR)/pass$pass.odb]
}

write_views

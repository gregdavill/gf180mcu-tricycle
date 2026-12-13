# SPDX-License-Identifier: Apache-2.0
proc tricycle_offset_taps {} {
    set block [ord::get_db_block]
    set row [lindex [$block getRows] 0]
    set site_w [[$row getSite] getWidth]
    set row_h [[$row getSite] getHeight]
    set by_y [dict create]
    foreach inst [$block getInsts] {
        if {![string match "*__tap_*" [[$inst getMaster] getName]]} continue
        set bb [$inst getBBox]
        dict lappend by_y [$bb yMin] [$bb xMin] $inst
    }
    set found [dict create]
    foreach y [dict keys $by_y] {
        set ny [expr {$y + $row_h}]
        if {![dict exists $by_y $ny]} continue
        set upper [dict create]
        foreach {x inst} [dict get $by_y $ny] { dict set upper $x $inst }
        foreach {x inst} [dict get $by_y $y] {
            foreach ux [list [expr {$x + $site_w}] [expr {$x - $site_w}]] {
                if {[dict exists $upper $ux]} {
                    set other [dict get $upper $ux]
                    dict set found [$inst getName] $inst
                    dict set found [$other getName] $other
                }
            }
        }
    }
    return [dict values $found]
}

proc tricycle_pad_offset_taps {taps} {
    set names {}
    foreach t $taps { lappend names [$t getName] }
    if {[llength $names]} {
        set_placement_padding -instances [get_cells $names] -left 1 -right 1
    }
    puts "\[INFO TRI-0001\] [llength $names] tap cells sit one site off a tap in the next row; padded one site each side"
}

proc tricycle_count_abutting {taps} {
    set edges [dict create]
    foreach t $taps {
        set bb [$t getBBox]
        dict set edges "[$bb xMin],[$bb yMin]" 1
        dict set edges "[$bb xMax],[$bb yMin]" 1
    }
    set n 0
    foreach inst [[ord::get_db_block] getInsts] {
        set master [$inst getMaster]
        if {[$master getType] ne "CORE"} continue
        if {[string match "*__tap_*" [$master getName]] || [string match "*__fill*" [$master getName]]} continue
        set bb [$inst getBBox]
        if {[dict exists $edges "[$bb xMax],[$bb yMin]"] || [dict exists $edges "[$bb xMin],[$bb yMin]"]} {
            incr n
        }
    }
    puts "\[INFO TRI-0002\] logic cells abutting an offset tap: $n"
    return $n
}

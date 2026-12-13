rename place_io_fill _openroad_place_io_fill

proc place_io_fill {args} {
    set row_name ""
    set masters {}
    for {set i 0} {$i < [llength $args]} {incr i} {
        set a [lindex $args $i]
        if {$a eq "-row"} {
            incr i
            set row_name [lindex $args $i]
        } else {
            lappend masters $a
        }
    }

    set block [ord::get_db_block]
    set db [ord::get_db]
    set dbus [$block getDbUnitsPerMicron]

    set row ""
    foreach r [$block getRows] {
        if {[$r getName] eq $row_name} {
            set row $r
        }
    }
    if {$row eq ""} {
        utl::error PAD 9001 "place_io_fill: no row $row_name."
    }
    set horizontal [expr {[$row getDirection] eq "HORIZONTAL"}]
    set rb [$row getBBox]
    if {$horizontal} {
        set row_lo [$rb xMin]
        set row_hi [$rb xMax]
    } else {
        set row_lo [$rb yMin]
        set row_hi [$rb yMax]
    }

    set fillers {}
    foreach name $masters {
        set m [$db findMaster $name]
        if {$m eq "NULL"} {
            continue
        }
        lappend fillers [list $name [$m getWidth]]
    }
    set fillers [lsort -integer -decreasing -index 1 $fillers]

    set spans {}
    foreach inst [$block getInsts] {
        if {![$inst isFixed] || [[$inst getMaster] isCover]} {
            continue
        }
        set b [$inst getBBox]
        if {[$b xMax] <= [$rb xMin] || [$b xMin] >= [$rb xMax] ||
            [$b yMax] <= [$rb yMin] || [$b yMin] >= [$rb yMax]} {
            continue
        }
        if {$horizontal} {
            lappend spans [list [$b xMin] [$b xMax]]
        } else {
            lappend spans [list [$b yMin] [$b yMax]]
        }
    }
    set spans [lsort -integer -index 0 $spans]
    lappend spans [list $row_hi $row_hi]

    set n 0
    set cur $row_lo
    foreach s $spans {
        lassign $s lo hi
        if {$lo > $cur} {
            set pos $cur
            foreach f $fillers {
                lassign $f name w
                while {$pos + $w <= $lo} {
                    place_pad -row $row_name -location [expr {double($pos) / $dbus}] \
                        -master $name "IO_FILL_${row_name}_$n"
                    incr n
                    incr pos $w
                }
            }
            if {$pos != $lo} {
                utl::error PAD 9002 "place_io_fill: gap in $row_name at [expr {double($pos) / $dbus}] um."
            }
        }
        if {$hi > $cur} {
            set cur $hi
        }
    }
    puts "\[INFO\] $row_name: $n filler cells."
}

source $::env(SCRIPTS_DIR)/openroad/common/pad_cfg.tcl

set rom_grids {
    ROM_512x8 262.44 {
        GND 10.00 65.00 50.00 4
        PWR 10.00 90.00 50.00 4
    }
    ROM_2048x8 287.56 {
        GND 10.00 95.00 50.00 4
        PWR 10.00 120.00 50.00 4
    }
}

foreach {cell w straps} $rom_grids {
    if {[[ord::get_db] findMaster $cell] eq "NULL"} {
        continue
    }
    foreach {grid orients mirror} [list \
        ${cell}     {R0 MX}   0 \
        ${cell}_mir {R180 MY} 1 \
    ] {
        define_pdn_grid \
            -macro \
            -cells $cell \
            -orient $orients \
            -name $grid \
            -starts_with GROUND \
            -halo "$::env(PDN_HORIZONTAL_HALO) $::env(PDN_VERTICAL_HALO)"

        foreach {net width offset pitch count} $straps {
            if {$mirror} {
                set offset [expr {$w - $offset - ($count - 1) * $pitch}]
            }
            add_pdn_stripe \
                -grid $grid \
                -layer Metal4 \
                -nets [expr {$net eq "GND" ? $::env(GND_NET) : $::env(VDD_NET)}] \
                -width $width \
                -offset $offset \
                -pitch $pitch \
                -number_of_straps $count
        }

        add_pdn_connect \
            -grid $grid \
            -layers "Metal4 Metal3"

        add_pdn_connect \
            -grid $grid \
            -layers "$::env(PDN_VERTICAL_LAYER) $::env(PDN_HORIZONTAL_LAYER)"
    }

    define_pdn_grid \
        -macro \
        -cells $cell \
        -orient {R90 R270 MXR90 MYR90} \
        -name ${cell}_rot \
        -starts_with GROUND \
        -halo "$::env(PDN_HORIZONTAL_HALO) $::env(PDN_VERTICAL_HALO)"

    add_pdn_connect \
        -grid ${cell}_rot \
        -layers "$::env(PDN_HORIZONTAL_LAYER) Metal3"
}

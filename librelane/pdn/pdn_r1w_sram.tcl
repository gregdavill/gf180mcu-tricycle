set r1w_512x8_w 274.64
set r1w_512x8_straps {
    GND 20.00 60.48 50.24 4
    PWR 20.00 85.60 50.24 3
    PWR 14.00 38.00 100.00 1
    PWR 13.00 233.00 100.00 1
}

foreach {grid orients mirror} {
    sram_r1w     {R0 MX}   0
    sram_r1w_mir {R180 MY} 1
} {
    define_pdn_grid \
        -macro \
        -cells R1W8T_Block_512x8 \
        -orient $orients \
        -name $grid \
        -starts_with GROUND \
        -halo "$::env(PDN_HORIZONTAL_HALO) $::env(PDN_VERTICAL_HALO)"

    foreach {net width offset pitch count} $r1w_512x8_straps {
        if {$mirror} {
            set offset [expr {$r1w_512x8_w - $offset - ($count - 1) * $pitch}]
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
    -cells R1W8T_Block_512x8 \
    -orient {R90 R270 MXR90 MYR90} \
    -name sram_r1w_rot \
    -starts_with GROUND \
    -halo "$::env(PDN_HORIZONTAL_HALO) $::env(PDN_VERTICAL_HALO)"

add_pdn_connect \
    -grid sram_r1w_rot \
    -layers "$::env(PDN_HORIZONTAL_LAYER) Metal3"

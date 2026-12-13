set r1w_128x32_m2_w 494.44
set r1w_128x32_m2_straps {
    GND 7.00 53.24 25.12 16
    PWR 7.00 65.80 25.12 15
    PWR 6.80 41.00 100.00 1
    PWR 18.70 448.25 100.00 1
}

foreach {grid orients mirror} {
    sram_r1w_128x32_m2     {R0 MX}   0
    sram_r1w_128x32_m2_mir {R180 MY} 1
} {
    define_pdn_grid \
        -macro \
        -cells R1W8T_Block_128x32_m2 \
        -orient $orients \
        -name $grid \
        -starts_with GROUND \
        -halo "$::env(PDN_HORIZONTAL_HALO) $::env(PDN_VERTICAL_HALO)"

    foreach {net width offset pitch count} $r1w_128x32_m2_straps {
        if {$mirror} {
            set offset [expr {$r1w_128x32_m2_w - $offset - ($count - 1) * $pitch}]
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
    -cells R1W8T_Block_128x32_m2 \
    -orient {R90 R270 MXR90 MYR90} \
    -name sram_r1w_128x32_m2_rot \
    -starts_with GROUND \
    -halo "$::env(PDN_HORIZONTAL_HALO) $::env(PDN_VERTICAL_HALO)"

add_pdn_connect \
    -grid sram_r1w_128x32_m2_rot \
    -layers "$::env(PDN_HORIZONTAL_LAYER) Metal3"

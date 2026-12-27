# The SDC time unit is nanoseconds.
# Change these four variables to tune the primary timing constraints.
set period            0.500
set uncertainty_ratio 0.05
set delay_min_ratio   0.03
set delay_max_ratio   0.03

set uncertainty [expr {$period * $uncertainty_ratio}]
set delay_min   [expr {$period * $delay_min_ratio}]
set delay_max   [expr {$period * $delay_max_ratio}]

# Clock frequency in GHz is 1 / period_ns.
create_clock -name core_clk -period $period [get_ports clk]

# Clock jitter/skew.
set_clock_uncertainty -setup $uncertainty [get_clocks core_clk]
set_clock_uncertainty -hold  $uncertainty [get_clocks core_clk]

# External input/output delay, including
# the SRAM control/address/write-data inputs and SRAM read-data outputs.
set data_inputs [lmap port [all_inputs] {
    if {[get_name $port] in {clk rst_n}} {continue}
    set port
}]
set_input_delay  -clock core_clk -min $delay_min $data_inputs
set_input_delay  -clock core_clk -max $delay_max $data_inputs
set_output_delay -clock core_clk -min $delay_min [all_outputs]
set_output_delay -clock core_clk -max $delay_max [all_outputs]

# Reset is asynchronous and is not part of the synchronous data interface.
set_false_path -from [get_ports rst_n]

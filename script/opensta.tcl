# The run script prepends path_limit and places this file beside the netlist.
set run [file dirname [file normalize [info script]]]
set rpt [file join $run rpt]
set macros [file normalize [file join $run ../../techlib/asap7/macro/lib]]

# Keep the standard cell library first. The SDC uses ns, the reports use ps.
read_liberty [file join $run asap7_tt_merged.lib]
foreach lib [lsort [glob [file join $macros srambank_*.lib]]] {
    read_liberty $lib
}
read_verilog [file join $run output top_design_netlist.v]
link_design top_design
set_cmd_units -time ns -capacitance fF
read_sdc [file join $run top_design.sdc]

# Apply the same VT-specific driver and fF load used for mapping.
set file [open [file join $run abc.constr] r]
set electrical [read $file]
close $file
if {![regexp -line {^set_driving_cell[ \t]+(\S+)} $electrical -> driver] ||
    ![regexp -line {^set_load[ \t]+(\S+)} $electrical -> load]} {
    error "Missing driver or load in abc.constr"
}
set_driving_cell -lib_cell $driver $data_inputs
set_load $load [all_outputs]
set_cmd_units -time ps
check_setup -verbose > [file join $rpt top_design_check_setup.rpt]

# One worst check per constrained endpoint, independent of the detail limit.
proc write_endpoints {mode filename} {
    set paths [find_timing_paths -path_delay $mode -sort_by_slack \
        -group_path_count [sta::endpoint_count] -endpoint_path_count 1]
    if {![llength $paths]} {error "No constrained $mode paths"}
    set out [open $filename w]
    puts $out "Slack (ps)\tArrival (ps)\tStartpoint\tEndpoint"
    set seen [dict create]
    foreach path $paths {
        set endpoint [get_full_name [get_property $path endpoint]]
        if {[dict exists $seen $endpoint]} {continue}
        dict set seen $endpoint 1
        set start [get_full_name [get_property $path startpoint]]
        set arrival [format %.6f [sta::time_sta_ui [$path data_arrival_time]]]
        puts $out [join [list [get_property $path slack] $arrival $start $endpoint] "\t"]
    }
    close $out
}

set metrics [file join $rpt top_design_slacks.rpt]
set out [open $metrics w]
puts $out "path_limit $path_limit"
puts $out "period_ps [get_property [get_clocks core_clk] period]"
puts $out "driver $driver"
puts $out "load_ff $load"
close $out
foreach {mode prefix} {max top_design min top_design_hold} {
    report_wns -$mode -digits 6 >> $metrics
    report_tns -$mode -digits 6 >> $metrics
    report_worst_slack -$mode -digits 6 >> $metrics
    write_endpoints $mode [file join $rpt $prefix]_endpoints.rpt
    # JSON exposes arc types for logic depth without parsing formatted pin names.
    report_checks -path_delay $mode -sort_by_slack -fields {arc_type} \
        -format json > [file join $run worst_$mode.json]
    # With non-unate gates, pin filtering alone can repeat entire traces.
    report_checks -path_delay $mode -group_path_count $path_limit \
        -endpoint_path_count $path_limit -fields {input_pins} \
        -unique_paths_to_endpoint -unique_edges_to_endpoint \
        -sort_by_slack -digits 6 -format full > [file join $rpt $prefix]_timing.rpt
}
puts "OpenSTA completed. Timing reports use ps."

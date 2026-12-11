# Traceable dilutions and reporter concentration

For stock concentration C and dilution factor f, the resulting concentration is C/f.
For a requested preparation V, stock volume is V/f and water is V minus stock. A
water-only blank uses factor zero, zero stock and all water. State concentrations
with units and preserve each synthesized sample's identity throughout the layout.

Sources may be configured rack material names, heater:<tube>, a synthesis sample ID,
or plate:<well>. A plate-source dilution must appear after its source's preparation.
Account for source withdrawals by both later dilutions and all printing layers;
remaining liquid must cover the configured dead-volume reserve.

When a direct dilution would require less than the minimum transfer, use an explicitly
prepared intermediate of known concentration. Do not silently round the volume or
change the requested concentration. Check that intermediate preparation fits the well
and supplies both downstream withdrawals and its own printing jobs.

# Protocol Verification

**Name:** protocol-verification

## Purpose and Applicability
Perform a systematic pre-execution and post-simulation audit of every experimental plan to catch arithmetic, allocation, sequencing, or feasibility defects before finishing.

## Verification Checklist
1. **Request completeness:**
   - Confirm every requested reaction condition, dilution factor, control, replicate, droplet volume, layer count, drying pause, temperature, and heating/cooling duration is present.
   - Confirm unrequested stages remain disabled.
2. **Mathematical & physical conservation:**
   - For every synthesis tube: verify $\sum_i V_i = V_{\text{total}}$, check addition order, and verify $\text{dead\_volume\_ul} \le V_{\text{total}} \le \text{capacity\_ul}$.
   - For every dilution well: verify $V_{\text{stock}} + V_{\text{water}} = V_{\text{total}}$ and $V_{\text{stock}} = V_{\text{total}}/F$ (or $V_{\text{stock}} = 0$ for blanks).
   - For every synthesized tube drawn downstream: verify $V_{\text{total}} - V_{\text{draw}} \ge \text{dead\_volume\_ul}$.
3. **Tool-backed validation and simulation:**
   - Submit the complete plan via `set_experiment_plan`.
   - Run `validate_current_configuration` and resolve any reported errors using the returned diagnostics.
   - Run `generate_protocol` and `simulate_protocol`; verify simulation passed cleanly before claiming completion.
   - Persist the completed run via `save_completed_experiment` when memory tools are available.
4. **Truthful reporting:**
   - Never claim physical robot execution (all runs are simulation-only).
   - If a tool, skill, or memory capability is unavailable, report that limitation accurately rather than fabricating outputs.

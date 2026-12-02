# Dilution Planning

**Name:** dilution-planning

## Purpose and Applicability
Organize independent dilution series, multi-stock preparations, undiluted references, and solvent-blank controls in preparation plates.

## Calculation Rules
1. **Independent dilution equations:** For a dilution factor $F \ge 1$ prepared directly from a stock solution and diluent to a target total volume $V_{\text{total}}$:
   $$V_{\text{stock}} = \frac{V_{\text{total}}}{F}, \qquad V_{\text{diluent}} = V_{\text{total}} - V_{\text{stock}}$$
   - Every sample is drawn directly from its declared stock source (a vial-rack reagent or a synthesized heater tube) and diluent — never serially from another plate well unless explicitly requested.
2. **Special control cases:**
   - **Undiluted stock control ($F = 1$):** $V_{\text{stock}} = V_{\text{total}}$, $V_{\text{diluent}} = 0$.
   - **Solvent-only negative control (blank, $F = 0$):** $V_{\text{stock}} = 0$, $V_{\text{diluent}} = V_{\text{total}}$.
3. **Multi-stock organization:**
   - A single experiment may prepare independent dilutions from multiple distinct stocks (for example, nanoparticle stock, dye stock, and individual synthesized reaction tubes) in separate wells of the same plate.
   - Explicitly declare the stock source for every prepared sample so there is no ambiguity about which liquid enters which well.
4. **Validation checks:**
   - Check $V_{\text{stock}} + V_{\text{diluent}} = V_{\text{total}}$ within rounding tolerance (`0.01 µL`).
   - Confirm $V_{\text{total}} \le \text{max\_well\_fill\_ul}$ and that every non-zero transfer volume is at or above the pipette's minimum volume.
   - Use `calculate_dilution_volumes` when helpful to cross-check arithmetic and split-transfer counts.

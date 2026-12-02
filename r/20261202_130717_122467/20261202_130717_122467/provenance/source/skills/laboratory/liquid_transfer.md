# Liquid transfer

**Name:** liquid-transfer

## Purpose and applicability
Translate requested liquid volumes into safe automated transfers across workflows; the deterministic repository implementation owns splitting and numerical rounding.

## Required information
Read pipette minimum/maximum volumes, aspiration air gap, source/destination capacities, heights and handling settings from the supplied instrument configuration and tool output. Never embed a particular pipette limit in a reusable scientific recipe.

## Scientific principles
Usable liquid capacity per aspiration is pipette capacity minus the configured air gap. Split transfers must preserve the requested total within the documented implementation tolerance; every nonzero trip must satisfy the configured minimum and maximum.

## Procedural guidance
Use calculate_dilution_volumes and the existing compiler to obtain transfer splits. Inspect theoretical totals, implemented totals, minimum-transfer tails and capacity checks. Retain the repository's rounding and tail-rebalancing convention rather than implementing a second splitting algorithm in prose or generated code. Preserve lab-owned flow rates, aspiration/dispense heights, mixing, tip policy and air gaps.

## Relevant tools and dependencies
calculate_dilution_volumes; validate_current_configuration; generate_protocol. Used by independent-dilution and paper-printing; independently reusable.

## Constraints and error handling
Compiler acceptance establishes operational compatibility, not agreement with the scientific request. A volume below the minimum or an invalid split must be reported or corrected through supported deterministic settings without silently changing the requested experiment. Do not bypass validation or alter hardware limits.

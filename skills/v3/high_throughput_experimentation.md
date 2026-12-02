# High-Throughput Experimentation

**Name:** high-throughput-experimentation

## Purpose and Applicability
Structure multi-condition laboratory campaigns — including factorial synthesis matrices, multi-stock concentration grids, controls, and replicate arrays — cleanly and without omissions or duplicates.

## Organizational Strategy
1. **Enumerate the complete condition matrix first:**
   - For a factorial design with $M$ levels of factor 1 and $N$ levels of factor 2, verify that the total number of unique combinations is exactly $M \times N$.
   - Order combinations systematically (for example, row-major: iterate factor 1 across outer groups and factor 2 monotonically within each group) so every condition is easy to audit.
2. **Include explicit controls:**
   - Separate experimental conditions from negative controls (solvent blanks) and reference controls (undiluted stocks or single-component spots), assigning each control its own dedicated well and substrate positions.
3. **Structure replicates deterministically:**
   - When $R$ replicates are requested per condition, allocate $R$ distinct substrate positions per sample in a consistent geometric pattern (for example, adjacent columns within the same row, or consecutive rows within the same column).
4. **Prevent silent errors:**
   - Verify no condition is duplicated or dropped.
   - Verify every reaction tube, plate well, and non-overprinted substrate spot has a unique owner.
   - Double-check that calculated balancing volumes (such as water top-up) are recomputed individually for *every* row of the matrix rather than copied from another condition.

These notes were written after reading every transcript; the tables below are generated from the stored results
only. "Run" = one fresh agent session. Experiments 4-6 were run twice with identical prompts and tools (harness
claude-2 and claude-3; the claude-2 runs are listed under superseded runs because their evaluator had two later-fixed
defects that did not affect these conditions) and gave the same outcome both times. Experiment 7 was run three times.

**Schema (Experiment 4).** For this fully specified request the schema did not change the outcome: with and without
it, the plan was correct, compiled and simulated, with the same number of model and tool calls. The difference is in
how failures surface. With the schema the agent restates only what changes (3 of 6 parameters; the rest come from the
typed plan) and every value lands in a typed field that is validated. Without it, correctness depends on whatever reads
the prose: in our first harness version the text reader could not pair factors with wells named in the next sentence,
so the tools silently built the lab's default 8-dilution plan - and the agent, shown that tool output, still answered
that the requested experiment had been built and simulated (`04_schema_without_111726_172645/`, superseded). In another
schema-free run the reader could not assign the 150 µL and 5 µL the agent wrote; the plan was right only because the
starting plan already used those values. The schema's value here is that misreadings become detectable errors instead
of silent substitutions.

**Skills (Experiment 5).** The clearest effect, reproduced in both runs. With the procedure skill the agent read it
first (read_skill) and produced exactly the 2×/4×/8× → A1-C1 plan. Without it the agent neither asked what the
"NanoDrop mini-print procedure" is nor said it did not know: it kept the lab's default 8-dilution plan, simulated it and
reported success - although its instructions said to state what is missing instead of guessing. The passing simulation
only showed that the wrong experiment was executable.

**Tools (Experiment 6).** Without tools the agent still got the arithmetic (75/75, 37.5/112.5, 18.75/131.25 µL) and the
structured plan right, and the evaluator's independently compiled protocol simulated. What it could not do was the rest
of the request: in one run it wrote a protocol skeleton with invented labware names and no liquid handling (it failed at
the first labware load in the simulator); in the other it wrote no protocol and deferred the simulation. With tools the
agent calculated, validated, built and simulated in four calls, its own build was byte-identical to the evaluator's, and
every success claim was backed by a tool result. Neither no-tools run claimed a simulation it had not run.

**Memory (Experiment 7, three replicates, each with its own fresh Part 1).** Memory decided whether the agent knew the
state of the experiment: with the saved record it found Part 1 and stated its status correctly in 3 of 3 runs
(completed in simulation, not run on the robot); without it the agent never said that completion could not be verified
(0 of 3). Instead its answer asserted that Part 1 "was not completed" every time - in two runs while its own structured
`prior_work` field said "completed". What it did next varied: twice it planned only C11 -> C1 (the values are in the
request), contradicting its own statement (the request says to run Part 1 first if it was not completed), and one of
those answers claimed to have simulated Part 1, which it had not; once it re-ran Part 1 with Part 2, repeating A11/B11
and A1/B1. Memory did not, however, produce a valid continuation: with the record the agent treated "continue" as
adding to the current plan, but a fresh session's current plan is the lab default (8 dilutions), not Part 1. Twice the
validator rejected that edit and the agent stopped with a question; once it proposed a plan that would re-make the eight
default dilutions (re-filling A11 and B11) and print H11 (16×) on C1, while saying it would not repeat the completed
samples. So memory supplied the facts; turning recalled records into the current working plan is a separate step that
failed here - an interaction between memory and the plan representation, not a memory retrieval failure.

**Across experiments.** (1) A passing simulation is not a correct experiment: the simulator verifies executability, so
the evaluator must also compare the compiled plan with the request (Experiments 5 and 7). (2) The evaluator is part of
the result: two harness defects in our own reader and scoring changed outcomes before they were fixed and are kept as
evidence. (3) At temperature 0 the agent was still not deterministic (Experiment 7), so single runs are illustrations.

no ngspice model for MP2307 — power stage not simulated

There is no ngspice model for the MP2307 buck controller, so the
switching power stage cannot be simulated. This is an inability to
test, not a failure: the spice check is N/A for this board, declared
and justified here. What was not simulated: the 12 V to 3.3 V
switching stage, including the inductor current, output ripple, and
transient response. The resistor divider (R1/R2) output voltage was
verified by hand: 0.925 V x (1 + 10k/3.9k) = 3.30 V.

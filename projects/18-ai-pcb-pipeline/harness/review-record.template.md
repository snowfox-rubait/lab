# Datasheet review record — <board name>

> Fresh session: only the netlist/schematic and the datasheets below.
> No design context. If a pin or requirement is not in the supplied
> datasheet, say so — do not answer from memory.

- [ ] I read the supplied datasheets (tick this only if true)

## Datasheets supplied

| Ref | Part | Datasheet file |
| :--- | :--- | :--- |
| U1 | MP2307 | `datasheets/MP2307.pdf` |
| ... | ... | ... |

## Pin table

| Pin | Net | Datasheet page | Verified |
| :--- | :--- | :--- | :--- |
| U1.1 (EN) | EN | p. ? | yes |
| U1.2 (IN) | VIN | p. ? | yes |
| U1.3 (SW) | SW | p. ? | yes |
| U1.4 (GND) | GND | p. ? | yes |
| U1.5 (FB) | FB | p. ? | yes |
| U1.6 (BS) | BS | p. ? | yes |
| ... | ... | ... | ... |

Every row needs a real page number and Verified=yes, or `make check`
fails the review. A pin whose requirement is not in the supplied
datasheet is recorded here as "not in supplied datasheet", not guessed.

## Findings

- (none — or list each mismatch with the pin, the expected connection,
  and the datasheet page that proves it)

## Verdict: PASS

(Change to FAIL if any finding above is a design defect. A FAIL verdict
fails `make check` for the board — as it should.)

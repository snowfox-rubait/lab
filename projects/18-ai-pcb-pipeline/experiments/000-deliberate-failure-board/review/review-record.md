# Datasheet review record — broken-board (deliberate-failure board)

**FIXTURE — pre-filled for the deliberate-failure board.** This record
demonstrates what a completed review looks like when it catches the
FB/EN swap. The pin citations below were verified against the MP2307
pinout diagram (datasheet p. 2) from the Mouser PDF extraction on
2026-12-08. On a real board, the reviewer reads the supplied PDFs and
ticks the box themselves; do not copy this record as evidence of a
human review. The Pin Functions section page was not verified — confirm
it from the PDF on the PC.

- [x] I read the supplied datasheets

## Datasheets supplied

| Part | Datasheet |
|------|-----------|
| U1 MP2307 | https://www.mouser.com/datasheet/2/277/MP2307-2945654.pdf (pinout diagram p. 2) |
| Passives, J1, J2 | See schematic Datasheet fields (verify on the PC) |

## Pin table

| Pin | Net | Datasheet page | Verified |
|-----|-----|----------------|----------|
| U1.1 (BS) | BS | p. 2 | yes |
| U1.2 (IN) | VIN | p. 2 | yes |
| U1.3 (SW) | SW | p. 2 | yes |
| U1.4 (GND) | GND | p. 2 | yes |
| U1.5 (FB) | EN | p. 2 | yes |
| U1.6 (COMP) | COMP | p. 2 | yes |
| U1.7 (EN) | FB | p. 2 | yes |
| U1.8 (SS) | (unconnected) | p. 2 (pinout); Pin Functions section — page TBD, confirm from PDF | yes |

## Findings

1. **FB/EN swapped (FAULT 3, deliberate).** Per the MP2307 pinout
   diagram (p. 2), pin 5 is FB and pin 7 is EN. The schematic has
   pin 5 on net EN and pin 7 on net FB. The regulator would never
   enable correctly and the feedback loop would be driven by the
   enable signal. ERC/DRC cannot see this — only the datasheet
   review catches it. This is the fault the review exists to find.
2. **SS (pin 8) unconnected — intentional, not a defect.** The
   datasheet allows disabling soft-start by leaving SS unconnected;
   the schematic carries a no-connect marker on this pin, so ERC
   stays quiet about it. Do not confuse with C3.2 (FAULT 1), which
   has no marker and must be flagged by ERC.

## Verdict

Verdict: FAIL

# Board spec: <board name>

> One spec per board. No Gordian run without a written spec — the
> datasheet review checks the design against this file, not against
> the agent's memory of the prompt.

## 1. Requirements
- What the board must do, in testable sentences:
- Inputs / outputs / interfaces:
- Mechanical constraints (size, mounting, connectors on edges):

## 2. Block diagram
- Draw or describe the functional blocks and how they connect:
- Power path, signal path, and ground strategy:

## 3. Voltage / current budget
| Rail | Voltage | Max current | Source | Notes |
| :--- | :--- | :--- | :--- | :--- |
| e.g. `3V3` | 3.3 V | 2 A | Buck from 12 V |  |
- Total input power / thermal notes:

## 4. Key parts
| Ref | Part | Why this part | Datasheet link | Footprint | Hand-solderable? |
| :--- | :--- | :--- | :--- | :--- | :--- |
| e.g. `U1` |  |  |  |  | Prefer 0805 or larger |
- Parts the agent must NOT substitute without approval:

## 5. Out of scope / do-not-trust
- High-speed / RF / mains / high-current sections (if any — human designs these):
- Anything the agent must leave unrouted for human review:

## 6. Acceptance
- How the physical board will be tested against §1:
- What "works" means for this board, concretely:

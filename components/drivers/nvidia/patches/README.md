# NVIDIA patches

Baseline: NVIDIA open GPU modules 620.70.06. The 35 numbered patches preserve
the implementation stages. The complete series also applies to the isolated
620.73.04 source used by the stock-kernel candidate.

| Patches | Area |
| --- | --- |
| 1–7 | Display identity, MUX discovery, ACPI handling and allocation cleanup |
| 8–14 | Reservations, endpoint publication and suspend/resume gates |
| 15–18 | Native panel identity and switch/link result handling |
| 19–31 | Guarded source/destination commits, AUX and paired firmware phases |
| 32 | Vblank clock conversion |
| 33–35 | Reverse-switch source power and admission |

Apply patches in numeric order to the pinned source. `verify_series.py` checks
preimages, sequential application and exact source reproduction in a temporary
tree. `source-manifest.json` records file hashes; `overrides` contains changed
source files for review.

The stock SDK adaptation is in `components/kernel/handoff/stock-kernel`.
All paired NVIDIA modules must be built together against the exact target
kernel headers and the matching registry symbols.

Tests cover allocation, ABI checks, firmware transport boundaries and driver
admission. The upstream allocation-cleanup fix has a focused reproducer under
`tests/upstream/nvkms-allocation`. Local integration failures are tracked in
project validation rather than reported as upstream bugs without reproduction.

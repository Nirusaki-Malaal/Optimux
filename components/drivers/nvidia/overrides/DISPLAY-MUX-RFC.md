# Display MUX interface

The private driver interface exposes panel identity, route reads and guarded
PRE/SWITCH/POST submission. The paired coordinator owns transaction ordering and
resource retention across source disable, firmware phases and destination enable.

The display/ACPI mapping must come from firmware observations. Ambiguous mappings,
unsupported subdevices and failed discovery remain unavailable.

Submission reports distinguish rejection before hardware work, accepted work and
an uncertain outcome. An uncertain operation is not retried as a new request.
Route readback and presentation acceptance complete the handoff protocol.

The interface is version-matched across the NVIDIA modules. It is not a public
userspace API or a stable module ABI. The source headers define the callback
layout and lifetime rules.

# Regression tools

The component suite covers transaction ordering, ownership, callback completion,
resource retirement, suspend admission and manual-control ABI checks.

Source-boundary tests compile the implementation under explicit simulated
hardware/firmware boundaries. Virtual DRM tests use real DRM ioctls, master
callbacks and the paired coordinator. Neither test class operates a physical MUX.

The stock-kernel root test boots an actual image with disposable NVMe/ext4
storage. It verifies that storage modules load and root init executes. The image
audit checks regular module payloads, vermagics and dependencies.

Physical route, image/input, lifecycle and performance results are separate
acceptance records. Keep source hashes and failing logs with each test run.

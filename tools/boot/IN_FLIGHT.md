# First controlled discovery boot evaluated

The user booted the test entry. `validation/discovery-test-boot-observation.json` proves all four loaded ELF build IDs match the frozen image manifest. The supplied `validation/discovery-test-boot.log` reports MUX not initialized on displays 0x100 through 0x2000. Intel eDP remains connected/enabled. No panic or oops was found in the captured log. No physical switch was attempted.

Keep this first image and manifest as the tested baseline. The separate diagnostic-v2 follow-up adds eligibility error handling and release-visible failure-stage logs. Do not infer switching support from either image booting.

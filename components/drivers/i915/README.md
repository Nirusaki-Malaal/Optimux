# Intel module overlay

The overlay targets upstream Linux 7.3.6. It changes the i915 module, not the
kernel image or DRM-core structures. Original files and replacement files are
checked against `source-manifest.json` before anything is written.

```sh
python3 components/drivers/i915/prepare.py /path/to/isolated/linux-7.3.6 --sdk /path/to/prepared/coordinator
```

`prepare-core.py` creates the coordinator SDK. Authority and registry headers
come from the shared module component. Unsupported source versions are rejected;
port the overlay and update the recorded preimages before supporting a new one.
The preparation command does not build or install modules.

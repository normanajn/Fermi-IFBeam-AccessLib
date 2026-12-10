---
name: ifbeam-embed
description: Add IFBeam data access to another project's code - Python (fermi_ifbeam.IFBeamClient, BeamFolder, pandas helpers), C++ (find_package(ifbeam_access), fermi::ifbeam::Client, BeamFolder), or C (ifbeam_c.h) - or migrate code from the legacy fnal-fife ifbeam/libwda BeamFolder API. Use when the user wants a script, analysis module, art/LArSoft-style service or DAQ tool to read IFBeam data.
---

# Embedding Fermi-IFBeam-AccessLib

## Python
```python
from fermi_ifbeam import IFBeamClient
from fermi_ifbeam.analysis import summarize, to_dataframe, to_wide

c = IFBeamClient()                                  # config/ifbeam.yaml, IFBEAM_* env, defaults
m = c.get_variable("E:TOR101", "e,a9")             # Measurement | None
rows = c.get_variable_series("E:TOR101", "e,a9", "-1h")
binned = c.get_variable_series("E:TOR101", "e,a9", "-1d", bin_seconds=600)
bundle = c.get_bundle_series("NuMI_Muon", "-10m", devices=["E:MM*"])
df = to_wide(bundle)                                # time x device (needs pandas extra)
print(summarize(rows, threshold=0.5))
```
Install into another venv: `pip install -e /path/to/Fermi-IFBeam-AccessLib[pandas,cache]`
(catalogue: add `[sso]` or install Fermi-SSO-AccessLib). Errors derive from
`fermi_ifbeam.IFBeamError` (`NotFound`, `BadRequest`, `ServerError`, `ConnectionFailed`, `SSOError`).
Large bundle intervals: iterate `c.iter_bundle_series(...)` instead of building a list.

## Legacy BeamFolder migration
```python
from fermi_ifbeam import BeamFolder            # was: #include "ifbeam.h"
bf = BeamFolder("NuMI_Physics_A9", time_width=1200)
bf.set_epsilon(0.125)
(trtgtd, t_found), hp3 = bf.GetNamedData(when, "E:TRTGTD@,E:HP121[3]")
vec, t = bf.GetNamedVector(when, "E:HP121[]")
```
Each variable is matched to its own nearest sample within epsilon (devices of one spill are
stamped ~1 ms apart).

## C++ (CMake)
```cmake
find_package(ifbeam_access REQUIRED)
target_link_libraries(myapp PRIVATE ifbeam::ifbeam_access)
```
```cpp
#include <ifbeam/ifbeam.hpp>
fermi::ifbeam::Client c;  // default URLs, IFBEAM_* env
auto rows = c.get_variable_series("E:TOR101", "e,a9", "-1h", "now");
```
Build/install: `scripts/build-cpp.sh --install --prefix $HOME/.local`. C API: `ifbeam_c.h`
(`ifb_client_new`, `ifb_get_variable_series`, ...), see `man 3 ifbeam_c` and docs/CPP.md.

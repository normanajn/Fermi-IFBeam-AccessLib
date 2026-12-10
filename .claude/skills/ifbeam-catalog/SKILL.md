---
name: ifbeam-catalog
description: Look up the IFBeam bundle catalogue (which bundles exist, their event, device list, group, collection hosts, change history) and the list of events, through the Fermilab SSO-protected IFBeam web app, with ifbeam catalog. Use when the user asks which devices are in a bundle, which bundles exist for NuMI/BNB/DUNE, who changed a bundle, or when an SSO login to IFBeam fails.
---

# IFBeam bundle catalogue (SSO)

The catalogue lives in the web app (`https://dbweb-a.fnal.gov:8443/ifbeam/app`) behind
Fermilab SSO. Login uses Fermi-SSO-AccessLib; the default is the cookie jar
`~/.fermi_sso.cookies` (works for MFA accounts).

```
ifbeam catalog whoami
ifbeam catalog bundles --group NuMI          # groups: NuMI, uBooNe (or BNB), DUNE, NOvA, SBND, MCenter, Gm2, root
ifbeam catalog bundles --pattern 'Muon'      # regex on the name
ifbeam catalog show NuMI_Muon                # event + device list
ifbeam catalog history NuMI_Muon
ifbeam catalog events
```
Other methods: `--sso-auth kerberos` (needs a FERMI.WIN.FNAL.GOV ticket),
`--sso-auth yubikey`, `--sso-auth password -u USER` (password from `$FERMI_PASSWORD`).

## When login fails (exit 3, "SSO login did not complete")
The jar has expired. Ask the user to refresh it themselves, e.g.
`! fermi-sso-probe -a yubikey -c ~/.fermi_sso.cookies https://dbweb-a.fnal.gov:8443/ifbeam/app/GUI/`
or to export browser cookies to `~/.fermi_sso.cookies`. Never read or print the jar or
`~/.fermi_sso.env`; they hold live credentials.

Read only: the bundle editor page is fetched to read the device list, never submitted.
Bundle data itself (`ifbeam bundle NAME`) needs no SSO.

# SQIP Data Sources & Strict Provenance Policy

This directory holds **genuine public datasets** and provenance metadata used to build, test, and demonstrate the Supplier Quality Intelligence Platform (SQIP).

## Strict Data Policy

1. **No synthetic business data.** Never generate fake suppliers, parts, incidents, investigations, root causes, corrective actions, verification outcomes, or fabricated company records.
2. **Real public records only (until authorized company data is provided).** All baseline demonstration and retrieval evaluation records come from verified public government/regulatory sources with documented licenses and SHA-256 checksums.
3. **Preserve missing information.** Fields absent from public data (such as internal factory NCRs, SCAR responses, or CAPA verification outcomes) are preserved as `Unknown` or `Not Present in Source`.
4. **Raw downloads are reproducible.** Large `.zip`/`.txt` archives under `data/public_sources/*/raw/` are ignored by git and can be re-downloaded and verified via:

```bash
python scripts/phase0_audit.py
```

## Directory Layout

- `public_sources/nhtsa/` — NHTSA Office of Defects Investigation (ODI) bulk flat files (`FLAT_INV.zip`, `FLAT_RCL_POST_2010.zip`, `COMPLAINTS_RECEIVED_2025-2026.zip`) and `phase0_profile.json` audit output.
- `test_fixtures/` — Only populated if explicitly approved for deliberately modified copies of genuine public files (clearly labeled as modified test inputs, never used in benchmarks or demonstrations).

# DBaaS platform — LOCAL RENDER, candidate BLOCKED

The umbrella retains `runtime-only` and `postgresql-pilot`. PostgreSQL's leaf
chart owns the addon definitions; `kubeblocks.autoInstalledAddons: []` is
required, including by schema. The rendered fixture includes no `Addon` CR.
The gate examines each Addon `chartsImage` and `chartLocationURL` against the
BOM/mirror and then rejects all Addon CRs for this single-owner composition,
even when their sources are inventoried. This does not inspect, stop, or remove
existing live Addon CRs and does not establish an air-gap network policy.

## Inputs and boundaries

- `fixtures/` contains synthetic invalid-registry values and pin inventories;
  they are used ONLY by fixture tests, never as candidate inputs.
- `install/runtime-only.yaml` is an incomplete install-values template with no
  fake digest or credential. Populate an environment-owned copy with approved
  references; do not apply this incomplete file.
- `inventory/runtime-only-required.yaml` lists the seven image roles unresolved
  in the exact runtime-only fixture, including the upgrade hook. Runtime-only
  disables dataprotection and the addon controller; backup is not provided.
  The two dataprotection exec-worker RBAC resources are absent when disabled;
  other shared/operator RBAC is unchanged.
  `inventory/bom.template.yaml` is a schema illustration with empty lists,
  NOT an approved BOM.
- The modified operator leaf chart adds independent `image.operatorRef` and
  `image.tools.ref` digest references. When both are empty, old `registry`,
  `repository` and shared `tag` behavior is preserved. The isolated modified
  chart is version `1.0.3-dbaas.1` with `appVersion: 1.0.2`; this is a local
  fork identity, not a published or approved chart artifact.
- PostgreSQL fixture covers PG17.5 only with backup assets disabled. Other PG
  versions, backup/restore, and live operator convergence are not demonstrated.

## Local fixture checks

Prerequisites: Helm 3, Python 3, PyYAML. The chart packages and nested kblib are
vendored and pinned by `dependencies.sha256`; do not run `helm dependency update`
without separately staging the exact source directories.

```sh
helm template platform . -n dbaas-system -f fixtures/runtime-only.yaml
helm template platform . -n dbaas-system -f fixtures/postgresql-pilot.yaml
python3 -B -m unittest discover -s ci -p 'test_*.py' -v
python3 -B ci/validate.py
```

Fixtures use intentionally fake image refs and are not proof of approved images.

## Candidate gate — BLOCKED until approved inputs exist

The candidate gate must receive the **exact one values file to install**, an
independent BOM file and its SHA-256 from a separate, trusted approval channel.
It renders both install and upgrade modes, checks the original split-worker
composition, vendor checksums, addon source/ownership and exact mirrored image
inventory. It rejects `registry.invalid`, reserved example registries, obvious
repeated-pattern placeholder hashes, and literal Secret data in the render.
It outputs the values/BOM SHA-256 for later comparison. Example invocation:

```sh
python3 -B ci/candidate.py --profile runtime-only \
  --values /path/to/environment/runtime-only.yaml \
  --bom /path/to/independently-approved/bom.yaml \
  --approved-bom-sha256 "$APPROVED_BOM_SHA256"
```

The BOM must have `schema: 1`, profile, `mirror_registries`, exact `images`, and
`addon_chart_urls` lists. The approval hash must be delivered through protected
CI configuration governed independently of the source/values; a user supplying
an arbitrary hash is not independent approval. No such approval was supplied
for this workspace. A hash alone does **not** prove a non-repetitive digest is
real, available, signed or approved; offline validation cannot detect every
fabricated digest. Independently verify mirror manifests and provenance and bind
the verified BOM/hash before using the candidate gate. The gate currently
covers rendered image fields, component image maps and known `*_IMAGE` env
references; arbitrary script-embedded references are not proven absent.

`.gitlab-ci.yml` runs fixture tests then a separate candidate job with protected
`CANDIDATE_VALUES`, `CANDIDATE_BOM`, `APPROVED_BOM_SHA256` and an approved
`DBAAS_HELM_QA_IMAGE`; absent candidate inputs intentionally fail closed.
Target GitLab lint, protected variable policy, job image and runner were not
verified.

## Dataprotection and candidate boundary

The runtime-only values explicitly disable dataprotection, so its fixture does
not render the default inline Secret. This is a scope reduction, not backup
readiness; do not apply it to a running cluster without separate approval. The
unchanged pilot may still render the operator chart's inline Secret when
dataprotection is enabled. The candidate gate rejects rendered Secret data.
Existing Secret-key-reference configuration does not suppress the default
Secret template; resolving that for a profile with dataprotection enabled needs
a separately reviewed change. No live Secret or Secret file was read, and
generated Secret data was not printed.

## Lifecycle

Operator/addon CRDs, metadata migrations and tenant DB/PVC ownership remain
separate stages; none were run. `CUTOVER-COMPARISON.md` compares local fixtures,
not live Helm/Argo ownership. Never infer safe prune or cutover from this render.
Portal/Admin remain outside scope.

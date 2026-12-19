---
name: admit-app-backend
description: >-
  Admit an EXISTING backend to an EXISTING app version line: declare it in
  deps_app, add its status-matrix row, write the pending changelog, build,
  verify and record that one cell. Two scenarios that must not be mixed: a
  formal build (vendor index, release tag) and an RC build (candidate lane,
  RC tag). Trigger on admit an existing backend to an existing app version
  line / add a backend to an app build matrix / 接入 app 层 / 把已有后端加入
  某个 app 版本线. NOT for: a new app version (see rollout-app-version),
  build-layer bumps (see update-backend), a brand-new backend (see
  add-backend), or walking an already-declared cell (see verify-app-backend).
---

# Admit a Backend to an Existing App Line

## Context

The app key exists (`rollout-app-version` created it) and the backend already
has base + runtime images. This flow adds that backend to the line and carries
the one cell it opens to recorded. The app key's admission chain is: configs.yaml
`deps_app` → build matrix → status-matrix cell → verified → recorded; key
presence is admission, not proof, and cells start `⬜`.

**Pick the scenario before touching anything.** A formal build installs from
each vendor index and wears the release tag; an RC build installs from the
release cycle's candidate lane (`flagos-pypi-<digits>`, derived from
`version:` by `scripts/pypi_lane.py`) and wears an RC tag (`<ver>rc<N>`) that a
later formal build overwrites. They differ in index and tag, and mixing them
is the failure this flow exists to prevent. Details: `docs/release-workbook.md`
§8c, `docs/wheel-info.md`.

## Prerequisites

- Runtime image exists for the tag this app image builds on
  (`docs/status-matrix.md` for matrix addressing).
- Plugin flavor known: native iff the backend is a row in
  `packaging/vllm/plugin-build.yaml` (`packaging/vllm/DESIGN.md`), else
  pure-python. A native row needs a published wheel before the app build —
  for RC, the released (tag-form) wheel on the candidate lane, never a
  branch-head temp wheel. Check the index this scenario reads.
- The `deps_app` packages sibling rows pin must exist on that scenario's index;
  never invent a pin the line does not use.

## Standard flow

1. **`configs.yaml`** — add `deps_app.<appkey>` for the backend with the pins
   from the scenario's index.
2. **Status matrix** — in `packaging/<app>/status_matrix.<appkey>.yaml`, add a
   `scenarios` row (all `⬜`, `—` where a compiler does not apply) and a
   `backends.<name>` block (`deps_app: true`, `launch_docs: false`).
   Schema/symbols: `docs/status-matrix.md`.
3. **Renderer** — add the backend key to `scripts/render_status_matrix.py`'s
   `BACKENDS`.
4. **Changelog** (formal only) — `app/<app>/changelogs/<appkey>-<public>.yaml`:
   tag block for this scenario's tag, empty `date`, `reason` + `reason_zh`; the
   push gate refuses without it. Schema: `docs/changelog.md`. An RC build needs
   none and is not recorded.
5. **Build, verify, record** — run the app workflow for this backend with the
   scenario's inputs (`docs/release-workbook.md` §8c), verify F/T on-node
   (`verify-app-backend`); on a formal build the record step writes `image_tag`,
   flips `launch_docs` and dates the entry.
6. **Regenerate pages** in the fixed order (`rollout-app-version` §7); never
   hand-edit generated pages.

## Facts index

- `docs/release-workbook.md` §8c — formal vs RC conventions, lane, tags
- `docs/status-matrix.md` — matrix schema, symbols, `image_tag`/`launch_docs`
- `docs/changelog.md` — changelog schema and pending-entry gate
- `packaging/vllm/DESIGN.md`, `packaging/vllm/plugin-build.yaml` — native vs pure
- `docs/wheel-info.md` — candidate lane contents
- `verify-app-backend` — cell verification and write-back

## Done when

- `configs.yaml` `deps_app` row; matrix row + facility block; renderer key.
- Pending bilingual changelog for the tag pushed (formal builds only).
- Image built, F/T verified, recorded (`image_tag`, `launch_docs`, dated
  entry); generated pages refreshed in order.
- Any roster row the addition implies is in the same PR (`knowledge-index.yml`).

## Failure modes / escalate

- **Native row with no released wheel on the lane** → publish the tag-form wheel
  first (`publish-wheel`); never fall back to pure-python or a temp wheel.
- **A pin available only on the other scenario's index** → wrong scenario's
  pin; fix the index choice, never add an extra index to the build.
- **Only T or only F fails** → not verified; leave pending and debug.
- **`image_tag` without a real push** → false Harbor claim; only record writes it.

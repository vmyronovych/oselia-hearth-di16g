# Releasing (GitHub → HACS)

This integration ships through **HACS**: HACS polls this repo's GitHub Releases and offers
users a one-click update (then HA restarts). Cutting a release = creating a `v*` GitHub
Release. Everything else is automated.

---

## TL;DR — cut a release

From a clean, up-to-date `main`:

```sh
# 1. Pick the next version (see "Choosing the version" below). Say it's 0.3.0.
# 2. Create the tag + GitHub Release in one command:
gh release create v0.3.0 --generate-notes --title "v0.3.0"
```

That's it. The `release` workflow does the rest (build + attach the HACS asset). Then
**verify it shipped** (below). To find the current release: `gh release list -L 1`.

> **Prerequisite:** your changes are already merged to `main` and the **Validate** workflow
> is green there (hassfest + HACS + tests). If Validate is red, fix that first — a release
> just tags whatever is on `main`.

---

## Choosing the version

Plain semver, `vMAJOR.MINOR.PATCH` (e.g. `v0.3.0`). Bump relative to the **latest release**
(`gh release list -L 1`), not the manifest:

| Change | Bump | Example |
| --- | --- | --- |
| Bug fix / docs / internal only, no behaviour change for users | **PATCH** | `v0.2.2 → v0.2.3` |
| New entities, new features, backward-compatible behaviour | **MINOR** | `v0.2.2 → v0.3.0` |
| Breaking change (removed/renamed entities, config that needs user action) | **MAJOR** | `v0.2.2 → v1.0.0` |

Pre-1.0 we're lenient: a MINOR bump for anything notable is fine.

If a change is user-visible, also add the bilingual rollout note (see the
`integration-release-rollout` skill / prior release bodies).

---

## What `manifest.json`'s version means

`custom_components/oselia/manifest.json` is normally kept **one step ahead** of the latest
GitHub Release. That is intentional and worth understanding:

- The **git tag is the single source of version truth.** The `release` workflow stamps the
  tag (minus the `v`) into `manifest.json` *inside the built zip*, so **what HACS installs
  always matches the tag** — the committed manifest value can never mis-ship.
- The committed value is therefore just a **dev default = the next version you're working
  toward** (a committed `0.4.0` means "the next release is expected to be `v0.4.0`").
- **Convention:** right after you cut `vX.Y.Z`, bump the committed manifest to the *next*
  anticipated version and commit it. Keeping it one step ahead of the latest release is how
  you tell at a glance which version is next (shipped `vX.Y.Z` → the manifest already reads
  the version after it). You do **not** need to edit the manifest to release — only to keep
  this signpost honest.

---

## What happens automatically (the pipeline)

Creating the release fires **`.github/workflows/release.yml`** (`on: release: published`):

1. **Release gate** — checks out the exact tag, runs `py_compile` + the pytest suite. A
   failure here stops the release before anything ships.
2. **Stamp + build** — writes the tag version into `manifest.json`, then zips the component
   into `oselia.zip`.
3. **Attach** — uploads `oselia.zip` to the release (`hacs.json` sets `zip_release` +
   `filename: oselia.zip`, so HACS installs *this asset*, not the repo tree).

## Verify it shipped

```sh
# Watch the release workflow to completion:
gh run watch "$(gh run list --workflow=release.yml -L1 --json databaseId -q '.[0].databaseId')" --exit-status
# Confirm the HACS asset is attached:
gh release view v0.3.0 --json assets -q '.assets[].name'   # -> oselia.zip
```

Users see the update after HACS refreshes (it doesn't poll instantly). Force it in HACS via
**⋮ → Update information**, or restart HA (which refreshes HACS on startup). HACS only swaps
files — **HA must restart** to load the new Python (unlike firmware OTA, nothing changes
until the restart).

---

## Testing the full update cycle

To exercise the whole GitHub → HACS → HA path (the integration's analog of firmware OTA). A
version bump alone is enough — no code change required.

1. **Note the installed version** (HACS → *OSELIA Hearth*).
2. **Cut a test release** one patch above it, e.g. `gh release create v0.2.3 --generate-notes --title "v0.2.3"`.
3. **Verify the asset built** (see *Verify it shipped* above).
4. **Make HACS notice it** (⋮ → Update information, or restart HA).
5. **Update** → *OSELIA Hearth* shows **update available** → Update/Download → **restart HA**.
6. **Confirm** the new version and that the device + entities (incl.
   `update.hearth_<id>_firmware`) come back after the restart.
7. **Clean up** — a cycle test bumps the public "latest". Roll it back with
   `gh release delete v0.2.3 --cleanup-tag` so the previous release is latest again.

## Beta / prerelease channel

Cut the release as a **prerelease** so only opted-in users get it:

```sh
gh release create v0.3.0-rc1 --generate-notes --prerelease --title "v0.3.0-rc1"
```

HACS only offers a prerelease to users who enable **Show beta versions** for the repo (its
⋮ menu).

---

## Distribution

- **Now:** users add this repo as a HACS *custom repository* (category: Integration).
- **Later:** PRs to [`hacs/default`](https://github.com/hacs/default) (HACS store, no manual
  URL) and [`home-assistant/brands`](https://github.com/home-assistant/brands) for the icon
  (assets in [`brands/`](brands/)).

## Firmware vs integration

Gateway firmware ships separately from the
[firmware repo](https://github.com/vmyronovych/oselia-hearth-di16g-firmware) via its own OTA
flow. If a firmware change alters the MQTT wire format or adds entities, cut a matching
integration release (and mirror it in the provisioning tool there).

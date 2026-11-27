# Ubuntu App Center / Snap Store publication

A `.deb` release can already be downloaded and opened in App Center without a
terminal. A searchable online listing is a separate publishing step.

## Current status

- App title: **cryptoW**; proposed Snap Store slug: `cryptow` (not reserved).
- Strict-confinement recipe: `snap/snapcraft.yaml` using the core24 runtime, which
  can be installed on newer Ubuntu desktops including Ubuntu 26.04.
- Candidate build workflow: **Build Snap Store candidate** under GitHub Actions.
- This initial recipe is `grade: devel`; use edge/beta until a confined desktop
  installation has passed the checks below. Do not claim it is stable yet.
- No publisher account, store name registration, credentials or store upload have
  been configured. The app is not currently listed in the Snap Store.

Snap identifiers must use lowercase letters, digits and hyphens, so the searchable
title can be `cryptoW` while the package identifier is `cryptow`. If that identifier
is unavailable, choose another and update the recipe and desktop command together.

## One-time publisher setup

The repository owner must create an [Ubuntu One / Snapcraft account](https://snapcraft.io/account)
and agree to the store's developer terms. Then reserve a name in the publisher
[dashboard](https://dashboard.snapcraft.io/). Do not place login credentials or
publisher tokens in GitHub source files, issues or chat.

## Build and evaluate

Use GitHub's **Actions → Build Snap Store candidate → Run workflow**, then download
the candidate artifact. This workflow builds but never uploads to the store.
A local build is also possible with Snapcraft:

```bash
snapcraft
```

After extracting the artifact, a developer can sideload the candidate for testing:

```bash
sudo snap install --dangerous ./cryptow_0.5.0_amd64.snap
```

Verify in a real Ubuntu desktop session:

- cryptoW appears in Applications and launches through its icon.
- All five charts load; per-second updates stay responsive and reconnect after
  disconnecting the network.
- Start/Pause/Resume work; the paper runner stops on GUI close when GUI-started.
- Balances, trade rows, fees, state persistence, and minimum-order behavior match
  the source application. No private account access or real orders are possible.
- Snap refresh preserves config and SQLite data in `$SNAP_USER_COMMON/config` and
  `$SNAP_USER_COMMON/data`.
- Test both Xorg and Ubuntu's Wayland session through XWayland. Complete an arm64
  build/runtime test before distributing an arm64 candidate.

The Debian package's successful tests do not establish that Snap confinement works.

## Publish after the owner has an account

Authenticate on the publisher's own machine; start with edge:

```bash
snapcraft login
snapcraft register cryptow
snapcraft upload --release=edge ./cryptow_0.5.0_amd64.snap
```

Set store description, icon, category (Finance), screenshots and support URL in the
publisher dashboard. Use the repository README and screenshot as starting assets.
Store checks and any required review must finish before the listing is available.
After confined desktop tests pass, set the recipe to `grade: stable`, build a new
candidate, and upload/release that tested revision to stable. Publishing to stable
is a release decision; the included build workflow does not do it automatically.

References:
- [Publish a snap](https://ubuntu.com/docs/snapcraft/latest/how-to/publishing/publish-a-snap/)
- [Register a name](https://snapcraft.io/docs/registering-your-app-name/)
- [Authenticate](https://ubuntu.com/docs/snapcraft/latest/how-to/publishing/authenticate/)

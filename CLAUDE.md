# Live Earth — project instructions for Claude Code

Personal, non-commercial project: Aaron's own Android live wallpapers, starting with **Marble** (a recreation of Pixel's "Marvelous Marble": Earth from space with real clouds and lightning). Shared with a few friends as a sideloaded APK. No Play Store.

Design happens in the claude.ai WALLPAPERS APP project; work arrives here as handoffs in `docs/`. Read `docs/marble-design-spec.md` before any task, then the handoff you were given.

## Layout
- `docs/` — design spec and numbered handoffs.
- `pipeline/` — Python jobs run by GitHub Actions (clouds, later lightning). They publish static files to `https://earth.activated.media/feed/`.
- `tools/` — QA pages and scripts.
- `android/` — the wallpaper app (later). Follow the Fresh Fish setup in `team-calendars/marlins/android/` (Gradle, compileSdk 35, same signing approach).

## Rules
- Keep answers short and bulleted; give a recommendation, not an option list.
- Commit every change to `main` and push. The repo is public: never commit keys, passwords or anything from `AI Website Builder/tools/.deploy/`.
- GitHub Actions uses only the dedicated key `marble_feed_ed25519`. Never put the `claude-deploy@mdw` key in GitHub: it's on every MDW client site.
- Never delete server files outside `earth.activated.media/public_html/feed/`, and inside it only as the handoffs allow (old cloud sets).
- The phone must never see a broken or default cloud map: publish only checked files, and write `manifest.json` last.
- If a design question comes up that the spec doesn't answer, stop and ask Aaron rather than guessing.

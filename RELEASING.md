# Releasing FrameDoom

The standard process for cutting a new release. Follow it every time so each
release ships with proper notes and a working `.exe`.

## 1. Update the version

Edit `src/framedoom/__init__.py`:

```python
__version__ = "0.1.2"   # bump following semver
```

Semantic versioning (MAJOR.MINOR.PATCH):
- **PATCH** (0.1.1 -> 0.1.2): bug fixes only.
- **MINOR** (0.1.x -> 0.2.0): new features, backwards-compatible.
- **MAJOR** (0.x -> 1.0.0): breaking changes.

## 2. Write the release notes in CHANGELOG.md

Move items from `## [Unreleased]` into a new dated section, following the
"Keep a Changelog" headings. Example:

```markdown
## [0.1.2] - 2026-12-29

### Added
- New thing users can now do.

### Changed
- Behaviour that changed.

### Fixed
- Bug that is now fixed.
```

Also add the compare/tag links at the bottom of the file.

Keep notes **user-facing**: say what changed and why it matters, not the code
detail. This is what shows up on the GitHub Releases page.

## 3. Build + test the .exe locally FIRST

Never release an untested build.

```cmd
taskkill /IM FrameDoom.exe /F   :: close any running copy so the file isn't locked
python scripts\build_exe.py
dist\FrameDoom.exe              :: confirm it opens and works
```

Check: window opens, Start monitoring reads the GPU, F5 overlay works.

## 4. Commit, then tag + push

```cmd
git add -A
git commit -m "release: v0.1.2"
git push origin main

git tag v0.1.2
git push origin v0.1.2
```

Pushing the `v*` tag triggers `.github/workflows/release.yml`, which:
1. Downloads + bundles PresentMon,
2. Builds the windowed `.exe` (with icon),
3. Extracts the matching section from `CHANGELOG.md` as the release notes,
4. Publishes a GitHub Release with the `.exe` attached.

## 5. Verify the published release

- Watch the build: `https://github.com/Desiigner101/FrameDoom/actions`
- When done, download the `.exe` from the Releases page and run it once to
  confirm the public build works.

The in-app updater will then offer this version to anyone on an older one.

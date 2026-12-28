"""Verify built distribution archives, packaged assets, license metadata, and sdist hygiene."""

import json
import tarfile
from pathlib import Path
from zipfile import ZipFile

__all__ = (
    "EXCLUDED_SDIST_PATHS",
    "REQUIRED_MANIFEST_ENTRIES",
    "check_assets",
    "check_distribution",
    "check_sdist_exclusions",
    "check_sdist_license",
    "check_wheel_license",
    "select_single_artifact",
)

REQUIRED_MANIFEST_ENTRIES = ("tools/frontend/react.ts", "tools/frontend/scalar.ts")

EXCLUDED_SDIST_PATHS = (
    ".agents",
    ".beads",
    ".claude",
    ".codex",
    ".dolt",
    ".gemini",
    ".github",
    "AGENTS.md",
    "CLAUDE.md",
    "GEMINI.md",
    "docs",
    "tools",
    "uv.lock",
    "uv.toml",
)


def select_single_artifact(dist_dir: Path, pattern: str) -> Path:
    """Return the single archive matching ``pattern`` in ``dist_dir`` or fail clearly."""
    matches = sorted(dist_dir.glob(pattern))
    if not matches:
        message = f"Expected one {pattern} artifact in {dist_dir}, found none."
        raise AssertionError(message)
    if len(matches) > 1:
        found = ", ".join(path.name for path in matches)
        message = f"Expected exactly one {pattern} artifact in {dist_dir}, found {len(matches)}: {found}"
        raise AssertionError(message)
    return matches[0]


def check_assets(names: set[str], prefix: str, manifest_override: dict[str, dict[str, object]] | None = None) -> None:
    """Assert packaged assets, required Vite entry keys, and referenced files exist in ``names``."""
    asset_root = Path("src/litestar_asyncapi/assets")
    expected = {prefix + path.relative_to(asset_root).as_posix() for path in asset_root.rglob("*") if path.is_file()}
    missing = expected - names
    if missing:
        message = f"Distribution is missing packaged assets: {sorted(missing)}"
        raise AssertionError(message)
    manifest = (
        manifest_override
        if manifest_override is not None
        else json.loads((asset_root / "ui/manifest.json").read_text())
    )
    missing_entries = [key for key in REQUIRED_MANIFEST_ENTRIES if key not in manifest]
    if missing_entries:
        message = f"Manifest is missing required entry keys: {missing_entries}"
        raise AssertionError(message)
    for entry in manifest.values():
        file_name = entry["file"]
        if not isinstance(file_name, str):
            message = f"Manifest entry file must be a string, got {file_name!r}"
            raise TypeError(message)
        css_files = entry.get("css", [])
        asset_files = entry.get("assets", [])
        referenced: list[str] = [file_name]
        if isinstance(css_files, list):
            referenced.extend(item for item in css_files if isinstance(item, str))
        if isinstance(asset_files, list):
            referenced.extend(item for item in asset_files if isinstance(item, str))
        for filename in referenced:
            expected_path = prefix + "ui/" + filename
            if expected_path not in names:
                message = f"Distribution is missing manifest-referenced asset: {expected_path}"
                raise AssertionError(message)
    third_party_licenses = prefix + "ui/THIRD-PARTY-LICENSES.md"
    if third_party_licenses not in names:
        message = f"Distribution is missing bundled third-party licenses: {third_party_licenses}"
        raise AssertionError(message)


def check_wheel_license(archive: ZipFile) -> None:
    """Assert the wheel includes a non-empty MIT LICENSE under ``*.dist-info``."""
    license_members = [
        name
        for name in archive.namelist()
        if ".dist-info/licenses/LICENSE" in name or (".dist-info/" in name and Path(name).name.startswith("LICENSE"))
    ]
    if not license_members:
        message = "Wheel is missing a LICENSE file in *.dist-info."
        raise AssertionError(message)
    text = archive.read(license_members[0]).decode("utf-8", errors="replace")
    if "MIT License" not in text or not text.strip():
        message = f"Wheel LICENSE ({license_members[0]}) is empty or missing MIT License text."
        raise AssertionError(message)


def check_sdist_license(archive: tarfile.TarFile, root: str) -> None:
    """Assert the sdist includes a non-empty MIT LICENSE at the archive root."""
    member_name = f"{root}/LICENSE"
    try:
        member = archive.getmember(member_name)
    except KeyError as exc:
        message = f"Source distribution is missing {member_name}."
        raise AssertionError(message) from exc
    extracted = archive.extractfile(member)
    if extracted is None:
        message = f"Source distribution {member_name} is not a regular file."
        raise AssertionError(message)
    text = extracted.read().decode("utf-8", errors="replace")
    if "MIT License" not in text or not text.strip():
        message = f"Source distribution {member_name} is empty or missing MIT License text."
        raise AssertionError(message)


def check_sdist_exclusions(names: set[str], root: str) -> None:
    """Assert repository-only paths are excluded from the sdist archive."""
    leaked: list[str] = []
    for excluded in EXCLUDED_SDIST_PATHS:
        target = f"{root}/{excluded}"
        prefix = f"{target}/"
        leaked.extend(sorted(name for name in names if name == target or name.startswith(prefix)))
    if leaked:
        message = f"Source distribution contains excluded repository paths: {leaked[:10]}"
        raise AssertionError(message)


def check_distribution(dist_dir: Path = Path("dist")) -> None:
    """Verify the single built wheel and sdist inside ``dist_dir``."""
    wheel = select_single_artifact(dist_dir, "*.whl")
    sdist = select_single_artifact(dist_dir, "*.tar.gz")
    with ZipFile(wheel) as archive:
        check_assets(set(archive.namelist()), "litestar_asyncapi/assets/")
        check_wheel_license(archive)
    with tarfile.open(sdist) as archive:
        names = set(archive.getnames())
        if not names:
            message = f"Source distribution {sdist.name} is empty."
            raise AssertionError(message)
        roots = {name.split("/", 1)[0] for name in names if name}
        if len(roots) != 1:
            message = f"Expected a single root directory in {sdist.name}, found: {sorted(roots)}"
            raise AssertionError(message)
        root = next(iter(roots))
        check_assets(names, root + "/src/litestar_asyncapi/assets/")
        check_sdist_license(archive, root)
        check_sdist_exclusions(names, root)


if __name__ == "__main__":
    check_distribution()
    print("Wheel and sdist contain every asset, manifest entry, MIT license, and clean sdist contents.")

"""Image provisioning must use Sage's checksummed tarball names, not raw versions."""

from pathlib import Path


def test_native_package_resolution():
    script = (Path(__file__).resolve().parents[1] / "provision-math-packages.sh").read_text()
    assert "Package(sys.argv[1]).tarball_filename" in script
    assert 'source=$tarball' in script
    assert 'archive=/tmp/$tarball' in script
    assert 'upstream_url=' not in script

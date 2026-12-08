"""Exercise the native Boost archive link needed by polyhedral_common."""

import os
import subprocess
from pathlib import Path


def test_polyhedral_archive_link(tmp_path):
    """Link the archive types from the failing src_indefinite executables."""
    script = (Path(__file__).resolve().parents[1] / "provision-math-packages.sh").read_text()
    source = tmp_path / "archive.cpp"
    source.write_text(
        '#include <boost/archive/text_oarchive.hpp>\n'
        '#include <boost/archive/text_iarchive.hpp>\n'
        '#include <sstream>\n'
        'int main() {\n'
        '    std::stringstream stream;\n'
        '    { boost::archive::text_oarchive archive(stream); int n = 42; archive << n; }\n'
        '    boost::archive::text_iarchive archive(stream); int n = 0; archive >> n;\n'
        '    return n != 42;\n'
        '}\n'
    )
    command = next(line for line in script.splitlines() if line.startswith("export BOOST_LINK="))
    result = subprocess.run(
        ["bash", "-eu", "-c", command + '\ng++ -std=c++17 -c archive.cpp -o archive.o\ng++ archive.o $BOOST_LINK -o archive\n./archive'],
        cwd=tmp_path, env=os.environ.copy(), capture_output=True, text=True, timeout=45, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    dependencies = script.split("apt-get install -y --no-install-recommends", 1)[1].split("export SAGE_ROOT=", 1)[0]
    assert "libboost-serialization-dev" in dependencies.split()

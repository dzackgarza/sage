from pathlib import Path
import shutil
import subprocess
import sys


def test_research_build_discovers_libraries_provisioned_after_initial_setup(tmp_path):
    repository = Path(__file__).resolve().parents[2]
    shutil.copyfile(repository / "justfile", tmp_path / "justfile")
    prefix = tmp_path / ".venv"
    (prefix / "bin").mkdir(parents=True)
    (prefix / "bin/python").symlink_to(sys.executable)
    (prefix / "include").mkdir()
    (prefix / "lib").mkdir()
    (tmp_path / "meson.build").write_text(
        """project('research-provisioning-probe', ['c', 'cpp'])
import('python').find_installation()
cc = meson.get_compiler('c')
cpp = meson.get_compiler('cpp')
probe = cc.find_library('research_probe', required: false, has_headers: ['research_probe.h'], disabler: true)
header = cpp.has_header('research_header.hpp')
if probe.found() and header
  executable('research-probe', 'consumer.cpp', dependencies: probe, install: true)
endif
"""
    )
    (tmp_path / "consumer.cpp").write_text(
        '#include <research_probe.h>\n#include <research_header.hpp>\n'
        'int main() { return research_probe() == expected ? 0 : 1; }\n'
    )

    def run(*command):
        result = subprocess.run(
            command, cwd=tmp_path, text=True, capture_output=True, timeout=60, check=False
        )
        assert result.returncode == 0, result.stdout + result.stderr

    run("just", "research-environment-sage")
    executable = prefix / "bin/research-probe"
    assert not executable.exists()
    (prefix / "include/research_probe.h").write_text(
        '#ifdef __cplusplus\nextern "C" {\n#endif\n'
        'int research_probe(void);\n#ifdef __cplusplus\n}\n#endif\n'
    )
    (prefix / "include/research_header.hpp").write_text("constexpr int expected = 6;\n")
    (tmp_path / "library.c").write_text("int research_probe(void) { return 6; }\n")
    run("cc", "-c", "library.c", "-o", "library.o")
    run("ar", "rcs", str(prefix / "lib/libresearch_probe.a"), "library.o")
    run("just", "research-environment-sage")
    assert executable.is_file(), (tmp_path / "builddir/meson-logs/meson-log.txt").read_text()
    run(str(executable))

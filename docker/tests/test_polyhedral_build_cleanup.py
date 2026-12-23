from pathlib import Path
import shlex
import subprocess

import pytest


def _write_program(source_dir: Path, program: str, message: str) -> None:
    source_dir.mkdir(parents=True)
    (source_dir / "main.cpp").write_text(
        "#include <iostream>\n\n"
        "int main() {\n"
        f'    std::cout << "{message}" << std::endl;\n'
        "    return 0;\n"
        "}\n",
        encoding="utf-8",
    )
    (source_dir / "Makefile").write_text(
        ".DEFAULT_GOAL := all\n"
        "CXX = g++\n"
        "CXXFLAGS = -std=c++17 -O0\n"
        f"PROGRAM = {program}\n"
        "OBJECTS = main.o\n\n"
        ".PHONY: all clean\n"
        "all: $(PROGRAM)\n\n"
        "$(PROGRAM): $(OBJECTS)\n"
        "\t$(CXX) $(OBJECTS) -o $@\n\n"
        "main.o: main.cpp\n"
        "\t$(CXX) $(CXXFLAGS) -c $< -o $@\n\n"
        "clean:\n"
        "\trm -f $(PROGRAM) $(OBJECTS)\n",
        encoding="utf-8",
    )


def _regular_file_names(directory: Path) -> list[str]:
    return sorted(path.name for path in directory.iterdir() if path.is_file())


def test_polyhedral_objects_are_removed_after_programs_are_installed(
    tmp_path: Path,
) -> None:
    polyhedral_root = tmp_path / "repos/polyhedral_common"
    indefinite_dir = polyhedral_root / "src_indefinite"
    spectra_dir = polyhedral_root / "src_spectra"
    installed_bin = tmp_path / "usr/local/bin"
    installed_bin.mkdir(parents=True)
    _write_program(indefinite_dir, "INDEF_ProvisionedFixture", "indefinite-installed")
    _write_program(spectra_dir, "ComputeChromaticLowerBounds", "spectra-installed")
    expected_outputs = {
        "INDEF_ProvisionedFixture": "indefinite-installed\n",
        "ComputeChromaticLowerBounds": "spectra-installed\n",
    }

    script = (
        Path(__file__).resolve().parents[1] / "provision-math-packages.sh"
    ).read_text(encoding="utf-8")
    block_start = "for source_dir in src_indefinite src_spectra; do\n"
    block_end = "for package in kbmag caratinterface; do\n"
    start = script.index(block_start)
    end = script.index(block_end, start)
    production_block = script[start:end]
    relocated_block = production_block.replace(
        "/repos/polyhedral_common", shlex.quote(str(polyhedral_root))
    ).replace("/usr/local/bin", shlex.quote(str(installed_bin)))
    subprocess.run(
        ["bash", "-e", "-u", "-o", "pipefail", "-c", relocated_block],
        cwd=tmp_path,
        check=True,
    )

    assert _regular_file_names(installed_bin) == sorted(expected_outputs)
    for program, expected_stdout in expected_outputs.items():
        installed = subprocess.run(
            [str(installed_bin / program)],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=True,
        )
        assert installed.stdout == expected_stdout

    for source_dir in (indefinite_dir, spectra_dir):
        assert _regular_file_names(source_dir) == ["Makefile", "main.cpp"]


def test_failed_polyhedral_object_scan_stops_the_build(tmp_path: Path) -> None:
    spectra_dir = tmp_path / "src_spectra"
    nonexistent_indefinite = tmp_path / "nonexistent_indefinite"
    _write_program(spectra_dir, "ComputeChromaticLowerBounds", "spectra-installed")
    dockerfile = (
        Path(__file__).resolve().parents[1] / "research-environment.Dockerfile"
    ).read_text(encoding="utf-8")
    guard = next(
        line.removeprefix("RUN ")
        for line in dockerfile.splitlines()
        if "polyhedral_common/src_indefinite" in line and "-print -quit" in line
    )
    guard = guard.replace(
        "/repos/polyhedral_common/src_indefinite",
        shlex.quote(str(nonexistent_indefinite)),
    ).replace("/repos/polyhedral_common/src_spectra", shlex.quote(str(spectra_dir)))

    with pytest.raises(subprocess.CalledProcessError) as failure:
        subprocess.run(
            ["bash", "-e", "-u", "-o", "pipefail", "-c", guard],
            cwd=tmp_path,
            check=True,
            capture_output=True,
            text=True,
        )
    assert failure.value.returncode != 0

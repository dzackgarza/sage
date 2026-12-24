from __future__ import annotations

import math
import subprocess
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


def run(*command: str, stdin: str | None = None) -> str:
    result = subprocess.run(
        command,
        input=stdin,
        text=True,
        capture_output=True,
        check=True,
        timeout=60,
    )
    return result.stdout + result.stderr


def test_z3() -> None:
    from z3 import Int, Solver, sat

    x = Int("x")
    solver = Solver()
    solver.add(x + 1 == 2)
    assert solver.check() == sat
    assert solver.model()[x] == 1


def test_fricas() -> None:
    output = run("fricas", "-nosman", stdin="2^100\n)quit\n")
    assert "1267650600228229401496703205376" in output


def test_maxima() -> None:
    output = run("maxima", "--very-quiet", "-r", "factor(x^2-1);")
    assert "(x-1)(x+1)" in output.replace(" ", "")


def test_admcycles() -> None:
    from admcycles import kappaclass
    from sage.all import QQ

    assert kappaclass(1, 1, 1).evaluate() == QQ(1) / 24


def test_r_packages() -> None:
    expression = (
        "library(forecast); library(tidyverse); "
        "stopifnot(forecast::meanf(1:10, h=1)$mean[1] == 5.5); "
        "stopifnot(dplyr::summarise(data.frame(x=1:10), value=mean(x))$value == 5.5)"
    )
    run("Rscript", "--vanilla", "-e", expression)


def test_ore_algebra() -> None:
    from ore_algebra import OreAlgebra
    from sage.all import PolynomialRing, QQ

    ring = PolynomialRing(QQ, "x")
    x = ring.gen()
    algebra = OreAlgebra(ring, "Dx")
    derivative = algebra.gen()
    assert derivative * x - x * derivative == algebra.one()


def test_gap3_chevie() -> None:
    output = run(
        "gap3", "-q", stdin='W:=CoxeterGroup("A",2); Print(Size(W),"\\n"); quit;\n'
    )
    assert "6" in output


def test_sirocco() -> None:
    from sage.libs.sirocco import contpath

    values = list(
        map(
            float,
            [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        )
    )
    path = contpath(2, values, 0.0, 0.0)
    assert math.isclose(path[-1][0], 1.0)
    assert math.isclose(path[-1][1], -1.0)
    assert math.isclose(path[-1][2], 0.0)


def test_kbmag() -> None:
    output = run(
        "gap", "-q", "-r", stdin='Print(LoadPackage("kbmag"),"\\n"); QUIT_GAP(0);\n'
    )
    assert "true" in output


def test_carat_interface() -> None:
    program = (
        'G := Group([[[-1,0,0],[0,-1,0],[0,0,1]],'
        '[[-1,0,0],[0,1,0],[0,0,-1]],'
        '[[0,1,0],[0,0,1],[1,0,0]],'
        '[[0,1,0],[1,0,0],[0,0,1]]]); '
        'Print(Size(BravaisGroup(G)),"\\n"); QUIT_GAP(0);\n'
    )
    output = run("gap", "-q", "-r", stdin=program)
    assert "48" in output


def test_nauty() -> None:
    from sage.all import graphs

    assert len(list(graphs.nauty_geng("3"))) == 4


def test_nauty_runs_without_avx512() -> None:
    assert "%zmm" not in run("objdump", "-d", "--no-show-raw-insn", "/sage/.venv/bin/geng")


def test_octave() -> None:
    run("octave", "--no-gui", "--quiet", "--eval", "A=[1 2;3 4]; assert(det(A) == -2);")


def test_cbc(tmp_path: Path) -> None:
    model = tmp_path / "model.lp"
    model.write_text(
        "Maximize\n obj: x + y\nSubject To\n c1: x + y <= 1\nBinary\n x\n y\nEnd\n"
    )
    output = run("cbc", str(model), "solve")
    assert "Objective value" in output
    assert "1.00000000" in output


def test_lrcalc() -> None:
    output = run("lrcalc", "mult", "2", "1", "-", "2", "1")
    assert "(3,2,1)" in output
    assert "(4,2)" in output


def test_schubmult() -> None:
    output = run("schubmult", "1", "3", "2", "-", "1", "3", "2")
    assert "(2,3,1)" in output
    assert "(1,4,2,3)" in output


def test_libsemigroups() -> None:
    assert run("pkg-config", "--modversion", "libsemigroups").strip() == "3.6.1"


def test_mcqd() -> None:
    from sage.all import graphs

    assert graphs.PetersenGraph().clique_number(algorithm="mcqd") == 2


def test_treedec() -> None:
    from sage.all import graphs

    assert graphs.PetersenGraph().treewidth(algorithm="tdlib") == 4


def test_shared_meataxe() -> None:
    from sage.all import GF, MatrixSpace

    space = MatrixSpace(GF(4), 2, implementation="meataxe")
    matrix = space([1, 1, 0, 1])
    assert matrix.determinant() == 1


def test_elliptic_curve_databases() -> None:
    from sage.all import EllipticCurve, elliptic_curves

    assert EllipticCurve([0, 0, 1, -1, 0]).rank() == 1
    assert EllipticCurve("11a1").torsion_order() == 5
    assert elliptic_curves.rank(3, n=1)[0].conductor() == 5077


def test_knotinfo() -> None:
    from sage.all import KnotInfo

    assert KnotInfo.K3_1.braid_index() == 2


def test_polyhedral_common(tmp_path: Path) -> None:
    graph = tmp_path / "triangle.adj"
    graph.write_text("3\n2 1 2\n2 0 2\n2 0 1\n")
    output = run("ComputeChromaticLowerBounds", str(graph))
    assert "BestLowerBound=3" in output


def test_gurobi_cli() -> None:
    assert "Gurobi Optimizer version" in run("gurobi_cl", "--version")


def test_gurobi() -> None:
    import gurobipy as gp

    model = gp.Model()
    x = model.addVar(vtype=gp.GRB.BINARY)
    y = model.addVar(vtype=gp.GRB.BINARY)
    model.setObjective(x + y, gp.GRB.MAXIMIZE)
    model.addConstr(x + y <= 1)
    model.optimize()
    assert model.ObjVal == 1

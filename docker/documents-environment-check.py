"""Check the documents image by building the kinds of document its consumers build."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

config = Path(os.environ["PANDOC_DIR"])
revision = subprocess.run(
    ["git", "-C", str(config), "rev-parse", "HEAD"], capture_output=True, text=True, check=True,
).stdout.strip()
print(f"pandoc-config {revision} at {config}")

tools = [
    "git", "just", "uv", "python3", "pandoc", "pandoc-crossref", "lualatex", "pdflatex",
    "latexmk", "latexrun", "biber", "make4ht", "context", "pdf2svg", "rsvg-convert",
    "pdfinfo", "pdftotext", "pdftoppm", "dot", "parallel", "trash",
]
absent = [tool for tool in tools if shutil.which(tool) is None]
assert not absent, f"the image carries no {absent}"

environment = os.environ | {
    "TEXINPUTS": f".:{config}/styles//:{config}/figures:{config}/config//:",
}


def run(*command: str) -> str:
    result = subprocess.run(
        command, env=environment, capture_output=True, text=True, check=False, timeout=300,
    )
    if result.returncode != 0:
        raise SystemExit(
            f"{command[0]} failed (exit {result.returncode}):\n"
            f"{result.stdout[-6000:]}{result.stderr[-6000:]}"
        )
    return result.stdout


FIGURE = r"""\begin{tikzcd}
X \arrow[r, "f"] & Y
\end{tikzcd}
"""

PAPER = r"""---
title: Check
---

::: {.theorem title="Torelli" #thm:torelli}
A K3 surface is determined by its period.
:::

$$ x^2 = -2 $$ {#eq:root}

See @eq:root and [@Fri84].
"""

BIBLIOGRAPHY = r"""@article{Fri84,
  author = {Friedman, Robert},
  title = {A new proof of the global {Torelli} theorem for {K3} surfaces},
  journal = {Annals of Mathematics},
  volume = {120},
  year = {1984},
  pages = {237--269}
}
"""

with tempfile.TemporaryDirectory() as directory:
    os.chdir(directory)
    environment["FIGURES_DIR"] = f"{directory}/figures"

    # A flashcard or a page: a TikZ block becomes an SVG through lualatex and pdf2svg.
    Path("card.md").write_text(FIGURE, encoding="utf-8")
    page = run("pandoc", "card.md", "--from=markdown+raw_tex", "--to=html", f"--lua-filter={config}/filters/tikzcd.lua")
    assert "svg" in page and "tikzcd}" not in page, page
    figures = [path for path in Path(directory).rglob("*.svg") if "<svg" in path.read_text(encoding="utf-8")]
    assert figures or "<svg" in page, page
    print("tikzcd.lua: a TikZ diagram is an SVG")

    # A paper: cross-references, theorem environments and biblatex through latexmk.
    Path("paper.md").write_text(PAPER, encoding="utf-8")
    Path("references.bib").write_text(BIBLIOGRAPHY, encoding="utf-8")
    run(
        "pandoc", "paper.md", "--from=markdown+tex_math_single_backslash",
        f"--lua-filter={config}/filters/include.lua", "--filter=pandoc-crossref",
        f"--lua-filter={config}/filters/convert_amsthm_envs.lua",
        f"--template={config}/templates/research_paper.tex",
        "--biblatex", "--bibliography=references.bib",
        "--pdf-engine=latexmk", "--pdf-engine-opt=-pdf", "-o", "paper.pdf",
    )
    text = " ".join(run("pdftotext", "paper.pdf", "-").split())
    for part in ("Torelli", "determined by its period", "eq. 1", "Friedman"):
        assert part in text.replace("\u00a0", " "), (part, text)
    assert "??" not in text, text
    print("research_paper.tex: a theorem, a reference and a citation are typeset")

    # LuaLaTeX with the packages of the sites, through latexrun.
    Path("fonts.tex").write_text(
        "\\documentclass{article}\\usepackage{ebgaramond,luahyperbolic,tikz}"
        "\\begin{document}Garamond\\end{document}\n",
        encoding="utf-8",
    )
    run("latexrun", "--latex-cmd", "lualatex", "fonts.tex")
    assert "Garamond" in run("pdftotext", "fonts.pdf", "-")
    assert "EBGaramond" in run("pdffonts", "fonts.pdf")
    print("latexrun: LuaLaTeX sets EB Garamond with luahyperbolic loaded")

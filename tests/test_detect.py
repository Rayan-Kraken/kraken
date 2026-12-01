from pathlib import Path

import pytest
from detect import DetectionError, detect, main

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def make(root: Path, *files: str) -> Path:
    for f in files:
        path = root / f
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")
    return root


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        (["requirements.txt", "app/main.py"], "python"),
        (["dbt_project.yml"], "dbt"),
        (["dbt_project.yml", "requirements.txt"], "dbt"),
        (["main.ipynb"], "notebook"),
        (["main.ipynb", "requirements.txt"], "notebook"),
    ],
)
def test_detects_each_type(tmp_path, files, expected):
    assert detect(make(tmp_path, *files)) == expected


def test_no_type_is_an_explicit_error(tmp_path):
    with pytest.raises(DetectionError, match="aucun type"):
        detect(make(tmp_path, "README.md"))


def test_python_needs_both_markers(tmp_path):
    with pytest.raises(DetectionError, match="aucun type"):
        detect(make(tmp_path, "requirements.txt"))


def test_several_types_is_an_explicit_error(tmp_path):
    with pytest.raises(DetectionError, match="plusieurs types.*python, notebook"):
        detect(make(tmp_path, "requirements.txt", "app/main.py", "main.ipynb"))


def test_missing_folder(tmp_path):
    with pytest.raises(DetectionError, match="introuvable"):
        detect(tmp_path / "absent")


@pytest.mark.parametrize("job_type", ["python", "dbt", "notebook"])
def test_examples_are_detected(job_type):
    assert detect(EXAMPLES / f"{job_type}-job") == job_type


def test_cli_writes_github_output(tmp_path, monkeypatch, capsys):
    out = tmp_path / "gh_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    assert main([str(make(tmp_path / "job", "dbt_project.yml"))]) == 0
    assert capsys.readouterr().out.strip() == "dbt"
    assert out.read_text() == "type=dbt\n"


def test_cli_exit_code_on_error(tmp_path, capsys):
    assert main([str(tmp_path)]) == 1
    assert "ERREUR" in capsys.readouterr().err

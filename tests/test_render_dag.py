import ast

import pytest
from render_dag import ManifestError, load_manifest, main, render

SHA = "a" * 40
IMAGE = "ghcr.io/org/job@sha256:" + "b" * 64


def write(tmp_path, content: str):
    path = tmp_path / "kraken.yml"
    path.write_text(content, encoding="utf-8")
    return path


def test_defaults_are_applied(tmp_path):
    m = load_manifest(write(tmp_path, 'schedule: "0 6 * * *"\n'))
    assert m == {"schedule": "0 6 * * *", "retries": 0, "retry_delay_minutes": 5,
                 "timeout_minutes": 60, "env": {}}


def test_no_upper_bound(tmp_path):
    # Sujet : retries >= 0, durées > 0, sans maximum.
    m = load_manifest(write(tmp_path, 'schedule: "0 6 * * *"\nretries: 12\n'
                                      'retry_delay_minutes: 2000\ntimeout_minutes: 1500\n'))
    assert (m["retries"], m["retry_delay_minutes"], m["timeout_minutes"]) == (12, 2000, 1500)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("retries: 2\n", "schedule"),
        ('schedule: "0 6 * *"\n', "schedule"),
        ('schedule: "tous les jours à 6h"\n', "schedule invalide"),
        ('schedule: "0 25 * * *"\n', "hors de 0-23"),
        ('schedule: "61 6 * * *"\n', "hors de 0-59"),
        ('schedule: "0 6 * * *"\ntimeout_minutes: 0\n',
         "timeout_minutes doit être un entier >= 1 (reçu 0)"),
        ('schedule: "0 6 * * *"\nretries: "deux"\n', "retries"),
        ('schedule: "0 6 * * *"\nfoo: 1\n', "foo"),
        ('schedule: "0 6 * * *"\nenv:\n  bad-name: x\n', "bad-name"),
    ],
)
def test_invalid_manifests(tmp_path, content, message):
    with pytest.raises(ManifestError, match=message.replace("(", r"\(").replace(")", r"\)")):
        load_manifest(write(tmp_path, content))


def test_missing_manifest(tmp_path):
    with pytest.raises(ManifestError, match="introuvable"):
        load_manifest(tmp_path / "kraken.yml")


def test_rendered_dag_is_valid_python_with_manifest_values(tmp_path):
    m = load_manifest(write(tmp_path, 'schedule: "30 7 * * *"\nretries: 3\n'
                                      'env:\n  SOURCE_URL: data/x.csv\n'))
    code = render(m, job="kraken-bootstrap", job_type="python", image=IMAGE,
                  commit=SHA, source="https://github.com/org/kraken-bootstrap", env="dev")
    ast.parse(code)
    assert "dag_id='kraken-bootstrap-dev'" in code
    assert "schedule='30 7 * * *'" in code
    assert '"retries": 3' in code
    assert f"image='{IMAGE}'" in code
    assert f"'commit:{SHA}'" in code
    assert "{'SOURCE_URL': 'data/x.csv'}" in code


def test_cli_writes_dag_per_environment(tmp_path):
    manifest = write(tmp_path, 'schedule: "0 6 * * *"\n')
    args = ["--manifest", str(manifest), "--job", "job", "--type", "python",
            "--image", IMAGE, "--commit", SHA, "--output-dir", str(tmp_path / "dags")]
    assert main([*args, "--env", "prod"]) == 0
    assert (tmp_path / "dags" / "prod" / "job-prod.py").is_file()


@pytest.mark.parametrize(
    ("option", "value"),
    [("--image", "ghcr.io/org/job:latest"), ("--commit", "abc"), ("--job", "Job")],
)
def test_cli_rejects_untraceable_inputs(tmp_path, capsys, option, value):
    manifest = write(tmp_path, 'schedule: "0 6 * * *"\n')
    args = {"--manifest": str(manifest), "--job": "job", "--type": "python",
            "--image": IMAGE, "--commit": SHA, "--output-dir": str(tmp_path)}
    args[option] = value
    assert main([x for kv in args.items() for x in kv]) == 1
    assert "ERREUR" in capsys.readouterr().err


def test_check_mode(tmp_path, capsys):
    assert main(["--check", str(write(tmp_path, 'schedule: "@daily"\n'))]) == 0
    assert "OK" in capsys.readouterr().out

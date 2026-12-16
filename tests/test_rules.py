import json
import sys
from pathlib import Path
from textwrap import dedent

import pytest
from click.testing import CliRunner

from airflow_antipattern import checker
from airflow_antipattern.checker import check_file, check_source, run_ruff_check
from airflow_antipattern.cli import cli

EXAMPLES = Path(__file__).parent.parent / "examples"


def findings(src, **kw):
    return {f.code: f for f in check_source(dedent(src), Path("dag.py"), **kw)}


def codes(src, **kw):
    return set(findings(src, **kw))


def big_body(n=30, indent="    "):
    return "\n".join(f"{indent}x{i} = {i}" for i in range(n))


# ── Top-level code ────────────────────────────────────────────────────────

def test_tlc001_module_level_db_call():
    assert "TLC001" in codes('conn = psycopg2.connect("x")\n')


def test_tlc001_ignores_call_inside_function():
    assert "TLC001" not in codes('def f():\n    conn = psycopg2.connect("x")\n')


def test_tlc002_heavy_import_at_top():
    assert "TLC002" in codes("import pandas as pd\n")


def test_tlc002_ignores_import_inside_function():
    assert "TLC002" not in codes("def f():\n    import pandas as pd\n")


def test_tlc003_module_level_http_call():
    f = findings('config = requests.get("https://x").json()\n')
    assert f["TLC003"].line_numbers == [1]


def test_tlc003_ignores_call_inside_function():
    assert "TLC003" not in codes('def f(**context):\n    requests.post("https://x")\n')


# ── Retries ───────────────────────────────────────────────────────────────

def test_ret001_operator_without_retries():
    assert "RET001" in codes('t = PythonOperator(task_id="a", python_callable=f)\n')


def test_ret001_operator_with_retries():
    src = """\
    t = PythonOperator(
        task_id="a",
        retries=2,
        retry_delay=timedelta(minutes=1),
    )
    """
    assert "RET001" not in codes(src)


def test_ret001_default_args_retries_covers_all():
    src = """\
    default_args = {"retries": 3, "retry_delay": timedelta(minutes=5)}
    t = PythonOperator(task_id="a", python_callable=f)
    """
    assert "RET001" not in codes(src)


def test_ret001_default_args_dict_call_covers_all():
    src = """\
    default_args = dict(retries=3, retry_delay=timedelta(minutes=5))
    t = PythonOperator(task_id="a", python_callable=f)
    """
    assert "RET001" not in codes(src)


def test_ret001_default_args_multiline_dict_call_with_nested_parens():
    src = """\
    default_args = dict(
        owner="data",
        retry_delay=timedelta(minutes=5),
        retries=3,
    )
    t = PythonOperator(task_id="a", python_callable=f)
    """
    assert "RET001" not in codes(src)


def test_ret001_dict_call_without_retries_still_flags():
    src = """\
    default_args = dict(owner="data")
    t = PythonOperator(task_id="a", python_callable=f)
    """
    assert "RET001" in codes(src)


def test_ret001_is_per_operator():
    src = """\
    a = PythonOperator(
        task_id="a",
    )
    b = PythonOperator(
        task_id="b",
        retries=3,
        retry_delay=timedelta(minutes=1),
    )
    """
    assert findings(src)["RET001"].line_numbers == [1]


def test_ret002_retries_without_delay():
    assert "RET002" in codes("t = BashOperator(task_id='a', retries=3)\n")


def test_ret002_retries_with_delay():
    src = "t = BashOperator(task_id='a', retries=3, retry_delay=timedelta(minutes=1))\n"
    assert "RET002" not in codes(src)


def test_ret002_not_suppressed_by_comment():
    src = "t = BashOperator(task_id='a', retries=3)  # no retry_delay here\n"
    assert "RET002" in codes(src)


# ── Hardcoding ────────────────────────────────────────────────────────────

def test_hdc001_password_kwarg():
    assert "HDC001" in codes('hook = PostgresHook(password="sup3rs3cr3t")\n')


def test_hdc001_credentials_in_url():
    assert "HDC001" in codes('URL = "postgresql://admin:pass123@db:5432/x"\n')


def test_hdc001_conn_id_is_fine():
    assert "HDC001" not in codes('hook = PostgresHook(postgres_conn_id="pg")\n')


def test_hdc002_datetime_now():
    assert "HDC002" in codes("with DAG('d', start_date=datetime.now(), catchup=False) as dag:\n    a >> b\n")


def test_hdc002_fixed_date():
    assert "HDC002" not in codes("start_date=datetime(2024, 1, 1)\n")


def test_hdc003_absolute_path():
    assert "HDC003" in codes('path = "/home/airflow/data/in.csv"\n')


def test_hdc003_variable_is_fine():
    assert "HDC003" not in codes('path = Variable.get("in_path")\n')


# ── Dependencies ──────────────────────────────────────────────────────────

def test_dep001_no_dependencies():
    src = """\
    with DAG("d", catchup=False) as dag:
        a = EmptyOperator(task_id="a")
        b = EmptyOperator(task_id="b")
    """
    assert "DEP001" in codes(src)


def test_dep001_with_dependencies():
    src = """\
    with DAG("d", catchup=False) as dag:
        a >> b
    """
    assert "DEP001" not in codes(src)


def test_dep001_not_suppressed_by_comment():
    src = """\
    with DAG("d", catchup=False) as dag:
        a = EmptyOperator(task_id="a")
        # no >> between tasks
    """
    assert "DEP001" in codes(src)


def test_dep001_skips_taskflow_dag():
    src = """\
    @dag(schedule="@daily", catchup=False)
    def pipeline():
        load(transform(extract()))
    """
    assert "DEP001" not in codes(src)


def test_dep002_catchup_not_set():
    f = findings('with DAG("d") as dag:\n    a >> b\n')
    assert f["DEP002"].severity == "low"


def test_dep002_catchup_set():
    assert "DEP002" not in codes('with DAG("d", catchup=False) as dag:\n    a >> b\n')


def test_dep002_dag_decorator():
    assert "DEP002" in codes('@dag(schedule="@daily")\ndef p():\n    a >> b\n')


# ── Atomicity ─────────────────────────────────────────────────────────────

def test_ato001_large_context_function():
    src = "def etl(**context):\n" + big_body() + "\n"
    assert findings(src)["ATO001"].line_numbers == [1]


def test_ato001_small_function():
    src = "def etl(**context):\n" + big_body(5) + "\n"
    assert "ATO001" not in codes(src)


def test_ato001_large_taskflow_function():
    src = "@dag()\ndef p():\n    @task\n    def etl():\n" + big_body(indent="        ") + "\n"
    assert findings(src)["ATO001"].line_numbers == [4]


def test_ato002_loop_without_taskgroup():
    src = """\
    for item in items:
        t = PythonOperator(task_id=f"p_{item}", python_callable=f)
    """
    assert findings(src)["ATO002"].line_numbers == [1]


def test_ato002_loop_inside_taskgroup():
    src = """\
    with TaskGroup("g") as g:
        for item in items:
            t = PythonOperator(task_id=f"p_{item}", python_callable=f)
    """
    assert "ATO002" not in codes(src)


# ── noqa & robustness ─────────────────────────────────────────────────────

def test_noqa_with_code_suppresses():
    assert "TLC001" not in codes('conn = psycopg2.connect("x")  # noqa: TLC001\n')


def test_noqa_with_other_code_does_not_suppress():
    assert "TLC001" in codes('conn = psycopg2.connect("x")  # noqa: HDC001\n')


def test_bare_noqa_suppresses_all():
    assert codes('conn = psycopg2.connect(password="hunter22")  # noqa\n') == set()


def test_syntax_error_does_not_crash():
    assert "TLC001" in codes('conn = psycopg2.connect("x"\n')


# ── Examples & CLI ────────────────────────────────────────────────────────

def test_bad_example_triggers_expected_rules():
    got = {f.code for f in check_file(EXAMPLES / "bad_dag.py")}
    assert got == {
        "TLC001", "TLC002", "TLC003", "RET001", "RET002",
        "HDC001", "HDC002", "HDC003", "DEP001", "DEP002",
    }


def test_good_example_is_clean():
    assert check_file(EXAMPLES / "good_dag.py") == []


def test_airflow2_example_has_no_antipatterns():
    assert check_file(EXAMPLES / "airflow2_dag.py") == []


def test_cli_json_with_no_findings_is_valid_json():
    result = CliRunner().invoke(cli, ["check", str(EXAMPLES / "good_dag.py"), "-o", "json"])
    assert result.exit_code == 0
    assert json.loads(result.output) == []


def test_cli_exits_1_on_high_findings():
    result = CliRunner().invoke(cli, ["check", str(EXAMPLES / "bad_dag.py")])
    assert result.exit_code == 1


# ── Ruff (AIR3) ───────────────────────────────────────────────────────────

needs_ruff = pytest.mark.skipif(checker._find_ruff() is None, reason="ruff not installed")


@needs_ruff
def test_ruff_reads_source_from_stdin():
    src = 'from airflow import DAG\nwith DAG("d", schedule_interval="@daily") as dag:\n    pass\n'
    issues = {i.code: i for i in run_ruff_check(src)}
    assert issues["AIR301"].line == 2
    assert "schedule" in issues["AIR301"].fix


@needs_ruff
def test_ruff_clean_source():
    assert run_ruff_check((EXAMPLES / "good_dag.py").read_text()) == []


@needs_ruff
def test_ruff_flags_airflow2_example():
    codes = {i.code for i in run_ruff_check((EXAMPLES / "airflow2_dag.py").read_text())}
    assert codes == {"AIR301", "AIR302", "AIR311", "AIR312"}


def test_ruff_missing_raises(monkeypatch):
    monkeypatch.setattr(checker, "_find_ruff", lambda: None)
    with pytest.raises(RuntimeError, match="ruff not found"):
        run_ruff_check("x = 1\n")


@pytest.mark.skipif(not (Path(sys.executable).parent / "ruff").exists(), reason="ruff not in this venv")
def test_ruff_found_beside_interpreter_without_path(monkeypatch):
    monkeypatch.setenv("PATH", "")
    assert run_ruff_check((EXAMPLES / "good_dag.py").read_text()) == []

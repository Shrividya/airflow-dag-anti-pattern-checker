"""Airflow 2-style DAG — no anti-patterns, but needs migrating to Airflow 3.

Run the Ruff (AIR3) check on it to see what to change.
"""

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.dummy import DummyOperator
from airflow.operators.python import PythonOperator

default_args = {
    "retries": 3,
    "retry_delay": timedelta(minutes=5),
}


def report(**context):
    print(f"Run for {context['logical_date']}")


with DAG(
    "orders_report_af2",
    start_date=datetime(2024, 1, 1),
    schedule_interval="@daily",
    catchup=False,
    default_args=default_args,
) as dag:
    start = DummyOperator(task_id="start")
    send = PythonOperator(task_id="report", python_callable=report)

    start >> send

"""Deploy on the GKE Airflow installation with the Aster worker image.

No Temporal connection is required. Leases/fencing in the Memory repository
remain authoritative even when DAG retries or overlapping ticks occur.
"""
from datetime import datetime,timezone
from airflow import DAG
from airflow.providers.cncf.kubernetes.operators.pod import KubernetesPodOperator
from airflow.providers.cncf.kubernetes.secret import Secret

with DAG('aster_memory_learning',schedule='*/5 * * * *',
         start_date=datetime(2026,1,1,tzinfo=timezone.utc),catchup=False,max_active_runs=1) as dag:
    sweep=KubernetesPodOperator(
        task_id='per_user_d1_then_daily_d2',name='aster-memory-sweep',namespace='aster',
        image='{{ var.value.aster_memory_worker_image }}',
        cmds=['python','-m','personal_agent.knowledge.worker'],arguments=['--sweep'],
        configmaps=['aster-memory-config'],get_logs=False,is_delete_operator_pod=True,
        env_vars={'ASTER_MEMORY_ROLE':'scheduler','ASTER_MEMORY_TOKEN_FILE':'/var/run/aster-memory/token'},
        secrets=[Secret('volume','/var/run/aster-memory','aster-memory-scheduler')],
        automount_service_account_token=False)

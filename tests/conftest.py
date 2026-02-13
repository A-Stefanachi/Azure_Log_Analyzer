"""Shared test fixtures for sample DataFrames and YAML configs."""

from pathlib import Path

import pandas as pd
import pytest

from log_analyzer.classes import (
    ColumnMapping,
    IdentityRulesConfig,
    SLAConfig,
    SourceConfig,
)

# ---------- ADF Fixtures ----------

ADF_CSV_HEADER = (
    'TenantId,SourceSystem,"TimeGenerated [UTC]",ResourceId,OperationName,'
    "Category,CorrelationId,Level,Location,Tags,Status,UserProperties,Input,"
    'Output,ErrorCode,ErrorMessage,Annotations,EventMessage,"Start [UTC]",'
    '"End [UTC]",FailureType,PipelineName,RunId,Predecessors,Parameters,'
    'SystemParameters,Type,"_ResourceId"'
)

RESOURCE_ID = (
    "/SUBSCRIPTIONS/abc/RESOURCEGROUPS/RG-CONTOSO-ANALYTICS-PRD"
    "/PROVIDERS/MICROSOFT.DATAFACTORY/FACTORIES/contoso-adf-analytics-001-prd"
)
TAGS_JSON = '{"Owner":"TeamAlpha"}'


def _adf_row(
    pipeline: str,
    status: str,
    start: str,
    end: str,
    run_id: str,
    failure_type: str = "",
) -> dict:
    return {
        "TenantId": "tenant1",
        "SourceSystem": "Azure",
        "TimeGenerated [UTC]": end,
        "ResourceId": RESOURCE_ID,
        "OperationName": f"{pipeline} - {status}",
        "Category": "PipelineRuns",
        "CorrelationId": run_id,
        "Level": "Informational",
        "Location": "westeurope",
        "Tags": TAGS_JSON,
        "Status": status,
        "UserProperties": "{}",
        "Input": "",
        "Output": "",
        "ErrorCode": "",
        "ErrorMessage": "",
        "Annotations": "[]",
        "EventMessage": "",
        "Start [UTC]": start,
        "End [UTC]": end,
        "FailureType": failure_type,
        "PipelineName": pipeline,
        "RunId": run_id,
        "Predecessors": "[]",
        "Parameters": "{}",
        "SystemParameters": "{}",
        "Type": "ADFPipelineRun",
        "_ResourceId": RESOURCE_ID.lower(),
    }


@pytest.fixture()
def adf_sample_df() -> pd.DataFrame:
    """Small ADF DataFrame with known KPI outcomes."""
    rows = [
        _adf_row(
            "PL_A",
            "Succeeded",
            "2/1/2026, 3:50:01.000 PM",
            "2/1/2026, 3:55:01.000 PM",
            "r1",
        ),
        _adf_row(
            "PL_A",
            "Succeeded",
            "2/2/2026, 3:50:01.000 PM",
            "2/2/2026, 3:56:01.000 PM",
            "r2",
        ),
        _adf_row(
            "PL_A",
            "Failed",
            "2/3/2026, 3:50:01.000 PM",
            "2/3/2026, 3:58:01.000 PM",
            "r3",
            "UserError",
        ),
        _adf_row(
            "PL_A",
            "Succeeded",
            "2/3/2026, 4:10:01.000 PM",
            "2/3/2026, 4:15:01.000 PM",
            "r4",
        ),
        _adf_row(
            "PL_B",
            "Succeeded",
            "2/1/2026, 1:00:01.000 PM",
            "2/1/2026, 1:10:01.000 PM",
            "r5",
        ),
        _adf_row(
            "PL_B",
            "Failed",
            "2/2/2026, 1:00:01.000 PM",
            "2/2/2026, 1:05:01.000 PM",
            "r6",
            "SystemError",
        ),
        _adf_row(
            "PL_B",
            "Failed",
            "2/2/2026, 2:00:01.000 PM",
            "2/2/2026, 2:03:01.000 PM",
            "r7",
            "SystemError",
        ),
        # InProgress rows should be filtered out
        _adf_row(
            "PL_A",
            "InProgress",
            "2/4/2026, 3:50:01.000 PM",
            "1/1/1601, 12:00:00.000 AM",
            "r8",
        ),
    ]
    return pd.DataFrame(rows)


@pytest.fixture()
def adf_sample_csv(tmp_path: Path, adf_sample_df: pd.DataFrame) -> Path:
    """Write sample ADF data to a CSV file."""
    csv_path = tmp_path / "input" / "ADF_TEST.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    adf_sample_df.to_csv(csv_path, index=False)
    return csv_path


@pytest.fixture()
def adf_source_config(adf_sample_csv: Path) -> SourceConfig:
    """SourceConfig pointing at the temp ADF CSV."""
    return SourceConfig(
        source={
            "type": "adf",
            "file_pattern": str(adf_sample_csv),
            "delimiter": ",",
        },
        columns=ColumnMapping(
            timestamp="TimeGenerated [UTC]",
            timestamp_format="%m/%d/%Y, %I:%M:%S.%f %p",
            run_id="RunId",
            pipeline_name="PipelineName",
            status="Status",
            start_time="Start [UTC]",
            end_time="End [UTC]",
            resource_id="ResourceId",
            tags="Tags",
            failure_type="FailureType",
            predecessors="Predecessors",
        ),
        status_mapping={"success": ["Succeeded"], "failed": ["Failed"]},
        environment_keywords=["DEV", "PRD", "PROD", "ACC"],
        metrics=[
            "failure_rate",
            "avg_duration",
            "stddev_duration",
            "p50_duration",
            "p90_duration",
            "p99_duration",
            "executions_per_day",
            "failure_streak",
            "mttr",
            "peak_hour",
            "sla_compliance",
        ],
        sla=SLAConfig(default_minutes=60),
    )


# ---------- DBR Fixtures ----------

DBR_RESOURCE_ID = (
    "/subscriptions/abc/resourcegroups/rg-contoso-analytics-prd"
    "/providers/microsoft.databricks/workspaces/contoso-dbw-analytics-001-prd"
)


def _dbr_row(
    action: str,
    timestamp: str,
    request_params: str,
    user_agent: str = "",
    response: str = '{"statusCode":200}',
    identity: str = '{"email":"a1b2c3d4-e5f6-7890-abcd-ef1234567890"}',
) -> dict:
    return {
        "TenantId": "tenant1",
        "TimeGenerated [UTC]": timestamp,
        "OperationName": f"Microsoft.Databricks/jobs/{action}",
        "OperationVersion": "1.0.0",
        "Category": "jobs",
        "Identity": identity,
        "SourceIPAddress": "10.0.0.1",
        "LogId": "log1",
        "ServiceName": "jobs",
        "UserAgent": user_agent,
        "SessionId": "",
        "ActionName": action,
        "RequestId": "req1",
        "Response": response,
        "RequestParams": request_params,
        "SourceSystem": "Azure",
        "Type": "DatabricksJobs",
        "_ResourceId": DBR_RESOURCE_ID,
    }


@pytest.fixture()
def dbr_sample_df() -> pd.DataFrame:
    """Small DBR DataFrame with known outcomes."""
    rows = [
        # Job 1: ADF-triggered, submit + start + succeeded (interactive cluster)
        _dbr_row(
            "submitRun",
            "2/4/2026, 5:50:00.000 AM",
            '{"runId":"100","jobId":"J1","run_name":"ADF_factory_PL_LOAD_abc","notebookPath":"/jobs/nb1","clusterId":"c1","taskKey":"tk1","jobClusterType":"existing"}',
            user_agent="AzureDataFactory",
        ),
        _dbr_row(
            "runStart",
            "2/4/2026, 5:50:10.000 AM",
            '{"runId":"100","jobId":"J1","idInJob":"100","notebookPath":"/jobs/nb1","clusterId":"c1","taskKey":"tk1","jobClusterType":"existing"}',
        ),
        _dbr_row(
            "runSucceeded",
            "2/4/2026, 6:00:00.000 AM",
            '{"runId":"100","jobId":"J1","idInJob":"100","clusterId":"c1","taskKey":"tk1"}',
        ),
        # Job 1 second run: failed (interactive cluster)
        _dbr_row(
            "submitRun",
            "2/5/2026, 5:50:00.000 AM",
            '{"runId":"101","jobId":"J1","run_name":"ADF_factory_PL_LOAD_def","notebookPath":"/jobs/nb1","clusterId":"c1","taskKey":"tk2","jobClusterType":"existing"}',
            user_agent="AzureDataFactory",
        ),
        _dbr_row(
            "runStart",
            "2/5/2026, 5:50:05.000 AM",
            '{"runId":"101","jobId":"J1","idInJob":"101","notebookPath":"/jobs/nb1","clusterId":"c1","taskKey":"tk2","jobClusterType":"existing"}',
        ),
        _dbr_row(
            "runFailed",
            "2/5/2026, 5:55:00.000 AM",
            '{"runId":"101","jobId":"J1","idInJob":"101","clusterId":"c1","taskKey":"tk2"}',
        ),
        # Job 2: Databricks native scheduled (job cluster)
        _dbr_row(
            "runStart",
            "2/4/2026, 8:00:00.000 AM",
            '{"runId":"200","jobId":"J2","idInJob":"200","notebookPath":"/scheduled/etl","clusterId":"c2","taskKey":"","jobClusterType":"new"}',
        ),
        _dbr_row(
            "runSucceeded",
            "2/4/2026, 8:30:00.000 AM",
            '{"runId":"200","jobId":"J2","idInJob":"200","clusterId":"c2","taskKey":""}',
        ),
        # WebUI manual run (should be filtered out by trigger_rules)
        _dbr_row(
            "runStart",
            "2/4/2026, 9:00:00.000 AM",
            '{"runId":"300","jobId":"J3","idInJob":"300","notebookPath":"/adhoc/test","clusterId":"c3","taskKey":"","jobClusterType":"existing"}',
            user_agent="Mozilla/5.0",
        ),
        _dbr_row(
            "runSucceeded",
            "2/4/2026, 9:05:00.000 AM",
            '{"runId":"300","jobId":"J3","idInJob":"300","clusterId":"c3","taskKey":""}',
            user_agent="Mozilla/5.0",
        ),
        # User-initiated run (should be filtered out by identity_rules)
        _dbr_row(
            "runStart",
            "2/4/2026, 10:00:00.000 AM",
            '{"runId":"400","jobId":"J4","idInJob":"400","notebookPath":"/users/john/explore","clusterId":"c4","taskKey":"","jobClusterType":"existing"}',
            identity='{"email":"john.doe@company.com"}',
        ),
        _dbr_row(
            "runSucceeded",
            "2/4/2026, 10:15:00.000 AM",
            '{"runId":"400","jobId":"J4","idInJob":"400","clusterId":"c4","taskKey":""}',
            identity='{"email":"john.doe@company.com"}',
        ),
        # Unnamed job — no notebook path, only numeric JobId (should be filtered)
        _dbr_row(
            "runStart",
            "2/4/2026, 11:00:00.000 AM",
            '{"runId":"500","jobId":"9876543210","idInJob":"500","clusterId":"c5","taskKey":"","jobClusterType":"new"}',
        ),
        _dbr_row(
            "runSucceeded",
            "2/4/2026, 11:20:00.000 AM",
            '{"runId":"500","jobId":"9876543210","idInJob":"500","clusterId":"c5","taskKey":""}',
        ),
    ]
    return pd.DataFrame(rows)


@pytest.fixture()
def dbr_sample_csv(tmp_path: Path, dbr_sample_df: pd.DataFrame) -> Path:
    """Write sample DBR data to a CSV file."""
    csv_path = tmp_path / "input" / "DBR_TEST.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    dbr_sample_df.to_csv(csv_path, index=False)
    return csv_path


@pytest.fixture()
def dbr_source_config(dbr_sample_csv: Path) -> SourceConfig:
    """SourceConfig pointing at the temp DBR CSV."""
    return SourceConfig(
        source={
            "type": "dbr",
            "file_pattern": str(dbr_sample_csv),
            "delimiter": ",",
        },
        columns=ColumnMapping(
            timestamp="TimeGenerated [UTC]",
            timestamp_format="%m/%d/%Y, %I:%M:%S.%f %p",
            resource_id="_ResourceId",
            request_params="RequestParams",
            action_name="ActionName",
            user_agent="UserAgent",
        ),
        status_mapping={},
        environment_keywords=["DEV", "PRD", "PROD", "ACC"],
        metrics=[
            "failure_rate",
            "avg_duration",
            "stddev_duration",
            "p50_duration",
            "p90_duration",
            "p99_duration",
            "executions_per_day",
            "failure_streak",
            "mttr",
            "peak_hour",
            "sla_compliance",
        ],
        sla=SLAConfig(default_minutes=90),
        action_mapping={
            "start": "runStart",
            "success": "runSucceeded",
            "failed": "runFailed",
            "submit": "submitRun",
        },
        trigger_rules={
            "exclude": ["WebUI"],
            "adf_identifier": "AzureDataFactory",
            "adf_run_prefix": "ADF_",
            "exclude_unnamed_jobs": True,
        },
        identity_rules=IdentityRulesConfig(),
    )

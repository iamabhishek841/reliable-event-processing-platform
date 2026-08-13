from __future__ import annotations

from aws_cdk import (
    Duration,
    RemovalPolicy,
    Stack,
)
from aws_cdk import (
    aws_apigateway as apigw,
)
from aws_cdk import (
    aws_cloudwatch as cloudwatch,
)
from aws_cdk import (
    aws_dynamodb as dynamodb,
)
from aws_cdk import (
    aws_events as events,
)
from aws_cdk import (
    aws_iam as iam,
)
from aws_cdk import (
    aws_lambda as lambda_,
)
from aws_cdk import (
    aws_lambda_event_sources as event_sources,
)
from aws_cdk import (
    aws_s3 as s3,
)
from aws_cdk import (
    aws_sqs as sqs,
)
from aws_cdk import (
    aws_stepfunctions as sfn,
)
from aws_cdk import (
    aws_stepfunctions_tasks as tasks,
)
from constructs import Construct


class ReliableEventProcessingStack(Stack):
    def __init__(self, scope: Construct, construct_id: str) -> None:
        super().__init__(scope, construct_id)

        dlq = sqs.Queue(
            self,
            "DeadLetterQueue",
            encryption=sqs.QueueEncryption.SQS_MANAGED,
            enforce_ssl=True,
            retention_period=Duration.days(14),
        )
        queue = sqs.Queue(
            self,
            "ProcessingQueue",
            encryption=sqs.QueueEncryption.SQS_MANAGED,
            enforce_ssl=True,
            visibility_timeout=Duration.minutes(6),
            retention_period=Duration.days(4),
            dead_letter_queue=sqs.DeadLetterQueue(queue=dlq, max_receive_count=4),
        )
        table = dynamodb.Table(
            self,
            "ProcessingState",
            partition_key=dynamodb.Attribute(name="event_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="record_type", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            point_in_time_recovery=True,
            removal_policy=RemovalPolicy.RETAIN,
        )
        archive = s3.Bucket(
            self,
            "RawArchive",
            encryption=s3.BucketEncryption.S3_MANAGED,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            enforce_ssl=True,
            versioned=True,
            removal_policy=RemovalPolicy.RETAIN,
        )
        bus = events.EventBus(self, "OperationalBus")

        environment = {
            "STATE_TABLE": table.table_name,
            "ARCHIVE_BUCKET": archive.bucket_name,
            "QUEUE_URL": queue.queue_url,
            "EVENT_BUS": bus.event_bus_name,
        }

        def function(name: str, handler: str, timeout: int = 30) -> lambda_.Function:
            return lambda_.Function(
                self,
                name,
                runtime=lambda_.Runtime.PYTHON_3_12,
                handler=handler,
                code=lambda_.Code.from_asset("src"),
                timeout=Duration.seconds(timeout),
                memory_size=256,
                tracing=lambda_.Tracing.ACTIVE,
                environment=environment,
            )

        ingest = function("IngestionFunction", "rep.handlers.ingestion.handler")
        starter = function("WorkflowStarterFunction", "rep.handlers.starter.handler")
        validate = function("ValidateFunction", "rep.handlers.workflow.validate")
        persist = function("PersistFunction", "rep.handlers.workflow.persist")
        process = function("ProcessFunction", "rep.handlers.workflow.process", 60)
        failure = function("FailureFunction", "rep.handlers.workflow.failure")

        definition = (
            tasks.LambdaInvoke(self, "Validate", lambda_function=validate, output_path="$.Payload")
            .next(
                tasks.LambdaInvoke(
                    self, "Persist state", lambda_function=persist, output_path="$.Payload"
                )
            )
            .next(
                tasks.LambdaInvoke(
                    self,
                    "Process",
                    lambda_function=process,
                    output_path="$.Payload",
                    retry_on_service_exceptions=False,
                )
                .add_retry(
                    errors=["TransientDependencyFailure", "Lambda.TooManyRequestsException"],
                    interval=Duration.seconds(2),
                    backoff_rate=2,
                    max_attempts=3,
                )
                .add_catch(
                    tasks.LambdaInvoke(self, "Classify failure", lambda_function=failure),
                    errors=["States.ALL"],
                    result_path="$.failure",
                )
            )
        )
        machine = sfn.StateMachine(
            self,
            "ProcessingWorkflow",
            definition_body=sfn.DefinitionBody.from_chainable(definition),
            timeout=Duration.minutes(5),
            tracing_enabled=True,
        )
        starter.add_event_source(
            event_sources.SqsEventSource(queue, batch_size=1, report_batch_item_failures=True)
        )
        machine.grant_start_execution(starter)
        starter.add_environment("STATE_MACHINE_ARN", machine.state_machine_arn)

        archive.grant_put(ingest)
        table.grant_read_write_data(ingest)
        table.grant_read_write_data(persist)
        table.grant_read_write_data(process)
        table.grant_read_write_data(failure)
        queue.grant_send_messages(ingest)
        bus.grant_put_events_to(process)
        bus.grant_put_events_to(failure)
        ingest.add_to_role_policy(
            iam.PolicyStatement(
                actions=["cloudwatch:PutMetricData"],
                resources=["*"],
                conditions={"StringEquals": {"cloudwatch:namespace": "REP"}},
            )
        )

        api = apigw.RestApi(
            self,
            "EventsApi",
            deploy_options=apigw.StageOptions(
                tracing_enabled=True,
                metrics_enabled=True,
                logging_level=apigw.MethodLoggingLevel.INFO,
            ),
        )
        events_resource = api.root.add_resource("events")
        events_resource.add_method(
            "POST",
            apigw.LambdaIntegration(ingest),
            request_validator=apigw.RequestValidator(
                self,
                "BodyValidator",
                rest_api=api,
                validate_request_body=True,
                validate_request_parameters=False,
            ),
            request_models={
                "application/json": apigw.Model(
                    self,
                    "EventModel",
                    rest_api=api,
                    content_type="application/json",
                    schema=apigw.JsonSchema(
                        type=apigw.JsonSchemaType.OBJECT,
                        required=[
                            "event_id",
                            "event_type",
                            "source",
                            "device_id",
                            "timestamp",
                            "correlation_id",
                            "schema_version",
                            "payload",
                        ],
                    ),
                )
            },
        )

        dlq_alarm = cloudwatch.Alarm(
            self,
            "DlqDepthAlarm",
            metric=dlq.metric_approximate_number_of_messages_visible(),
            threshold=1,
            evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        )
        failure_alarm = cloudwatch.Alarm(
            self,
            "WorkflowFailuresAlarm",
            metric=failure.metric_errors(),
            threshold=1,
            evaluation_periods=2,
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        )
        duration_alarm = cloudwatch.Alarm(
            self,
            "ProcessingDurationAlarm",
            metric=process.metric_duration(),
            threshold=45000,
            evaluation_periods=3,
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        )
        queue_age_alarm = cloudwatch.Alarm(
            self,
            "QueueAgeAlarm",
            metric=queue.metric_approximate_age_of_oldest_message(),
            threshold=300,
            evaluation_periods=2,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD,
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        )
        dashboard = cloudwatch.Dashboard(self, "OperationsDashboard")
        dashboard.add_widgets(
            cloudwatch.GraphWidget(
                title="Queue depth",
                left=[
                    queue.metric_approximate_number_of_messages_visible(),
                    dlq.metric_approximate_number_of_messages_visible(),
                ],
            ),
            cloudwatch.GraphWidget(
                title="Processing",
                left=[
                    process.metric_invocations(),
                    process.metric_errors(),
                    process.metric_duration(),
                ],
            ),
            cloudwatch.AlarmWidget(title="DLQ alarm", alarm=dlq_alarm),
            cloudwatch.AlarmWidget(title="Failure alarm", alarm=failure_alarm),
            cloudwatch.AlarmWidget(title="Duration alarm", alarm=duration_alarm),
            cloudwatch.AlarmWidget(title="Queue age alarm", alarm=queue_age_alarm),
        )

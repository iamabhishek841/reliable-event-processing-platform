import aws_cdk as cdk
from aws_cdk.assertions import Match, Template

from infra.cdk.stack import ReliableEventProcessingStack


def template() -> Template:
    app = cdk.App()
    return Template.from_stack(ReliableEventProcessingStack(app, "TestStack"))


def test_core_resources_exist() -> None:
    result = template()
    result.resource_count_is("AWS::SQS::Queue", 2)
    result.resource_count_is("AWS::Lambda::Function", 6)
    result.resource_count_is("AWS::StepFunctions::StateMachine", 1)
    result.resource_count_is("AWS::DynamoDB::Table", 1)
    result.resource_count_is("AWS::S3::Bucket", 1)
    result.resource_count_is("AWS::Events::EventBus", 1)


def test_queue_dlq_and_archive_security() -> None:
    result = template()
    result.has_resource_properties(
        "AWS::SQS::Queue",
        {
            "VisibilityTimeout": 360,
            "RedrivePolicy": {"maxReceiveCount": 4, "deadLetterTargetArn": Match.any_value()},
        },
    )
    result.has_resource_properties(
        "AWS::S3::Bucket",
        {
            "BucketEncryption": Match.any_value(),
            "PublicAccessBlockConfiguration": {
                "BlockPublicAcls": True,
                "BlockPublicPolicy": True,
                "IgnorePublicAcls": True,
                "RestrictPublicBuckets": True,
            },
            "VersioningConfiguration": {"Status": "Enabled"},
        },
    )


def test_alarms_and_dashboard_exist() -> None:
    result = template()
    result.resource_count_is("AWS::CloudWatch::Alarm", 3)
    result.resource_count_is("AWS::CloudWatch::Dashboard", 1)

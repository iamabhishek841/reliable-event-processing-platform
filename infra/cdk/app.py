#!/usr/bin/env python3
import aws_cdk as cdk

from infra.cdk.stack import ReliableEventProcessingStack

app = cdk.App()
ReliableEventProcessingStack(app, "ReliableEventProcessingStack")
app.synth()

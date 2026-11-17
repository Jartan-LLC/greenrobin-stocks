"""Sample models declared on the base the way an area declares its own, never shipped.

The number and value kinds add their fields by subclassing these in their own test
modules, so this file has one writer.
"""

from greenrobin_stocks._models.base import Model, model_field, model_list_field, text_field


class SampleExecution(Model):
    symbol: str | None = text_field()
    side: str | None = text_field()


class SampleOrder(Model):
    symbol: str | None = text_field()
    side: str | None = text_field()
    execution: SampleExecution | None = model_field(SampleExecution)
    executions: list[SampleExecution] | None = model_list_field(SampleExecution)

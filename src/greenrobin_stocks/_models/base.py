"""The import path of the model base for the areas.

An area imports the base class, the field specifiers and the ``guaranteed`` marker, the id form
``ID_REGEX``, ``build``, the construction setter and the conversion exception from here, whichever
module of ``_models`` defines them. The one-field reader is the exception: an area imports it from
``_models.model``, where it is defined.
"""

# Re-exported in the form greenrobin_stocks._core.seam describes; PLC0414 would remove the alias.
# ruff: noqa: PLC0414

from greenrobin_stocks._models.errors import UnreadableFieldError as UnreadableFieldError
from greenrobin_stocks._models.model import (
    Model as Model,
    build as build,
    declared_fields as declared_fields,
    guaranteed as guaranteed,
    model_field as model_field,
    model_list_field as model_list_field,
    set_at_construction as set_at_construction,
)
from greenrobin_stocks._models.number_fields import (
    count_field as count_field,
    number_field as number_field,
)
from greenrobin_stocks._models.value_fields import (
    ID_REGEX as ID_REGEX,
    boolean_field as boolean_field,
    converted_field as converted_field,
    date_field as date_field,
    id_field as id_field,
    state_field as state_field,
    text_field as text_field,
    timestamp_field as timestamp_field,
)

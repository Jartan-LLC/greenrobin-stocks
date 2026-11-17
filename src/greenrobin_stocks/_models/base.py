"""The one import path of the model base for the areas.

An area imports the base class, the field specifiers, ``build`` and the conversion
exception from here, whichever module of ``_models`` defines them.
"""

# Each name is re-exported with a redundant alias, the form type checkers and ruff's F401
# read as an explicit re-export; PLC0414 would remove the alias.
# ruff: noqa: PLC0414

from greenrobin_stocks._models.errors import UnreadableFieldError as UnreadableFieldError
from greenrobin_stocks._models.model import Model as Model
from greenrobin_stocks._models.model import build as build
from greenrobin_stocks._models.model import model_field as model_field
from greenrobin_stocks._models.model import model_list_field as model_list_field
from greenrobin_stocks._models.model import text_field as text_field

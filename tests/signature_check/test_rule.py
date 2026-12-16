"""The rule on made-up release and current surfaces: one case per difference it classifies.

Every failing case asserts the exact lines naming the change, so a change that went
unnamed, or was named as something else, fails the case.
"""

import pytest

from tests.signature_check.conftest import TAG, method, param, release, sig, surface
from tests.signature_check.records import (
    CALLER_BUILT,
    ClientMethod,
    ExportKind,
    Param,
    ParameterKind,
)
from tests.signature_check.rule import breaking_changes, judge

pytestmark = pytest.mark.unit

POK: ParameterKind = "positional-or-keyword"
PO: ParameterKind = "positional-only"
KW: ParameterKind = "keyword-only"


def method_changes(before: tuple[Param, ...], after: tuple[Param, ...]) -> list[str]:
    """The breaking changes of ``Client.get`` from ``before``'s parameters to ``after``'s."""
    return breaking_changes(
        surface(methods=(method("Client", "get", *before),)),
        surface(methods=(method("Client", "get", *after),)),
    )


# Exports, client methods and constructors.


def test_an_added_export_model_and_client_method_are_allowed() -> None:
    before = surface(methods=(method("Client", "get"),))
    after = surface(
        exports={"Client": "client", "AsyncClient": "client", "Quote": "model", "Oops": "type"},
        methods=(
            method("Client", "get"),
            method("Client", "get_more"),
            method("AsyncClient", "get_more"),
        ),
    )

    assert breaking_changes(before, after) == []


def test_a_removed_export_or_model_class_is_named_as_removed() -> None:
    before = surface(exports={"Client": "client", "Quote": "model", "Oops": "exception"})
    after = surface(exports={"Client": "client"})

    assert breaking_changes(before, after) == [
        "export Quote (model) removed",
        "export Oops (exception) removed",
    ]


def test_a_renamed_export_names_the_old_name_as_removed() -> None:
    before = surface(exports={"Client": "client", "Quote": "model"})
    after = surface(exports={"Client": "client", "StockQuote": "model"})

    assert breaking_changes(before, after) == ["export Quote (model) removed"]


@pytest.mark.parametrize(("old", "new"), [("model", "type"), ("type", "model")])
def test_a_changed_export_kind_names_both_kinds(old: ExportKind, new: ExportKind) -> None:
    before = surface(exports={"Quote": old})
    after = surface(exports={"Quote": new})

    assert breaking_changes(before, after) == [f"export Quote: kind changed from {old} to {new}"]


def test_a_removed_or_renamed_client_method_names_the_client_and_method() -> None:
    before = surface(methods=(method("Client", "get_quote"), method("AsyncClient", "get_quote")))
    after = surface(methods=(method("Client", "get_quotes"),))

    assert breaking_changes(before, after) == [
        "Client.get_quote removed",
        "AsyncClient.get_quote removed",
    ]


def test_a_client_method_made_a_coroutine_breaks() -> None:
    before = surface(methods=(method("Client", "get"),))
    after = surface(methods=(method("Client", "get", coroutine=True),))

    assert breaking_changes(before, after) == ["Client.get: made a coroutine"]


def test_an_async_client_method_no_longer_a_coroutine_breaks() -> None:
    before = surface(methods=(method("AsyncClient", "get", coroutine=True),))
    after = surface(methods=(method("AsyncClient", "get"),))

    assert breaking_changes(before, after) == ["AsyncClient.get: no longer a coroutine"]


def test_a_coroutine_flag_kept_on_either_side_is_no_change() -> None:
    before = surface(
        methods=(method("Client", "get"), method("AsyncClient", "get", coroutine=True))
    )
    after = surface(methods=(method("Client", "get"), method("AsyncClient", "get", coroutine=True)))

    assert breaking_changes(before, after) == []


def test_a_coroutine_change_is_named_before_the_method_s_parameter_changes() -> None:
    before = surface(methods=(method("Client", "get", param("symbol")),))
    after = surface(methods=(method("Client", "get", coroutine=True),))

    assert breaking_changes(before, after) == [
        "Client.get: made a coroutine",
        "Client.get: parameter symbol removed",
    ]


@pytest.mark.parametrize("kind", ["exception", "type"])
def test_a_constructor_on_one_side_only_names_the_class_and_the_side(kind: ExportKind) -> None:
    exports: dict[str, ExportKind] = {"NoPrice": kind}
    init = sig("NoPrice", "__init__", param("message"))

    gone = breaking_changes(
        surface(exports=exports, constructors=(init,)),
        surface(exports=exports),
    )
    new = breaking_changes(
        surface(exports=exports),
        surface(exports=exports, constructors=(init,)),
    )

    assert gone == [
        "NoPrice.__init__: the release defines a constructor, the current package doesn't"
    ]
    assert new == [
        "NoPrice.__init__: the current package defines a constructor, the release doesn't"
    ]


@pytest.mark.parametrize("name", CALLER_BUILT)
def test_a_caller_built_type_s_constructor_is_compared_as_a_signature(name: str) -> None:
    before = surface(
        exports={name: "type"},
        constructors=(sig(name, "__init__", param("message"), param("code", KW, "0")),),
    )
    after = surface(exports={name: "type"}, constructors=(sig(name, "__init__"),))

    assert breaking_changes(before, after) == [
        f"{name}.__init__: parameter message removed",
        f"{name}.__init__: parameter code removed",
    ]


@pytest.mark.parametrize(("name", "kind"), [("Oops", "exception"), ("Window", "type")])
def test_a_changed_constructor_of_a_class_callers_dont_build_is_not_reported(
    name: str, kind: ExportKind
) -> None:
    before = surface(
        exports={name: kind},
        constructors=(sig(name, "__init__", param("message"), param("code", KW, "0")),),
    )
    after = surface(exports={name: kind}, constructors=(sig(name, "__init__"),))

    assert breaking_changes(before, after) == []
    assert breaking_changes(before, surface(exports={name: kind})) == []


def test_a_caller_built_type_whose_kind_changes_still_has_its_constructor_compared() -> None:
    before = surface(
        exports={"NoPrice": "type"}, constructors=(sig("NoPrice", "__init__", param("size")),)
    )
    after = surface(exports={"NoPrice": "model"}, constructors=(sig("NoPrice", "__init__"),))

    assert breaking_changes(before, after) == [
        "export NoPrice: kind changed from type to model",
        "NoPrice.__init__: parameter size removed",
    ]


def test_a_model_class_constructor_is_never_compared() -> None:
    init = sig("Quote", "__init__", param("raw"))
    before = surface(exports={"Quote": "type"}, constructors=(init,))
    after = surface(exports={"Quote": "model"})

    assert breaking_changes(before, after) == ["export Quote: kind changed from type to model"]


# Parameters.


def test_a_removed_or_renamed_parameter_names_the_callable_and_the_parameter() -> None:
    before = (param("symbol"), param("info", KW, "None"))
    after = (param("symbol"), param("field", KW, "None"))

    assert method_changes(before, after) == ["Client.get: parameter info removed"]


def test_a_renamed_parameter_without_a_default_names_the_new_one_too() -> None:
    assert method_changes((param("symbol"),), (param("ticker"),)) == [
        "Client.get: parameter symbol removed",
        "Client.get: parameter ticker (positional-or-keyword) added without a default",
    ]


@pytest.mark.parametrize("kind", [PO, POK, KW])
def test_a_new_parameter_without_a_default_breaks_whatever_its_kind(kind: ParameterKind) -> None:
    before = (param("symbol", PO),) if kind == PO else (param("symbol"),)

    after = (*before, param("account", kind))

    assert method_changes(before, after) == [
        f"Client.get: parameter account ({kind}) added without a default"
    ]


@pytest.mark.parametrize(
    ("variadic", "spelled"), [("var-positional", "*args"), ("var-keyword", "**args")]
)
def test_an_added_or_removed_variadic_parameter_names_it_and_its_kind(
    variadic: ParameterKind, spelled: str
) -> None:
    plain = (param("symbol"),)
    with_variadic = (param("symbol"), param("args", variadic))

    assert method_changes(plain, with_variadic) == [
        f"Client.get: parameter {spelled} ({variadic}) added"
    ]
    assert method_changes(with_variadic, plain) == [f"Client.get: parameter {spelled} removed"]


def test_a_new_keyword_only_parameter_with_a_default_is_allowed() -> None:
    before = (param("symbol"), param("info", KW, "None"))

    after = (param("symbol"), param("bounds", KW, "'regular'"), param("info", KW, "None"))

    assert method_changes(before, after) == []


@pytest.mark.parametrize("kind", [PO, POK])
def test_a_new_positional_parameter_with_a_default_after_every_positional_one_is_allowed(
    kind: ParameterKind,
) -> None:
    before = (param("symbol", kind), param("info", KW, "None"))

    after = (param("symbol", kind), param("span", kind, "'day'"), param("info", KW, "None"))

    assert method_changes(before, after) == []


def test_a_new_parameter_with_a_default_before_a_positional_one_names_it_and_each_it_shifts() -> (
    None
):
    before = (param("symbol"), param("span", default="'day'"))

    after = (param("account", default="None"), param("symbol"), param("span", default="'day'"))

    assert method_changes(before, after) == [
        "Client.get: parameter account added before positional parameter(s) symbol, span, "
        "which it shifts"
    ]


def test_a_keyword_only_parameter_made_positional_after_every_positional_one_is_allowed() -> None:
    before = (param("symbol"), param("info", KW, "None"))

    after = (param("symbol"), param("info", POK, "None"))

    assert method_changes(before, after) == []


def test_a_keyword_only_parameter_made_positional_before_a_positional_one_names_the_shift() -> None:
    before = (param("symbol"), param("info", KW, "None"))

    after = (param("info", POK, "None"), param("symbol"))

    assert method_changes(before, after) == [
        "Client.get: parameter info made positional-or-keyword before positional parameter(s) "
        "symbol, which it shifts"
    ]


@pytest.mark.parametrize(
    ("old", "new"),
    [(PO, POK), (POK, PO), (POK, KW), (PO, KW), (KW, PO), (POK, "var-positional")],
)
def test_any_other_kind_change_names_the_parameter_and_both_kinds(
    old: ParameterKind, new: ParameterKind
) -> None:
    assert method_changes((param("symbol", old),), (param("symbol", new),)) == [
        f"Client.get: parameter symbol: kind changed from {old} to {new}"
    ]


def test_reordered_positional_parameters_name_the_parameters_whose_position_changed() -> None:
    before = (param("symbol"), param("span"), param("bounds"))

    after = (param("span"), param("symbol"), param("bounds"))

    assert method_changes(before, after) == [
        "Client.get: positional parameters reordered: span, symbol"
    ]


def test_a_position_moved_by_a_removal_is_named_with_the_removal_only() -> None:
    before = (param("account"), param("symbol"), param("span"))

    after = (param("symbol"), param("span"))

    assert method_changes(before, after) == ["Client.get: parameter account removed"]


def test_a_position_moved_by_a_kind_change_is_named_with_the_kind_change_only() -> None:
    before = (param("account"), param("symbol"), param("span"))

    after = (param("symbol"), param("span"), param("account", KW))

    assert method_changes(before, after) == [
        "Client.get: parameter account: kind changed from positional-or-keyword to keyword-only"
    ]


def test_a_shifted_parameter_is_named_once_as_shifted() -> None:
    before = (param("symbol"), param("span"))

    after = (param("account", default="None"), param("span"), param("symbol"))

    assert method_changes(before, after) == [
        "Client.get: parameter account added before positional parameter(s) span, symbol, "
        "which it shifts"
    ]


@pytest.mark.parametrize(("old", "new"), [("'day'", None), ("'day'", "'week'")])
def test_a_removed_or_changed_default_names_the_parameter_and_both_defaults(
    old: str, new: str | None
) -> None:
    shown = "no default" if new is None else new

    assert method_changes((param("span", default=old),), (param("span", default=new),)) == [
        f"Client.get: parameter span: default changed from {old} to {shown}"
    ]


def test_a_default_added_to_a_required_parameter_is_allowed() -> None:
    assert method_changes((param("span"),), (param("span", default="'day'"),)) == []


def test_keyword_only_parameters_in_another_order_are_no_change() -> None:
    before = (param("symbol"), param("info", KW, "None"), param("bounds", KW, "'regular'"))

    after = (param("symbol"), param("bounds", KW, "'regular'"), param("info", KW, "None"))

    assert method_changes(before, after) == []


def test_parameter_and_return_annotations_are_no_change() -> None:
    before = surface(methods=(method("Client", "get", param("symbol", annotation="str")),))
    after = surface(
        methods=(
            method(
                "Client", "get", param("symbol", annotation="str | None"), returns="list[Quote]"
            ),
        )
    )

    assert breaking_changes(before, after) == []


def test_a_breaking_change_with_an_annotation_change_names_the_breaking_change_only() -> None:
    before = (param("span", default="'day'", annotation="str"),)

    after = (param("span", default="'week'", annotation="Literal['day', 'week']"),)

    assert method_changes(before, after) == [
        "Client.get: parameter span: default changed from 'day' to 'week'"
    ]


# The verdict.


def several_breaks() -> tuple[ClientMethod, ...]:
    return (
        method("Client", "get_quote", param("symbol")),
        method("AsyncClient", "get_quote", param("symbol")),
        method("Client", "get_news"),
    )


def test_an_identical_surface_passes_naming_the_release() -> None:
    current = surface(version="4.1.0", methods=several_breaks())

    verdict = judge(release(surface(methods=several_breaks())), current)

    assert verdict.passed
    assert verdict.lines == (
        f"signature check: no breaking signature change against {TAG} (__version__ 4.1.0)",
    )


def test_every_allowed_change_at_once_passes_and_none_is_reported() -> None:
    before = surface(
        methods=(
            method(
                "Client",
                "get",
                param("symbol", annotation="str"),
                param("span"),
                param("info", KW, "None"),
                returns="Quote",
            ),
        )
    )
    after = surface(
        version="4.1.0",
        exports={"Client": "client", "AsyncClient": "client", "Quote": "model", "Oops": "type"},
        methods=(
            method(
                "Client",
                "get",
                param("symbol", annotation="str | None"),
                param("span", default="'day'"),
                param("info", POK, "None"),
                param("bounds", POK, "'regular'"),
                param("raw", KW, "False"),
                returns="list[Quote]",
            ),
            method("AsyncClient", "get_more"),
        ),
    )

    verdict = judge(release(before), after)

    assert breaking_changes(before, after) == []
    assert verdict.passed


def test_several_breaks_are_each_named_with_the_tag_the_version_and_both_fixes() -> None:
    before = surface(exports={"Client": "client", "Quote": "model"}, methods=several_breaks())
    after = surface(
        version="4.1.0",
        exports={"Client": "client"},
        methods=(method("Client", "get_quote", param("ticker")), method("Client", "get_news")),
    )

    verdict = judge(release(before), after)

    fixes = (
        f"(against {TAG}, __version__ 4.1.0: restore the signature, or set __version__ to 5.0.0)"
    )
    assert not verdict.passed
    assert verdict.lines == (
        f"signature check failed: 4 breaking change(s) against {TAG}, "
        "and __version__ 4.1.0 is not a new major:",
        f"  export Quote (model) removed {fixes}",
        f"  Client.get_quote: parameter symbol removed {fixes}",
        f"  Client.get_quote: parameter ticker (positional-or-keyword) added without a default "
        f"{fixes}",
        f"  AsyncClient.get_quote removed {fixes}",
    )


@pytest.mark.parametrize("declared", ["5.0.0", "5.0.0rc1", "5.0.0-rc.1", "6.0"])
def test_a_new_major_passes_whatever_breaks(declared: str) -> None:
    verdict = judge(release(surface(methods=several_breaks())), surface(version=declared))

    assert verdict.passed
    assert verdict.lines == (
        f"signature check: __version__ {declared} is a new major after {TAG}, "
        "so signatures may change",
    )


@pytest.mark.parametrize("declared", ["4.0.1", "4.9.0", "4.0.0.post1", "3.9.0"])
def test_a_version_in_the_same_or_a_lower_major_is_judged(declared: str) -> None:
    verdict = judge(release(surface(methods=several_breaks())), surface(version=declared))

    assert not verdict.passed


def test_an_invalid_declared_version_fails_naming_it_whatever_the_surfaces() -> None:
    current = surface(version="next", methods=several_breaks())

    verdict = judge(release(surface(methods=several_breaks())), current)

    assert not verdict.passed
    assert verdict.lines == (
        "signature check failed: __version__ 'next' is neither a PEP 440 nor a SemVer version",
    )

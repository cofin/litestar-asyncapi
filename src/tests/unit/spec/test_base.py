from dataclasses import dataclass, field
from typing import Any

from litestar_asyncapi.spec.base import BaseSchemaObject


@dataclass(slots=True)
class _Dummy(BaseSchemaObject):
    snake_case: int
    ref: str
    schema_type: str
    parameter_in: str
    aliased: str = field(metadata={"alias": "x-aliased"})
    nested: "_Dummy | None" = None
    items: "list[Any] | None" = None


def test_to_schema_normalizes_keys_and_values() -> None:
    dummy = _Dummy(
        snake_case=1,
        ref="#/components/schemas/Foo",
        schema_type="object",
        parameter_in="query",
        aliased="x",
        items=[{"a_b": 1}, 2],
    )

    schema = dummy.to_schema()
    assert schema["snakeCase"] == 1
    assert schema["$ref"] == "#/components/schemas/Foo"
    assert schema["schemaType"] == "object"
    assert schema["parameterIn"] == "query"
    assert schema["x-aliased"] == "x"
    assert schema["items"] == [{"a_b": 1}, 2]


def test_to_schema_serializes_nested_objects() -> None:
    nested = _Dummy(
        snake_case=2, ref="#/components/schemas/Bar", schema_type="string", parameter_in="path", aliased="y"
    )
    dummy = _Dummy(
        snake_case=1,
        ref="#/components/schemas/Foo",
        schema_type="object",
        parameter_in="query",
        aliased="x",
        nested=nested,
    )

    schema = dummy.to_schema()
    assert schema["nested"]["snakeCase"] == 2
    assert schema["nested"]["$ref"] == "#/components/schemas/Bar"


def test_normalize_value_shallow_dataclass_and_unset_omission() -> None:
    from litestar_asyncapi.spec import Schema
    from litestar_asyncapi.spec.base import UNSET, _normalize_value

    @dataclass
    class Wrapper:
        nested: Schema
        omitted: Any = UNSET
        explicit_null: Any = None

    assert _normalize_value(UNSET) is UNSET

    @dataclass(slots=True)
    class Carrier(BaseSchemaObject):
        wrapper: Wrapper
        mapping: dict[str, Any]
        sequence: list[Any]

    carrier = Carrier(
        wrapper=Wrapper(nested=Schema(default=None), omitted=UNSET, explicit_null=None),
        mapping={"keep": None, "drop": UNSET, "nested": {"keep": 1, "drop": UNSET}},
        sequence=[None, UNSET, "ok"],
    )
    assert carrier.to_schema() == {
        "wrapper": {"nested": {"default": None}, "explicit_null": None},
        "mapping": {"keep": None, "nested": {"keep": 1}},
        "sequence": [None, "ok"],
    }

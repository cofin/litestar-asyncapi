"""Unit tests for native schema generation through Litestar's SchemaCreator."""

import importlib
import inspect
import typing
from dataclasses import dataclass, make_dataclass
from typing import Annotated, Any, Literal

import attrs
import msgspec
import pytest
from litestar import Litestar, WebSocket, post, websocket, websocket_listener
from litestar.channels import ChannelsPlugin
from litestar.channels.backends.memory import MemoryChannelsBackend
from litestar.enums import ParamType
from litestar.exceptions import ImproperlyConfiguredException
from litestar.openapi.spec import Parameter as OpenAPIParameter
from litestar.openapi.spec import Reference as OpenAPIReference
from litestar.openapi.spec import Schema as OpenAPISchema
from litestar.params import JSONBody, KwargDefinition
from litestar.plugins import OpenAPISchemaPlugin
from litestar.plugins.pydantic import PydanticPlugin
from litestar.typing import FieldDefinition
from pydantic import BaseModel, Field
from typing_extensions import TypedDict

from litestar_asyncapi import AsyncAPIConfig, AsyncAPIPlugin, asyncapi_message, asyncapi_operation
from litestar_asyncapi import _compat as compat_module
from litestar_asyncapi._compat import (
    IS_LITESTAR_V2,
    _record_json_schema_nulls,
    default_app,
    iter_channels_plugins,
    normalize_schema,
)
from litestar_asyncapi.asyncapi.generator import AsyncAPIGenerator
from litestar_asyncapi.asyncapi.schema_generation import AsyncAPISchemaGenerator
from litestar_asyncapi.asyncapi.schema_generation import schema as schema_module
from litestar_asyncapi.asyncapi.schema_generation.schema import _component_references
from litestar_asyncapi.spec import MultiFormatSchema


@dataclass
class Node:
    children: list["Node"]


class Parent(msgspec.Struct):
    id: int


class Child(Parent, rename="camel", tag="child"):
    user_name: str


@dataclass
class Left:
    right: "Right | None" = None


@dataclass
class Right:
    left: "Left | None" = None


def test_recursive_dataclass_succeeds() -> None:
    generator = AsyncAPISchemaGenerator()
    generator.generate(FieldDefinition.from_annotation(Node))
    components = generator.components()
    assert components["Node"]["properties"]["children"]["items"] == {"$ref": "#/components/schemas/Node"}


def test_msgspec_inheritance_alias_and_tag() -> None:
    generator = AsyncAPISchemaGenerator()
    generator.generate(FieldDefinition.from_annotation(Child))
    components = generator.components()
    schema = next(value for name, value in components.items() if name.endswith("Child"))
    assert schema["properties"]["id"]["type"] == "integer"
    assert schema["properties"]["userName"]["type"] == "string"
    tag_schema = schema["properties"]["type"]
    if "schema_mode" in compat_module._SCHEMA_CREATOR_PARAMS:
        assert tag_schema["enum"] == ["child"]
    else:
        assert tag_schema["const"] == "child"


def test_mutual_recursion_and_finalized_references() -> None:
    generator = AsyncAPISchemaGenerator()
    root = generator.generate(Left)
    components = generator.components()
    assert root == {"$ref": "#/components/schemas/Left"}
    assert "#/components/schemas/Right" in str(components["Left"])
    assert "#/components/schemas/Left" in str(components["Right"])


def test_same_short_names_update_early_references() -> None:
    first = make_dataclass("Model", [("first", int)])
    second = make_dataclass("Model", [("second", str)])
    first.__module__ = "first.models"
    second.__module__ = "second.models"
    generator = AsyncAPISchemaGenerator()
    first_ref = generator.generate(first)
    second_ref = generator.generate(second)
    components = generator.components()
    assert isinstance(first_ref, dict) and isinstance(second_ref, dict)
    assert first_ref != second_ref
    assert components[first_ref["$ref"].split("/")[-1]]["properties"]["first"]["type"] == "integer"
    assert components[second_ref["$ref"].split("/")[-1]]["properties"]["second"]["type"] == "string"


def test_tuple_fixed_variadic_and_empty_mapping() -> None:
    generator = AsyncAPISchemaGenerator()
    assert generator.generate(tuple[int, str]) == {
        "type": "array",
        "items": [{"type": "integer"}, {"type": "string"}],
        "minItems": 2,
        "maxItems": 2,
    }
    assert generator.generate(tuple[int, ...]) == {"type": "array", "items": {"type": "integer"}}

    @dataclass
    class Tuples:
        fixed: tuple[int, str]
        empty: tuple[()]
        variadic: tuple[int, ...]

    generator.generate(Tuples)
    properties = next(iter(generator.components().values()))["properties"]
    assert properties["fixed"]["minItems"] == properties["fixed"]["maxItems"] == 2
    assert properties["empty"]["maxItems"] == 0
    assert "maxItems" not in properties["variadic"]
    assert generator.generate(tuple[()])["maxItems"] == 0
    assert "maxItems" not in generator.generate(tuple)

    aliases = vars(importlib.import_module("typing"))
    assert "maxItems" not in generator.generate(aliases["Tuple"])
    assert generator.generate(aliases["Tuple"][()])["maxItems"] == 0


def test_array_like_struct_uses_wire_order_and_accepts_default_tail() -> None:
    class ArrayMessage(msgspec.Struct, array_like=True, tag="message", omit_defaults=True):
        value: int
        label: str = "default"

    generator = AsyncAPISchemaGenerator()
    root = generator.generate(ArrayMessage)
    schema = next(iter(generator.components().values()))
    assert schema["type"] == "array"
    if "schema_mode" in compat_module._SCHEMA_CREATOR_PARAMS:
        assert schema["items"][0]["enum"] == ["message"]
    else:
        assert schema["items"][0]["const"] == "message"
    assert [item["type"] for item in schema["items"][1:]] == ["integer", "string"]
    assert schema["minItems"] == 2
    assert "maxItems" not in schema
    assert msgspec.json.decode(msgspec.json.encode(ArrayMessage(1))) == ["message", 1, "default"]
    assert msgspec.json.decode(b'["message",1]', type=ArrayMessage) == ArrayMessage(1)
    assert msgspec.json.decode(b'["message",1,"x",99]', type=ArrayMessage) == ArrayMessage(1, "x")
    assert root


def test_array_like_struct_can_forbid_extra_items() -> None:
    class StrictArray(msgspec.Struct, array_like=True, forbid_unknown_fields=True):
        value: int

    generator = AsyncAPISchemaGenerator()
    generator.generate(StrictArray)
    assert next(iter(generator.components().values()))["maxItems"] == 1
    with pytest.raises(msgspec.ValidationError):
        msgspec.json.decode(b"[1,2]", type=StrictArray)


def test_pydantic_aliases_and_constraints() -> None:
    class Model(BaseModel):
        user_name: str = Field(alias="userName", min_length=2)
        count: int = Field(gt=0)

    generator = AsyncAPISchemaGenerator(Litestar([], plugins=[PydanticPlugin(prefer_alias=True)]))
    generator.generate(Model)
    props = next(iter(generator.components().values()))["properties"]
    assert props["userName"]["minLength"] == 2
    assert props["count"]["exclusiveMinimum"] == 0


def test_attrs_and_typed_dict_models() -> None:
    @attrs.define
    class AttrsModel:
        value: int

    class TypedModel(TypedDict):
        value: str

    generator = AsyncAPISchemaGenerator()
    generator.generate(AttrsModel)
    generator.generate(TypedModel)
    components = generator.components()
    assert {value["properties"]["value"]["type"] for value in components.values()} == {"integer", "string"}
    assert all(value["required"] == ["value"] for value in components.values())


def test_native_constraints_containers_and_literals() -> None:
    generator = AsyncAPISchemaGenerator()
    schema = generator.generate(
        FieldDefinition.from_annotation(str, kwarg_definition=KwargDefinition(min_length=2, max_length=5))
    )
    assert schema["minLength"] == 2 and schema["maxLength"] == 5
    assert generator.generate(list[int])["items"] == {"type": "integer"}
    assert generator.generate(dict[str, int])["additionalProperties"] == {"type": "integer"}
    assert generator.generate(Literal[1])["const"] == 1
    assert "null" in str(generator.generate(int | None))


def test_application_plugin_works_with_openapi_disabled_and_preserves_literals() -> None:
    class Custom:
        pass

    class CustomPlugin(OpenAPISchemaPlugin):
        def is_plugin_supported_field(self, field_definition: FieldDefinition) -> bool:
            return field_definition.annotation is Custom

        def to_openapi_schema(self, field_definition: FieldDefinition, schema_creator: Any) -> OpenAPISchema:
            return OpenAPISchema(
                default={"nested": {"value": None}},
                examples=[{"value": None}],
                prefix_items=[OpenAPISchema(type="integer")],
            )

    app = Litestar([], openapi_config=None, plugins=[CustomPlugin()], signature_namespace={"Payload": Custom})
    assert AsyncAPISchemaGenerator(app).generate("Payload") == {
        "default": {"nested": {"value": None}},
        "examples": [{"value": None}],
        "items": [{"type": "integer"}],
    }


def test_generation_registry_is_independent_from_application_openapi() -> None:
    app = Litestar([])
    before = app.openapi_schema.to_schema()
    first = AsyncAPISchemaGenerator(app)
    first.generate(Node)
    assert first.components()
    assert AsyncAPISchemaGenerator(app).components() == {}
    assert app.openapi_schema.to_schema() == before


def test_unsupported_native_output_has_payload_and_handler_context() -> None:
    class Unsupported:
        pass

    class CustomPlugin(OpenAPISchemaPlugin):
        def is_plugin_supported_field(self, field_definition: FieldDefinition) -> bool:
            return field_definition.annotation is Unsupported

        def to_openapi_schema(self, field_definition: FieldDefinition, schema_creator: Any) -> OpenAPISchema:
            return OpenAPISchema(min_contains=2)

    generator = AsyncAPISchemaGenerator(Litestar([], plugins=[CustomPlugin()]))
    with pytest.raises(ImproperlyConfiguredException, match=r"Unsupported.*handler.*minContains"):
        generator.generate(Unsupported, provenance="handler /events")


def test_generation_error_has_one_status_prefix_and_short_annotation() -> None:
    field = FieldDefinition.from_annotation(int, kwarg_definition=KwargDefinition(schema_extra={"min_contains": 2}))
    with pytest.raises(ImproperlyConfiguredException) as error:
        AsyncAPISchemaGenerator().generate(field, provenance="handler /events")
    message = str(error.value)
    assert message.startswith("500: Cannot generate AsyncAPI payload int for handler /events: Cannot export")
    assert message.count("500:") == 1
    assert "Kwarg" not in message


def test_component_export_error_names_only_the_payloads_that_reach_it() -> None:
    class Broken:
        pass

    class BrokenPlugin(OpenAPISchemaPlugin):
        def is_plugin_supported_field(self, field_definition: FieldDefinition) -> bool:
            return field_definition.annotation is Broken

        def to_openapi_schema(self, field_definition: FieldDefinition, schema_creator: Any) -> OpenAPISchema:
            return schema_creator.create_component_schema(
                field_definition,
                required=[],
                property_fields={
                    "values": FieldDefinition.from_annotation(
                        list[int], kwarg_definition=KwargDefinition(schema_extra={"min_contains": 2})
                    )
                },
            )

    @dataclass
    class Holder:
        broken: Broken

    @dataclass
    class Clean:
        value: int

    generator = AsyncAPISchemaGenerator(Litestar([], plugins=[BrokenPlugin()]))
    generator.generate(Clean, provenance="clean route")
    generator.generate(Holder, provenance="holder route")
    with pytest.raises(ImproperlyConfiguredException) as error:
        generator.components()
    message = str(error.value)
    assert "Broken" in message
    assert "Holder for holder route" in message
    assert "clean route" not in message
    assert message.count("500:") == 1


def test_unresolved_namespace_has_payload_and_handler_context() -> None:
    with pytest.raises(ImproperlyConfiguredException, match=r"MissingPayload.*events"):
        AsyncAPISchemaGenerator().generate("MissingPayload", provenance="events")


def test_explicit_field_default_null_differs_from_absent_default() -> None:
    @dataclass
    class Nullable:
        required: str | None
        optional: str | None = None

    generator = AsyncAPISchemaGenerator()
    generator.generate(Nullable)
    properties = next(iter(generator.components().values()))["properties"]
    assert "default" not in properties["required"]
    assert properties["optional"]["default"] is None


def test_null_default_is_recorded_only_on_the_optional_field() -> None:
    @dataclass
    class Nullable:
        value: int | None = None
        choice: int | str | None = None
        counted: int | None = 3

    generator = AsyncAPISchemaGenerator()
    generator.generate(Nullable)
    properties = next(iter(generator.components().values()))["properties"]
    value_schema = properties["value"]
    assert value_schema["default"] is None
    if IS_LITESTAR_V2:
        assert value_schema == {"oneOf": [{"type": "integer"}, {"type": "null"}], "default": None}
    else:
        assert value_schema in (
            {"type": ["integer", "null"], "default": None},
            {"anyOf": [{"type": "integer"}, {"type": "null"}], "default": None},
        )
    assert properties["choice"]["default"] is None
    choice_members = properties["choice"].get("oneOf") or properties["choice"]["anyOf"]
    assert all("default" not in member for member in choice_members)
    assert properties["counted"]["default"] == 3


def test_array_like_required_position_after_default() -> None:
    class Ordered(msgspec.Struct, array_like=True, kw_only=True):
        optional: int = 1
        required: str

    generator = AsyncAPISchemaGenerator()
    generator.generate(Ordered)
    assert next(iter(generator.components().values()))["minItems"] == 2
    assert msgspec.json.decode(msgspec.json.encode(Ordered(required="x"))) == [1, "x"]
    with pytest.raises(msgspec.ValidationError):
        msgspec.json.decode(b"[1]", type=Ordered)


class _OverrideArrayMessage(msgspec.Struct, array_like=True):
    value: int


@pytest.mark.parametrize("annotation", [tuple[int, str], _OverrideArrayMessage])
def test_application_tuple_and_struct_plugins_override_native_shapes(annotation: Any) -> None:
    class OverridePlugin(OpenAPISchemaPlugin):
        def is_plugin_supported_field(self, field_definition: FieldDefinition) -> bool:
            return field_definition.annotation in (tuple[int, str], _OverrideArrayMessage)

        def to_openapi_schema(self, field_definition: FieldDefinition, schema_creator: Any) -> OpenAPISchema:
            return OpenAPISchema(type="string", pattern="custom")

    generator = AsyncAPISchemaGenerator(Litestar([], plugins=[OverridePlugin()]))
    assert generator.generate(annotation) == {"type": "string", "pattern": "custom"}
    assert generator.components() == {}


def test_unresolved_nested_local_forward_reference_has_context() -> None:
    @dataclass
    class LocalNode:
        value: "MissingLocalType"  # type: ignore[name-defined]  # noqa: F821

    def generate_and_finalize() -> None:
        generator = AsyncAPISchemaGenerator()
        generator.generate(LocalNode, provenance="local handler")
        generator.components()

    with pytest.raises(ImproperlyConfiguredException, match=r"LocalNode.*local handler"):
        generate_and_finalize()


def test_tuple_bounds_intersect_annotation_constraints() -> None:
    field = FieldDefinition.from_annotation(tuple[int, str], kwarg_definition=KwargDefinition(min_items=3, max_items=4))
    schema = AsyncAPISchemaGenerator().generate(field)
    assert schema["minItems"] == 3
    assert schema["maxItems"] == 2


def test_tuple_zero_maximum_is_not_dropped() -> None:
    field = FieldDefinition.from_annotation(tuple[int], kwarg_definition=KwargDefinition(max_items=0))
    schema = AsyncAPISchemaGenerator().generate(field)
    assert schema["minItems"] == 1
    assert schema["maxItems"] == 0


@pytest.mark.parametrize("annotation", [tuple[int, ...], vars(typing)["Tuple"][int, ...]])
def test_constrained_variadic_tuple_keeps_item_type(annotation: Any) -> None:
    field = FieldDefinition.from_annotation(annotation, kwarg_definition=KwargDefinition(min_items=1, max_items=3))
    assert AsyncAPISchemaGenerator().generate(field) == {
        "type": "array",
        "items": {"type": "integer"},
        "minItems": 1,
        "maxItems": 3,
    }


def test_zero_bounds_are_not_dropped() -> None:
    class Empty(msgspec.Struct):
        items: Annotated[list[int], msgspec.Meta(max_length=0)]
        text: Annotated[str, msgspec.Meta(min_length=0, max_length=0)]
        values: Annotated[tuple[int, ...], msgspec.Meta(min_length=0, max_length=0)]

    generator = AsyncAPISchemaGenerator()
    generator.generate(Empty)
    properties = next(iter(generator.components().values()))["properties"]
    assert properties["items"]["maxItems"] == 0
    assert properties["text"]["minLength"] == properties["text"]["maxLength"] == 0
    assert properties["values"]["minItems"] == properties["values"]["maxItems"] == 0


@pytest.mark.parametrize(
    ("annotation", "kwarg", "expected"),
    [
        (list[str], KwargDefinition(min_items=0, max_items=0), {"minItems": 0, "maxItems": 0}),
        (str, KwargDefinition(min_length=0, max_length=0), {"minLength": 0, "maxLength": 0}),
        (int, KwargDefinition(ge=0, le=0), {"minimum": 0, "maximum": 0}),
        (float, KwargDefinition(gt=0, lt=0), {"exclusiveMinimum": 0, "exclusiveMaximum": 0}),
    ],
)
def test_direct_kwarg_zero_bounds_are_not_dropped(
    annotation: Any, kwarg: KwargDefinition, expected: dict[str, int]
) -> None:
    schema = AsyncAPISchemaGenerator().generate(FieldDefinition.from_annotation(annotation, kwarg_definition=kwarg))
    assert all(schema[key] == value for key, value in expected.items())


def test_native_projection_honors_excluded_fields() -> None:
    @dataclass
    class FilteredSchema(OpenAPISchema):
        internal: str = "private"

        @property
        def _exclude_fields(self) -> set[str]:
            return {"internal"}

    assert normalize_schema(FilteredSchema(default={"value": None})) == {"default": {"value": None}}


def test_native_projection_uses_aliases_and_references() -> None:
    schema = OpenAPISchema(
        one_of=[OpenAPIReference(ref="#/$defs/Item")],
        schema_not=OpenAPISchema(max_items=0),
        prefix_items=[OpenAPISchema(min_length=1)],
        property_names=OpenAPISchema(pattern="^[a-z]+$"),
    )
    assert normalize_schema(schema) == {
        "oneOf": [{"$ref": "#/$defs/Item"}],
        "not": {"maxItems": 0},
        "prefixItems": [{"minLength": 1}],
        "propertyNames": {"pattern": "^[a-z]+$"},
    }


def test_explicit_multiformat_bypasses_native_dialect_conversion() -> None:
    schema = MultiFormatSchema("application/schema+json;version=draft-2020-12", {"unevaluatedProperties": False})
    assert AsyncAPISchemaGenerator().generate(schema) == schema.to_schema()


@pytest.mark.parametrize("keyword", ["const", "default"])
def test_explicit_schema_extra_null_preserves_presence(keyword: str) -> None:
    field = FieldDefinition.from_annotation(Any, kwarg_definition=KwargDefinition(schema_extra={keyword: None}))
    assert AsyncAPISchemaGenerator().generate(field) == {keyword: None}


def test_mixed_literal_types_generate_listener_and_decorator_documents() -> None:
    @websocket_listener("/literal")
    async def listener(data: Literal[1] | None) -> None:
        return None

    @asyncapi_operation(action="receive")
    @asyncapi_message(action="receive", payload=Literal[1] | None)
    @websocket("/decorated")
    async def decorated(socket: WebSocket) -> None:
        return None

    document = AsyncAPIGenerator(app=Litestar([listener, decorated]), config=AsyncAPIConfig()).build_document()
    assert all(
        set(next(iter(channel["messages"].values()))["payload"]["type"]) == {"integer", "null"}
        for channel in document["channels"].values()
    )


def test_component_schema_names_match_litestar_openapi_names() -> None:
    class Address(BaseModel):
        city: str

    class Customer(msgspec.Struct):
        address: Address

    first = make_dataclass("Item", [("sku", str)])
    first.__module__ = "warehouse.first"
    second = make_dataclass("Item", [("count", int)])
    second.__module__ = "warehouse.second"
    order = make_dataclass("Order", [("customer", Customer), ("first", first), ("second", second), ("node", Node)])
    namespace = {"Order": order}

    @post("/orders", signature_namespace=namespace)
    async def create(data: JSONBody[order]) -> order:  # type: ignore[valid-type]
        return data

    @websocket_listener("/orders", signature_namespace=namespace)
    async def stream(data: order) -> order:  # type: ignore[valid-type]
        return data

    plugin = AsyncAPIPlugin()
    app = Litestar([create, stream], plugins=[plugin])
    openapi_components = app.openapi_schema.components.schemas or {}

    assert set(plugin.get_asyncapi_document(app)["components"]["schemas"]) == set(openapi_components)
    assert len(openapi_components) == 6


def test_native_projection_aligns_in_and_not_and_evaluates_exclude_once() -> None:
    calls = 0

    @dataclass
    class CountingSchema(OpenAPISchema):
        internal: str = "secret"

        @property
        def _exclude_fields(self) -> set[str]:
            nonlocal calls
            calls += 1
            return {"internal"}

    param = OpenAPIParameter(name="q", param_in=ParamType.QUERY)
    assert normalize_schema(param)["in"] == "query"
    assert normalize_schema(OpenAPISchema(schema_not=OpenAPISchema())) == {"not": {}}
    assert normalize_schema(CountingSchema(type="string")) == {"type": "string"}
    assert calls == 1


def test_compat_boundary_and_deterministic_channels_plugin_order() -> None:
    assert "schema_registry" not in inspect.getsource(schema_module)
    first = ChannelsPlugin(MemoryChannelsBackend(), channels=["first"])
    second = ChannelsPlugin(MemoryChannelsBackend(), channels=["second"])
    app = Litestar([], plugins=[first, second])
    assert iter_channels_plugins(app) == (first, second)


def test_zero_numeric_bounds_and_repeated_array_like_struct_and_default_app_cache() -> None:
    class Row(msgspec.Struct, array_like=True):
        code: int
        label: str

    class Holder(msgspec.Struct):
        first: Row
        second: Row
        opt_ge_le: Annotated[int, msgspec.Meta(ge=0, le=0)] = 0
        opt_gt_lt: Annotated[float, msgspec.Meta(gt=0, lt=0)] = 0.0
        opt_nullable_zero: Annotated[int, msgspec.Meta(ge=0, le=0)] | None = None

    gen = AsyncAPISchemaGenerator()
    holder_schema = gen.generate(Holder)
    assert isinstance(holder_schema, dict)
    components = gen.components()

    row_key = next(name for name in components if name.endswith("Row"))
    assert components[row_key]["items"] == [{"type": "integer"}, {"type": "string"}]
    holder_key = next(name for name in components if name.endswith("Holder"))
    holder_props = components[holder_key]["properties"]
    assert holder_props["opt_ge_le"]["minimum"] == 0
    assert holder_props["opt_ge_le"]["maximum"] == 0
    assert holder_props["opt_gt_lt"]["exclusiveMinimum"] == 0
    assert holder_props["opt_gt_lt"]["exclusiveMaximum"] == 0
    nullable_zero = holder_props["opt_nullable_zero"]
    assert nullable_zero["default"] is None
    if "schema_mode" in compat_module._SCHEMA_CREATOR_PARAMS:
        int_branch = next(branch for branch in nullable_zero["anyOf"] if branch.get("type") == "integer")
        assert int_branch["minimum"] == 0
        assert int_branch["maximum"] == 0
    else:
        assert nullable_zero["minimum"] == 0
        assert nullable_zero["maximum"] == 0

    row_field = FieldDefinition.from_annotation(Row)
    registered_row = gen._creator.schema_registry.from_reference(
        gen._creator.schema_registry.get_reference_for_field_definition(row_field)  # type: ignore[arg-type]
    )
    assert len(registered_row.references) == 3

    assert _component_references({"$ref": "#/components/schemas/a~1b~0c%20d"}) == {"a/b~c d"}
    second_gen = AsyncAPISchemaGenerator()
    assert default_app() is gen._app is second_gen._app
    assert gen._creator is not second_gen._creator


def test_json_schema_null_default_and_const_recording() -> None:
    null_fields: dict[int, set[str]] = {}
    null_schemas: dict[int, OpenAPISchema] = {}
    converted = OpenAPISchema(
        properties={"maybe": OpenAPISchema(type="string", default=None)},
        prefix_items=[OpenAPISchema(const=None)],
        all_of=[OpenAPISchema(type="object"), OpenAPISchema(default=None)],
    )
    raw_json_schema = {
        "properties": {"maybe": {"type": "string", "default": None}},
        "items": [{"const": None}],
        "allOf": [{"default": None}],
    }
    _record_json_schema_nulls(raw_json_schema, converted, null_fields, null_schemas)
    normalized = normalize_schema(converted, null_fields)
    assert normalized["properties"]["maybe"]["default"] is None
    assert normalized["prefixItems"][0]["const"] is None
    assert normalized["allOf"][1]["default"] is None

    class NullableModel(BaseModel):
        maybe: str | None = None

    generator = AsyncAPISchemaGenerator(Litestar([], plugins=[PydanticPlugin()]))
    generator.generate(NullableModel)
    props = next(iter(generator.components().values()))["properties"]
    assert props["maybe"]["default"] is None

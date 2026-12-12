from dataclasses import dataclass

import msgspec
import pytest
from litestar.typing import FieldDefinition

from litestar_asyncapi.asyncapi.schema_generation import AsyncAPISchemaGenerator


@dataclass
class Node:
    children: list["Node"]


class Parent(msgspec.Struct):
    id: int


class Child(Parent, rename="camel", tag="child"):
    user_name: str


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
    assert schema["properties"]["type"]["const"] == "child"


@dataclass
class Left:
    right: "Right | None" = None


@dataclass
class Right:
    left: "Left | None" = None


def test_mutual_recursion_and_finalized_references() -> None:
    generator = AsyncAPISchemaGenerator()
    root = generator.generate(Left)
    components = generator.components()
    assert root == {"$ref": "#/components/schemas/Left"}
    assert "#/components/schemas/Right" in str(components["Left"])
    assert "#/components/schemas/Left" in str(components["Right"])


def test_same_short_names_update_early_references() -> None:
    from dataclasses import make_dataclass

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


def test_nested_and_empty_tuple_cardinality() -> None:

    @dataclass
    class Tuples:
        fixed: tuple[int, str]
        empty: tuple[()]
        variadic: tuple[int, ...]

    generator = AsyncAPISchemaGenerator()
    generator.generate(Tuples)
    properties = next(iter(generator.components().values()))["properties"]
    assert properties["fixed"]["minItems"] == properties["fixed"]["maxItems"] == 2
    assert properties["empty"]["maxItems"] == 0
    assert "maxItems" not in properties["variadic"]
    assert generator.generate(tuple[()])["maxItems"] == 0
    assert "maxItems" not in generator.generate(tuple)
    import importlib

    aliases = vars(importlib.import_module("typing"))
    assert "maxItems" not in generator.generate(aliases["Tuple"])
    assert generator.generate(aliases["Tuple"][()])["maxItems"] == 0


def test_array_like_struct_uses_wire_order_and_accepts_default_tail() -> None:
    class ArrayMessage(msgspec.Struct, array_like=True, tag="message", omit_defaults=True):
        value: int
        label: str = "default"

    generator = AsyncAPISchemaGenerator()
    root = generator.generate(ArrayMessage)
    schemas = generator.components()
    schema = next(iter(schemas.values()))
    assert schema["type"] == "array"
    assert [item.get("const", item.get("type")) for item in schema["items"]] == ["message", "integer", "string"]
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
    from litestar import Litestar
    from litestar.plugins.pydantic import PydanticPlugin
    from pydantic import BaseModel, Field

    class Model(BaseModel):
        user_name: str = Field(alias="userName", min_length=2)
        count: int = Field(gt=0)

    generator = AsyncAPISchemaGenerator(Litestar([], plugins=[PydanticPlugin(prefer_alias=True)]))
    generator.generate(Model)
    props = next(iter(generator.components().values()))["properties"]
    assert props["userName"]["minLength"] == 2
    assert props["count"]["exclusiveMinimum"] == 0


def test_attrs_and_typed_dict_models() -> None:
    import attrs
    from typing_extensions import TypedDict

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
    from typing import Literal

    from litestar.params import Parameter

    generator = AsyncAPISchemaGenerator()
    schema = generator.generate(
        FieldDefinition.from_annotation(str, kwarg_definition=Parameter(min_length=2, max_length=5))
    )
    assert schema["minLength"] == 2 and schema["maxLength"] == 5
    assert generator.generate(list[int])["items"] == {"type": "integer"}
    assert generator.generate(dict[str, int])["additionalProperties"] == {"type": "integer"}
    assert generator.generate(Literal[1])["const"] == 1
    assert "null" in str(generator.generate(int | None))


def test_application_plugin_works_with_openapi_disabled_and_preserves_literals() -> None:
    from litestar import Litestar
    from litestar.openapi.spec import Schema
    from litestar.plugins import OpenAPISchemaPlugin

    class Custom:
        pass

    class CustomPlugin(OpenAPISchemaPlugin):
        def is_plugin_supported_field(self, field_definition):
            return field_definition.annotation is Custom

        def to_openapi_schema(self, field_definition, schema_creator):
            return Schema(
                default={"nested": {"value": None}}, examples=[{"value": None}], prefix_items=[Schema(type="integer")]
            )

    app = Litestar([], openapi_config=None, plugins=[CustomPlugin()], signature_namespace={"Payload": Custom})
    generator = AsyncAPISchemaGenerator(app)
    assert generator.generate("Payload") == {
        "default": {"nested": {"value": None}},
        "examples": [{"value": None}],
        "items": [{"type": "integer"}],
    }


def test_generation_registry_is_independent_from_application_openapi() -> None:
    from litestar import Litestar

    app = Litestar([])
    before = app.openapi_schema.to_schema()
    first = AsyncAPISchemaGenerator(app)
    first.generate(Node)
    assert first.components()
    assert AsyncAPISchemaGenerator(app).components() == {}
    assert app.openapi_schema.to_schema() == before


def test_unsupported_native_output_has_payload_and_handler_context() -> None:
    from litestar import Litestar
    from litestar.exceptions import ImproperlyConfiguredException
    from litestar.openapi.spec import Schema
    from litestar.plugins import OpenAPISchemaPlugin

    class Unsupported:
        pass

    class CustomPlugin(OpenAPISchemaPlugin):
        def is_plugin_supported_field(self, field_definition):
            return field_definition.annotation is Unsupported

        def to_openapi_schema(self, field_definition, schema_creator):
            return Schema(min_contains=2)

    generator = AsyncAPISchemaGenerator(Litestar([], plugins=[CustomPlugin()]))
    with pytest.raises(ImproperlyConfiguredException, match=r"Unsupported.*handler.*minContains"):
        generator.generate(Unsupported, provenance="handler /events")


def test_generation_error_has_one_status_prefix_and_short_annotation() -> None:
    from litestar.exceptions import ImproperlyConfiguredException
    from litestar.params import Parameter

    field = FieldDefinition.from_annotation(int, kwarg_definition=Parameter(schema_extra={"min_contains": 2}))
    with pytest.raises(ImproperlyConfiguredException) as error:
        AsyncAPISchemaGenerator().generate(field, provenance="handler /events")
    message = str(error.value)
    assert message.startswith("500: Cannot generate AsyncAPI payload int for handler /events: Cannot export")
    assert message.count("500:") == 1
    assert "Kwarg" not in message


def test_component_export_error_names_only_the_payloads_that_reach_it() -> None:
    from typing import Annotated

    from litestar.exceptions import ImproperlyConfiguredException
    from litestar.params import Parameter

    @dataclass
    class Broken:
        values: Annotated[list[int], Parameter(schema_extra={"min_contains": 2})]

    @dataclass
    class Holder:
        broken: Broken

    @dataclass
    class Clean:
        value: int

    generator = AsyncAPISchemaGenerator()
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
    from litestar.exceptions import ImproperlyConfiguredException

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
    assert properties["value"] == {"oneOf": [{"type": "integer"}, {"type": "null"}], "default": None}
    assert properties["choice"]["default"] is None
    assert all("default" not in member for member in properties["choice"]["oneOf"])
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


def test_application_tuple_and_struct_plugins_override_native_shapes() -> None:
    from litestar import Litestar
    from litestar.openapi.spec import Schema
    from litestar.plugins import OpenAPISchemaPlugin

    class ArrayMessage(msgspec.Struct, array_like=True):
        value: int

    class OverridePlugin(OpenAPISchemaPlugin):
        def is_plugin_supported_field(self, field_definition):
            return field_definition.annotation in (tuple[int, str], ArrayMessage)

        def to_openapi_schema(self, field_definition, schema_creator):
            return Schema(type="string", pattern="custom")

    generator = AsyncAPISchemaGenerator(Litestar([], plugins=[OverridePlugin()]))
    for annotation in (tuple[int, str], ArrayMessage):
        assert generator.generate(annotation) == {"type": "string", "pattern": "custom"}
    assert generator.components() == {}


def test_unresolved_nested_local_forward_reference_has_context() -> None:
    from litestar.exceptions import ImproperlyConfiguredException

    @dataclass
    class LocalNode:
        value: "LocalNode"

    with pytest.raises(ImproperlyConfiguredException, match=r"LocalNode.*local handler"):
        AsyncAPISchemaGenerator().generate(LocalNode, provenance="local handler")


def test_tuple_bounds_intersect_annotation_constraints() -> None:
    from litestar.params import Parameter

    field = FieldDefinition.from_annotation(tuple[int, str], kwarg_definition=Parameter(min_items=3, max_items=4))
    schema = AsyncAPISchemaGenerator().generate(field)
    assert schema["minItems"] == 3
    assert schema["maxItems"] == 2


def test_tuple_zero_maximum_is_not_dropped() -> None:
    from litestar.params import Parameter

    field = FieldDefinition.from_annotation(tuple[int], kwarg_definition=Parameter(max_items=0))
    schema = AsyncAPISchemaGenerator().generate(field)
    assert schema["minItems"] == 1
    assert schema["maxItems"] == 0


def test_constrained_variadic_tuple_keeps_item_type() -> None:
    import typing

    from litestar.params import Parameter

    generator = AsyncAPISchemaGenerator()
    for annotation in (tuple[int, ...], vars(typing)["Tuple"][int, ...]):
        field = FieldDefinition.from_annotation(annotation, kwarg_definition=Parameter(min_items=1, max_items=3))
        assert generator.generate(field) == {
            "type": "array",
            "items": {"type": "integer"},
            "minItems": 1,
            "maxItems": 3,
        }


def test_zero_bounds_are_not_dropped() -> None:
    from typing import Annotated

    from litestar.params import Parameter

    @dataclass
    class Empty:
        items: Annotated[list[int], Parameter(max_items=0)]
        text: Annotated[str, Parameter(min_length=0, max_length=0)]
        values: Annotated[tuple[int, ...], Parameter(min_items=0, max_items=0)]

    generator = AsyncAPISchemaGenerator()
    generator.generate(Empty)
    properties = next(iter(generator.components().values()))["properties"]
    assert properties["items"]["maxItems"] == 0
    assert properties["text"]["minLength"] == properties["text"]["maxLength"] == 0
    assert properties["values"]["minItems"] == properties["values"]["maxItems"] == 0
    field = FieldDefinition.from_annotation(list[str], kwarg_definition=Parameter(min_items=0))
    assert generator.generate(field)["minItems"] == 0


def test_native_projection_honors_excluded_fields() -> None:
    from dataclasses import dataclass

    from litestar.openapi.spec import Schema

    from litestar_asyncapi._compat import normalize_native_schema

    @dataclass
    class FilteredSchema(Schema):
        internal: str = "private"

        @property
        def _exclude_fields(self):
            return {"internal"}

    assert normalize_native_schema(FilteredSchema(default={"value": None})) == {"default": {"value": None}}


def test_native_projection_uses_aliases_and_references() -> None:
    from litestar.openapi.spec import Reference, Schema

    from litestar_asyncapi._compat import normalize_native_schema

    schema = Schema(
        one_of=[Reference(ref="#/$defs/Item")],
        schema_not=Schema(max_items=0),
        prefix_items=[Schema(min_length=1)],
        property_names=Schema(pattern="^[a-z]+$"),
    )
    assert normalize_native_schema(schema) == {
        "oneOf": [{"$ref": "#/$defs/Item"}],
        "not": {"maxItems": 0},
        "prefixItems": [{"minLength": 1}],
        "propertyNames": {"pattern": "^[a-z]+$"},
    }


def test_explicit_multiformat_bypasses_native_dialect_conversion() -> None:
    from litestar_asyncapi.spec import MultiFormatSchema

    schema = MultiFormatSchema("application/schema+json;version=draft-2020-12", {"unevaluatedProperties": False})
    assert AsyncAPISchemaGenerator().generate(schema) == schema.to_schema()


@pytest.mark.parametrize("keyword", ["const", "default"])
def test_explicit_schema_extra_null_preserves_presence(keyword: str) -> None:
    from typing import Any

    from litestar.params import Parameter

    field = FieldDefinition.from_annotation(Any, kwarg_definition=Parameter(schema_extra={keyword: None}))
    assert AsyncAPISchemaGenerator().generate(field) == {keyword: None}


def test_mixed_literal_types_generate_listener_and_decorator_documents() -> None:
    from typing import Literal

    from litestar import Litestar, WebSocket, websocket, websocket_listener

    from litestar_asyncapi import AsyncAPIConfig, asyncapi_message, asyncapi_operation
    from litestar_asyncapi.asyncapi.generator import AsyncAPIGenerator

    @websocket_listener("/literal")
    async def listener(data: Literal[1] | None) -> None:
        return None

    @asyncapi_operation(action="receive")
    @asyncapi_message(action="receive", payload=Literal[1] | None)
    @websocket("/decorated")
    async def decorated(socket: WebSocket) -> None:
        return None

    app = Litestar([listener, decorated])
    document = AsyncAPIGenerator(app=app, config=AsyncAPIConfig()).build_schema()
    for channel in document["channels"].values():
        payload = next(iter(channel["messages"].values()))["payload"]
        assert set(payload["type"]) == {"integer", "null"}


def test_component_schema_names_match_litestar_openapi_names() -> None:
    from dataclasses import make_dataclass

    from litestar import Litestar, post, websocket_listener
    from litestar.params import JSONBody
    from pydantic import BaseModel

    from litestar_asyncapi import AsyncAPIPlugin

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

    assert set(plugin.get_asyncapi_schema(app)["components"]["schemas"]) == set(openapi_components)
    assert len(openapi_components) == 6


def test_native_projection_aligns_in_and_not_and_evaluates_exclude_once() -> None:
    from dataclasses import dataclass

    from litestar.enums import ParamType
    from litestar.openapi.spec import Parameter, Schema

    from litestar_asyncapi._compat import normalize_native_schema

    calls = 0

    @dataclass
    class CountingSchema(Schema):
        internal: str = "secret"

        @property
        def _exclude_fields(self):
            nonlocal calls
            calls += 1
            return {"internal"}

    param = Parameter(name="q", param_in=ParamType.QUERY)
    assert normalize_native_schema(param)["in"] == "query"
    assert normalize_native_schema(Schema(schema_not=Schema())) == {"not": {}}
    assert normalize_native_schema(CountingSchema(type="string")) == {"type": "string"}
    assert calls == 1


def test_compat_boundary_and_deterministic_channels_plugin_order() -> None:
    import inspect

    from litestar import Litestar
    from litestar.channels import ChannelsPlugin
    from litestar.channels.backends.memory import MemoryChannelsBackend

    from litestar_asyncapi._compat import iter_channels_plugins
    from litestar_asyncapi.asyncapi.schema_generation import schema as schema_module

    assert "schema_registry" not in inspect.getsource(schema_module)
    first = ChannelsPlugin(MemoryChannelsBackend(), channels=["first"])
    second = ChannelsPlugin(MemoryChannelsBackend(), channels=["second"])
    app = Litestar([], plugins=[first, second])
    assert iter_channels_plugins(app) == (first, second)


def test_zero_numeric_bounds_and_repeated_array_like_struct_and_default_app_cache() -> None:
    from typing import Annotated

    from litestar.params import Parameter

    from litestar_asyncapi.asyncapi.schema_generation.schema import _component_references, _default_app

    class Row(msgspec.Struct, array_like=True):
        code: int
        label: str

    class Holder(msgspec.Struct):
        first: Row
        second: Row
        opt_ge_le: Annotated[int | None, Parameter(ge=0, le=0)] = None
        opt_gt_lt: Annotated[float | None, Parameter(gt=0, lt=0)] = None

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

    row_field = FieldDefinition.from_annotation(Row)
    registered_row = gen._creator.schema_registry.from_reference(
        gen._creator.schema_registry.get_reference_for_field_definition(row_field)  # type: ignore[arg-type]
    )
    assert len(registered_row.references) == 3

    assert _component_references({"$ref": "#/components/schemas/a~1b~0c%20d"}) == {"a/b~c d"}
    second_gen = AsyncAPISchemaGenerator()
    assert _default_app() is gen._app is second_gen._app
    assert gen._creator is not second_gen._creator

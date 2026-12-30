"""Unit tests for wire example generation and normalization."""

import sys
from dataclasses import dataclass
from decimal import Decimal
from random import getstate
from typing import Any, TypedDict
from uuid import UUID

import attrs
import msgspec
import pytest
from faker import Faker
from litestar import Litestar
from litestar.exceptions import MissingDependencyException
from litestar.params import KwargDefinition
from litestar.plugins.pydantic import PydanticPlugin
from litestar.typing import FieldDefinition
from polyfactory.factories.base import BaseFactory
from polyfactory.factories.dataclass_factory import DataclassFactory
from pydantic import BaseModel, Field
from pydantic.fields import PydanticUndefined

from litestar_asyncapi import AsyncAPIConfig
from litestar_asyncapi._compat import example_value
from litestar_asyncapi.asyncapi.schema_generation import AsyncAPISchemaGenerator
from litestar_asyncapi.asyncapi.utils.examples import generate_example, normalize_examples
from litestar_asyncapi.spec import MessageExample
from litestar_asyncapi.spec.base import UNSET


@dataclass
class _DataclassPayload:
    value: int


class _TypedDictPayload(TypedDict):
    value: int


def test_fixed_tuple_example_has_both_positions() -> None:
    example = generate_example(
        FieldDefinition.from_annotation(tuple[int, str]), config=AsyncAPIConfig(create_examples=True)
    )
    assert isinstance(example, list)
    assert len(example) == 2
    assert isinstance(example[0], int)
    assert isinstance(example[1], str)


def test_generation_disabled_distinguishes_null() -> None:
    assert generate_example(FieldDefinition.from_annotation(int), config=AsyncAPIConfig()) is UNSET
    assert (
        generate_example(FieldDefinition.from_annotation(type(None)), config=AsyncAPIConfig(create_examples=True))
        is None
    )


@pytest.mark.parametrize("annotation", [_DataclassPayload, _TypedDictPayload])
def test_native_model_and_typed_dict_examples(annotation: Any) -> None:
    value = generate_example(FieldDefinition.from_annotation(annotation), config=AsyncAPIConfig(create_examples=True))
    assert isinstance(value["value"], int)


def test_msgspec_alias_tag_and_tuple_examples_match_wire_types() -> None:
    class Payload(msgspec.Struct, rename="camel", tag="payload"):
        user_name: str
        pair: tuple[int, str]

    example = generate_example(FieldDefinition.from_annotation(Payload), config=AsyncAPIConfig(create_examples=True))
    assert "userName" in example and example["type"] == "payload"
    assert len(example["pair"]) == 2
    assert isinstance(msgspec.convert(example, type=Payload), Payload)


def test_examples_use_application_encoders_and_preserve_metadata() -> None:
    class Custom:
        pass

    app = Litestar([], type_encoders={Custom: lambda value: "encoded"})
    identifier = UUID("00000000-0000-0000-0000-000000000001")
    example = MessageExample(
        payload={"amount": Decimal("1.25"), "id": identifier, "custom": Custom(), "nil": None},
        headers={"h": None},
        name="named",
        summary="summary",
    )
    result = normalize_examples([example, None], app=app)
    assert result[0].to_schema() == {
        "payload": {"amount": "1.25", "id": str(identifier), "custom": "encoded", "nil": None},
        "headers": {"h": None},
        "name": "named",
        "summary": "summary",
    }
    assert result[1].to_schema() == {"payload": None}
    assert normalize_examples([], app=app) == []


def test_generation_does_not_mutate_shared_random_state() -> None:
    @dataclass
    class Payload:
        value: int

    class Registered(DataclassFactory[Payload]):
        __model__ = Payload
        __set_as_default_factory_for_type__ = True

    random_state = getstate()
    base_state = DataclassFactory.__random__.getstate()
    registered_state = Registered.__random__.getstate()
    faker_state = Faker().random.getstate()
    example = generate_example(FieldDefinition.from_annotation(Payload), config=AsyncAPIConfig(create_examples=True))
    assert isinstance(example["value"], int)
    assert getstate() == random_state
    assert DataclassFactory.__random__.getstate() == base_state
    assert Registered.__random__.getstate() == registered_state
    assert Faker().random.getstate() == faker_state


def test_unsupported_generation_warns_and_omits() -> None:
    class RequiredArgument:
        def __init__(self, value: int) -> None:
            self.value = value

    with pytest.warns(UserWarning, match="Omitting automatic AsyncAPI example"):
        assert (
            generate_example(
                FieldDefinition.from_annotation(RequiredArgument), config=AsyncAPIConfig(create_examples=True)
            )
            is UNSET
        )


def test_required_recursive_example_is_omitted_with_warning() -> None:
    @dataclass
    class Required:
        child: "Required"

    with pytest.warns(UserWarning, match="Omitting automatic AsyncAPI example"):
        assert (
            generate_example(FieldDefinition.from_annotation(Required), config=AsyncAPIConfig(create_examples=True))
            is UNSET
        )


def test_create_examples_rejects_non_bool() -> None:
    with pytest.raises(TypeError, match="create_examples must be a bool"):
        AsyncAPIConfig(create_examples={int: object()})  # type: ignore[arg-type]


def test_unchecked_direct_constraints_omit_automatic_example() -> None:
    field = FieldDefinition.from_annotation(str, kwarg_definition=KwargDefinition(min_length=100))
    with pytest.warns(UserWarning, match="direct Parameter constraints"):
        assert generate_example(field, config=AsyncAPIConfig(create_examples=True)) is UNSET


@pytest.mark.parametrize("prefer_alias", [False, True])
def test_generated_decimal_uuid_and_pydantic_aliases(prefer_alias: bool) -> None:
    class Payload(BaseModel):
        user_name: str = Field(alias="userName", min_length=3)
        amount: Decimal
        identifier: UUID

    app = Litestar([], plugins=[PydanticPlugin(prefer_alias=prefer_alias)])
    example = generate_example(
        FieldDefinition.from_annotation(Payload), config=AsyncAPIConfig(create_examples=True), app=app
    )
    key = "userName" if prefer_alias else "user_name"
    assert key in example
    generator = AsyncAPISchemaGenerator(app)
    generator.generate(Payload, mode="encode")
    assert key in next(iter(generator.components().values()))["properties"]
    assert isinstance(example["amount"], str)
    assert isinstance(example["identifier"], str)
    assert isinstance(
        Payload.model_validate({
            "userName": example[key],
            "amount": example["amount"],
            "identifier": example["identifier"],
        }),
        Payload,
    )


def test_attrs_and_no_private_example_factory_import(monkeypatch: pytest.MonkeyPatch) -> None:
    @attrs.define
    class AttrsPayload:
        name: str
        count: int

    @dataclass
    class DcPayload:
        value: int

    class StructPayload(msgspec.Struct):
        label: str

    class DictPayload(TypedDict):
        ok: bool

    monkeypatch.setitem(sys.modules, "litestar._openapi.schema_generation.examples", None)
    monkeypatch.setitem(sys.modules, "pydantic", None)
    cfg = AsyncAPIConfig(create_examples=True)
    attrs_ex = generate_example(FieldDefinition.from_annotation(AttrsPayload), config=cfg)
    assert isinstance(attrs_ex["name"], str)
    assert isinstance(attrs_ex["count"], int)
    assert isinstance(generate_example(FieldDefinition.from_annotation(DcPayload), config=cfg)["value"], int)
    assert isinstance(generate_example(FieldDefinition.from_annotation(StructPayload), config=cfg)["label"], str)
    assert isinstance(generate_example(FieldDefinition.from_annotation(DictPayload), config=cfg)["ok"], bool)


def test_unset_union_and_plugin_sentinels() -> None:
    cfg = AsyncAPIConfig(create_examples=True)
    app = Litestar([], plugins=[PydanticPlugin()])

    single_unset = generate_example(FieldDefinition.from_annotation(int | msgspec.UnsetType), config=cfg, app=app)
    assert isinstance(single_unset, int) and not isinstance(single_unset, bool)

    multi_unset = generate_example(FieldDefinition.from_annotation(int | str | msgspec.UnsetType), config=cfg, app=app)
    assert isinstance(multi_unset, (int, str))

    assert isinstance(
        generate_example(FieldDefinition.from_annotation(int, default=msgspec.UNSET), config=cfg, app=app), int
    )
    assert isinstance(
        generate_example(FieldDefinition.from_annotation(int, default=PydanticUndefined), config=cfg, app=app), int
    )


def test_unserializable_default_raises_warning_and_returns_unset() -> None:
    class Opaque:
        pass

    field = FieldDefinition.from_annotation(Opaque, default=Opaque())
    with pytest.warns(UserWarning, match="Omitting automatic AsyncAPI example"):
        assert generate_example(field, config=AsyncAPIConfig(create_examples=True)) is UNSET


def test_example_factory_forwards_extra_get_or_create_factory_kwargs(monkeypatch: pytest.MonkeyPatch) -> None:
    seen_kwargs: list[dict[str, Any]] = []
    original_get_field_value = BaseFactory.get_field_value.__func__
    original_get_or_create = BaseFactory._get_or_create_factory.__func__

    def wrapped_get_or_create(cls: Any, model: type[Any], *args: Any, **kwargs: Any) -> Any:
        seen_kwargs.append(dict(kwargs))
        return original_get_or_create(cls, model)

    def wrapped_get_field_value(cls: Any, field_meta: Any, *args: Any, **kwargs: Any) -> Any:
        if field_meta.annotation is _DataclassPayload:
            return cls._get_or_create_factory(model=_DataclassPayload, build_context={"seen_models": set()}).build()
        return original_get_field_value(cls, field_meta, *args, **kwargs)

    monkeypatch.setattr(BaseFactory, "_get_or_create_factory", classmethod(wrapped_get_or_create))
    monkeypatch.setattr(BaseFactory, "get_field_value", classmethod(wrapped_get_field_value))
    example = generate_example(
        FieldDefinition.from_annotation(_DataclassPayload), config=AsyncAPIConfig(create_examples=True)
    )
    assert isinstance(example["value"], int)
    assert seen_kwargs == [{"build_context": {"seen_models": set()}}]


@pytest.mark.parametrize("package", ["faker", "polyfactory"])
def test_missing_examples_dependency_raises_with_examples_extra(monkeypatch: pytest.MonkeyPatch, package: str) -> None:
    prefix = f"{package}."
    for name in [package, *(key for key in sys.modules if key.startswith(prefix))]:
        monkeypatch.setitem(sys.modules, name, None)
    with pytest.raises(MissingDependencyException, match=rf"{package}.*litestar-asyncapi\[examples\]"):
        example_value(FieldDefinition.from_annotation(int))

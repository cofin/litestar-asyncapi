from litestar_asyncapi.spec import Reference, Schema, SchemaType


def test_schema_serialization_aliases_and_composition() -> None:
    schema = Schema(
        type=SchemaType.OBJECT,
        not_=Schema(type=SchemaType.NULL),
        one_of=[Schema(type=SchemaType.STRING), Schema(type=SchemaType.INTEGER)],
    )

    data = schema.to_schema()
    assert data["type"] == "object"
    assert "not" in data
    assert data["not"]["type"] == "null"
    assert data["oneOf"][0]["type"] == "string"


def test_schema_accepts_boolean_and_dict_subschemas() -> None:
    schema = Schema(
        properties={"flag": True, "meta": {"type": "string"}},
        additional_properties=False,
        items={"type": "integer"},
        prefix_items=[True, Reference("#/components/schemas/Item")],
        all_of=[True, {"type": "object"}],
        any_of=[False],
        not_=False,
    )
    data = schema.to_schema()
    assert data["properties"] == {"flag": True, "meta": {"type": "string"}}
    assert data["additionalProperties"] is False
    assert data["not"] is False
    assert data["anyOf"] == [False]

import { expect, test } from 'vitest';
import { reactView, scalarView } from '../view';

test('view unwraps compatible schemas, translates booleans and preserves all literal values', () => {
  const literal = { schemaFormat: 'application/schema+json;version=draft-07', schema: false, $ref: '#/components/schemas/Test/schema' };
  const document = { components: { schemas: { Test: { schemaFormat: literal.schemaFormat, schema: { properties: { denied: false, allowed: true }, example: literal, default: null } }, Ref: { $ref: '#/components/schemas/Test/schema/properties/denied' } } } };
  const result = reactView(document);
  expect(result.components.schemas.Test).toEqual({ properties: { denied: { not: {} }, allowed: {} }, example: literal, default: null });
  expect(result.components.schemas.Ref.$ref).toBe('#/components/schemas/Test/properties/denied');
  expect(document.components.schemas.Test.schema.properties.denied).toBe(false);
});

test('unknown formats and schema-looking literal keys remain untouched', () => {
  const document = { channels: { example: { messages: { default: { payload: { schemaFormat: 'application/avro', schema: { items: false } }, examples: [{ payload: false }] } } } } };
  expect(reactView(document)).toEqual(document);
});

test('nested schema annotations cannot masquerade as a MultiFormat envelope', () => {
  const nested = { type: 'string', schemaFormat: 'application/schema+json;version=draft-07', schema: false };
  const document = { components: { schemas: { Test: { properties: { value: nested } } } } };
  expect(reactView(document)).toEqual(document);
});

test('known websocket binding schema references follow unwrapped components', () => {
  const reference = { $ref: '#/components/schemas/Query/schema' };
  const document = { channels: { test: { bindings: { ws: { query: reference } } } }, components: { channelBindings: { Test: { ws: { headers: reference } } }, schemas: { Query: { schemaFormat: 'application/schema+json;version=draft-07', schema: { type: 'object' } } } } };
  const result = reactView(document);
  expect(result.channels.test.bindings.ws.query.$ref).toBe('#/components/schemas/Query');
  expect(result.components.channelBindings.Test.ws.headers.$ref).toBe('#/components/schemas/Query');
  expect(reference.$ref).toBe('#/components/schemas/Query/schema');
});

test('percent-encoded and raw percent $ref segments rewrite per token without corruption or URIError', () => {
  const document = {
    components: {
      schemas: {
        'My%Schema': {
          schemaFormat: 'application/schema+json;version=draft-07',
          schema: {
            properties: {
              'a?b#c 100%': { type: 'string' },
              '100%': { type: 'string' },
            },
          },
        },
        EncodedRef: { $ref: '#/components/schemas/My%25Schema/schema/properties/a%3Fb%23c%20100%25' },
        RawPercentRef: { $ref: '#/components/schemas/My%Schema/schema/properties/100%' },
      },
    },
  };
  const result = reactView(document);
  expect(result.components.schemas.EncodedRef.$ref).toBe('#/components/schemas/My%25Schema/properties/a%3Fb%23c%20100%25');
  expect(result.components.schemas.RawPercentRef.$ref).toBe('#/components/schemas/My%25Schema/properties/100%25');
});

test('scalarView converts fixed-length tuples to indexed variants without mutating input', () => {
  const document = {
    channels: {
      events: {
        messages: {
          Pair: {
            payload: {
              type: 'array',
              items: [
                { type: 'string', description: 'FIRST' },
                { type: 'integer', title: 'Count', description: 'SECOND' },
              ],
              additionalItems: false,
              minItems: 2,
              maxItems: 2,
            },
          },
        },
      },
    },
  };
  const result = scalarView(document);
  expect(result.channels.events.messages.Pair.payload).toEqual({
    type: 'array',
    minItems: 2,
    maxItems: 2,
    items: {
      anyOf: [
        { type: 'string', title: '[0]', description: 'FIRST' },
        { type: 'integer', title: '[1] Count', description: 'SECOND' },
      ],
    },
  });
  expect(Array.isArray(document.channels.events.messages.Pair.payload.items)).toBe(true);
});

test('scalarView unwraps single-element tuples and appends additionalItems variants', () => {
  const document = {
    components: {
      schemas: {
        Single: { type: 'array', items: [{ type: 'string' }], additionalItems: false },
        VariadicSchema: {
          type: 'array',
          items: [{ type: 'string' }],
          additionalItems: { type: 'number', title: 'Extra' },
        },
        VariadicTrue: { type: 'array', items: [{ type: 'string' }], additionalItems: true },
        Empty: { type: 'array', items: [] },
      },
    },
  };
  const result = scalarView(document);
  expect(result.components.schemas.Single).toEqual({ type: 'array', items: { type: 'string', title: '[0]' } });
  expect(result.components.schemas.VariadicSchema).toEqual({
    type: 'array',
    items: { anyOf: [{ type: 'string', title: '[0]' }, { type: 'number', title: '[...] Extra' }] },
  });
  expect(result.components.schemas.VariadicTrue).toEqual({
    type: 'array',
    items: {
      anyOf: [
        { type: 'string', title: '[0]' },
        { title: '[...] Additional items', description: 'Accepts any additional value.' },
      ],
    },
  });
  expect(result.components.schemas.Empty).toEqual({ type: 'array' });
});

test('scalarView preserves MultiFormat envelopes, foreign formats, literals, and $ref tuple items', () => {
  const literal = { type: 'array', items: [{ type: 'string' }, { type: 'integer' }] };
  const document = {
    channels: {
      events: {
        messages: {
          Wrapped: {
            payload: {
              schemaFormat: 'application/schema+json;version=draft-07',
              schema: {
                type: 'object',
                properties: {
                  tuple: {
                    type: 'array',
                    items: [{ $ref: '#/components/schemas/Item' }, false],
                  },
                },
                example: literal,
              },
            },
            examples: [{ payload: literal }],
          },
          Avro: {
            payload: { schemaFormat: 'application/avro', schema: literal },
          },
        },
      },
    },
    components: { schemas: { Item: { type: 'string' } } },
  };
  const result = scalarView(document);
  const wrapped = result.channels.events.messages.Wrapped.payload;
  expect(wrapped.schemaFormat).toBe('application/schema+json;version=draft-07');
  expect(wrapped.schema.properties.tuple.items).toEqual({
    anyOf: [
      { allOf: [{ $ref: '#/components/schemas/Item' }], title: '[0]' },
      { title: '[1]', not: {}, description: 'Accepts no value.' },
    ],
  });
  expect(wrapped.schema.example).toEqual(literal);
  expect(result.channels.events.messages.Wrapped.examples[0].payload).toEqual(literal);
  expect(result.channels.events.messages.Avro.payload.schema).toEqual(literal);
});

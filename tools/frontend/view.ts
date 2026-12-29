type Document = Record<string, any>;
const schemaMaps = ['properties', 'patternProperties', 'definitions', '$defs', 'dependentSchemas'];
const schemaSingles = ['additionalProperties', 'additionalItems', 'contains', 'not', 'if', 'then', 'else', 'propertyNames', 'unevaluatedProperties', 'unevaluatedItems'];
const schemaArrays = ['allOf', 'anyOf', 'oneOf', 'prefixItems'];
const compatible = new Set(['application/schema+json;version=draft-07', 'application/schema+json;version=draft-07;charset=utf-8']);
const escape = (token: string) => token.replaceAll('~', '~0').replaceAll('/', '~1');
const decodeSegment = (token: string) => {
  try {
    return decodeURIComponent(token);
  } catch {
    return token;
  }
};
const matchesPrefix = (segments: string[], prefix: string[]) =>
  segments.length >= prefix.length && prefix.every((token, index) => segments[index] === token);

/** Adapt only the disposable React view, leaving canonical downloads and literal data unchanged. */
export function reactView(document: Document): Document {
  const view = structuredClone(document);
  const moves: [string[], string[]][] = [];
  const references: Document[] = [];
  const object = (value: any): value is Document => value !== null && typeof value === 'object' && !Array.isArray(value);
  function schema(value: any, path: string[], envelope = false): any {
    if (value === false) return { not: {} };
    if (value === true) return {};
    if (!object(value)) return value;
    if (envelope && compatible.has(value.schemaFormat) && Object.hasOwn(value, 'schema')) {
      moves.push([[...path, 'schema'], path]);
      return schema(value.schema, path);
    }
    if (typeof value.$ref === 'string') references.push(value);
    for (const key of schemaMaps) if (object(value[key])) {
      for (const name of Object.keys(value[key])) value[key][name] = schema(value[key][name], [...path, key, escape(name)]);
    }
    for (const key of schemaSingles) if (Object.hasOwn(value, key)) value[key] = schema(value[key], [...path, key]);
    for (const key of schemaArrays) if (Array.isArray(value[key])) value[key] = value[key].map((item: any, index: number) => schema(item, [...path, key, String(index)]));
    if (Array.isArray(value.items)) value.items = value.items.map((item: any, index: number) => schema(item, [...path, 'items', String(index)]));
    else if (Object.hasOwn(value, 'items')) value.items = schema(value.items, [...path, 'items']);
    if (object(value.dependencies)) for (const name of Object.keys(value.dependencies)) {
      if (!Array.isArray(value.dependencies[name])) value.dependencies[name] = schema(value.dependencies[name], [...path, 'dependencies', escape(name)]);
    }
    return value;
  }
  function message(value: any, path: string[]) {
    if (!object(value)) return;
    for (const key of ['payload', 'headers']) if (Object.hasOwn(value, key)) value[key] = schema(value[key], [...path, key], true);
    if (Array.isArray(value.traits)) value.traits.forEach((item: any, index: number) => message(item, [...path, 'traits', String(index)]));
  }
  function channels(values: any, base: string[]) {
    if (!object(values)) return;
    for (const [key, channel] of Object.entries(values)) if (object(channel)) {
      for (const [name, value] of Object.entries(channel.messages || {})) message(value, [...base, escape(key), 'messages', escape(name)]);
      binding(channel.bindings, [...base, escape(key), 'bindings']);
    }
  }
  function binding(value: any, path: string[]) {
    if (!object(value?.ws)) return;
    for (const key of ['query', 'headers']) if (Object.hasOwn(value.ws, key)) value.ws[key] = schema(value.ws[key], [...path, 'ws', key]);
  }
  for (const [key, value] of Object.entries(view.components?.channelBindings || {})) binding(value, ['components', 'channelBindings', escape(key)]);
  channels(view.channels, ['channels']);
  channels(view.components?.channels, ['components', 'channels']);
  for (const key of ['messages', 'messageTraits']) for (const [name, value] of Object.entries(view.components?.[key] || {})) message(value, ['components', key, escape(name)]);
  for (const [name, value] of Object.entries(view.components?.schemas || {})) view.components.schemas[name] = schema(value, ['components', 'schemas', escape(name)], true);
  moves.sort((a, b) => b[0].length - a[0].length);
  for (const value of references) {
    if (!value.$ref.startsWith('#/')) continue;
    const segments = value.$ref.slice(2).split('/').map(decodeSegment);
    const move = moves.find(([from]) => matchesPrefix(segments, from));
    if (move) {
      const rewritten = [...move[1], ...segments.slice(move[0].length)];
      value.$ref = rewritten.length ? '#/' + rewritten.map(encodeURIComponent).join('/') : '#';
    }
  }
  return view;
}

const isScalarJsonSchemaFormat = (format: unknown): boolean => {
  if (typeof format !== 'string') return false;
  const mediaType = format.split(';')[0]?.trim().toLowerCase() ?? '';
  return [
    'application/schema+json',
    'application/schema+yaml',
    'application/vnd.aai.asyncapi',
    'application/vnd.aai.asyncapi+json',
    'application/vnd.aai.asyncapi+yaml',
    'application/vnd.oai.openapi',
    'application/vnd.oai.openapi+json',
    'application/vnd.oai.openapi+yaml',
  ].includes(mediaType);
};

/** Adapt Draft-07 positional tuples for the disposable Scalar view, leaving canonical downloads unchanged. */
export function scalarView(document: Document): Document {
  const view = structuredClone(document);
  const object = (value: any): value is Document => value !== null && typeof value === 'object' && !Array.isArray(value);
  const labeled = (item: any, label: string): any => {
    if (item === false) return { title: label, not: {}, description: 'Accepts no value.' };
    if (item === true) return { title: label, description: 'Accepts any value.' };
    if (!object(item)) return item;
    const title = typeof item.title === 'string' && item.title.length > 0 ? `${label} ${item.title}` : label;
    if (typeof item.$ref === 'string') return { allOf: [item], title };
    return { ...item, title };
  };
  function schema(value: any, envelope = false): any {
    if (!object(value)) return value;
    if (envelope && Object.hasOwn(value, 'schemaFormat') && Object.hasOwn(value, 'schema')) {
      if (isScalarJsonSchemaFormat(value.schemaFormat)) value.schema = schema(value.schema);
      return value;
    }
    for (const key of schemaMaps) if (object(value[key])) {
      for (const name of Object.keys(value[key])) value[key][name] = schema(value[key][name]);
    }
    for (const key of schemaSingles) if (Object.hasOwn(value, key)) value[key] = schema(value[key]);
    for (const key of schemaArrays) if (Array.isArray(value[key])) value[key] = value[key].map((item: any) => schema(item));
    if (Array.isArray(value.items)) {
      const tupleItems = value.items.map((item: any, index: number) => labeled(schema(item), `[${index}]`));
      if (object(value.additionalItems)) {
        tupleItems.push(labeled(schema(value.additionalItems), '[...]'));
        delete value.additionalItems;
      } else if (value.additionalItems === true) {
        tupleItems.push({ title: '[...] Additional items', description: 'Accepts any additional value.' });
        delete value.additionalItems;
      } else if (value.additionalItems === false) {
        delete value.additionalItems;
      }
      if (tupleItems.length === 0) delete value.items;
      else if (tupleItems.length === 1) value.items = tupleItems[0];
      else value.items = { anyOf: tupleItems };
    } else if (Object.hasOwn(value, 'items')) {
      value.items = schema(value.items);
    }
    if (object(value.dependencies)) for (const name of Object.keys(value.dependencies)) {
      if (!Array.isArray(value.dependencies[name])) value.dependencies[name] = schema(value.dependencies[name]);
    }
    return value;
  }
  function message(value: any) {
    if (!object(value)) return;
    for (const key of ['payload', 'headers']) if (Object.hasOwn(value, key)) value[key] = schema(value[key], true);
    if (Array.isArray(value.traits)) value.traits.forEach((item: any) => message(item));
  }
  function binding(value: any) {
    if (!object(value?.ws)) return;
    for (const key of ['query', 'headers']) if (Object.hasOwn(value.ws, key)) value.ws[key] = schema(value.ws[key]);
  }
  function channels(values: any) {
    if (!object(values)) return;
    for (const channel of Object.values(values)) if (object(channel)) {
      for (const value of Object.values(channel.messages || {})) message(value);
      binding(channel.bindings);
    }
  }
  for (const value of Object.values(view.components?.channelBindings || {})) binding(value);
  channels(view.channels);
  channels(view.components?.channels);
  for (const key of ['messages', 'messageTraits']) for (const value of Object.values(view.components?.[key] || {})) message(value);
  for (const [name, value] of Object.entries(view.components?.schemas || {})) view.components.schemas[name] = schema(value, true);
  return view;
}

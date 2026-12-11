import { createElement, type ComponentType } from 'react';
import { PluginSlot, type AsyncApiPlugin, type ComponentSlotProps, type PluginAPI } from '@asyncapi/react-component';
import { createWsPlugin } from 'asyncapi-ws-plugin';

const containers: unknown[] = ['object', 'array'];

function isNullSchema(schema: unknown): boolean {
  if (typeof schema !== 'object' || schema === null) return false;
  const { type } = schema as Record<string, unknown>;
  return type === 'null' || (Array.isArray(type) && type.length > 0 && type.every(member => member === 'null'));
}

function isConflictingAllOfBranch(schema: unknown, seen: WeakSet<object>): boolean {
  if (schema === false) return true;
  if (typeof schema !== 'object' || schema === null) return false;
  const record = schema as Record<string, unknown>;
  const { type, not, allOf } = record;
  if (
    not !== null
    && typeof not === 'object'
    && !Array.isArray(not)
    && Object.keys(not as object).every(key => key.startsWith('x-parser-'))
  ) {
    return true;
  }
  if (typeof type === 'string') return !containers.includes(type);
  if (Array.isArray(type)) {
    return !type.some(member => containers.includes(member)) || type.some(member => member !== 'null' && !containers.includes(member));
  }
  if (Array.isArray(allOf) && !seen.has(schema)) {
    seen.add(schema);
    const conflict = allOf.some(branch => isConflictingAllOfBranch(branch, seen));
    seen.delete(schema);
    return conflict;
  }
  return false;
}

function isJsonContainer(schema: unknown, seen = new WeakSet<object>()): boolean {
  if (typeof schema !== 'object' || schema === null || seen.has(schema)) return false;
  const { type, oneOf, anyOf, allOf } = schema as Record<string, unknown>;
  if (typeof type === 'string') return containers.includes(type);
  if (Array.isArray(type)) {
    return type.some(member => containers.includes(member)) && type.every(member => member === 'null' || containers.includes(member));
  }
  seen.add(schema);
  try {
    if (Array.isArray(oneOf) || Array.isArray(anyOf)) {
      const members = Array.isArray(oneOf) ? oneOf : (anyOf as unknown[]);
      return (
        members.length > 0
        && members.some(member => isJsonContainer(member, seen))
        && members.every(member => isJsonContainer(member, seen) || isNullSchema(member))
      );
    }
    if (Array.isArray(allOf)) {
      return (
        allOf.length > 0
        && !allOf.some(branch => isConflictingAllOfBranch(branch, seen))
        && allOf.some(branch => isJsonContainer(branch, seen))
      );
    }
    return false;
  } finally {
    seen.delete(schema);
  }
}

export function supportsWire(context: ComponentSlotProps<PluginSlot.OPERATION>['context']): boolean {
  const messages = [...context.operation.messages().all(), ...(context.operation.reply()?.messages().all() ?? [])];
  return messages.length > 0 && messages.every(message => {
    const value = message.json();
    const payload = message.payload()?.json();
    return message.contentType()?.split(';')[0].trim().toLowerCase() === 'application/json'
      && [undefined, 'text'].includes(value['x-websocket-mode'])
      && isJsonContainer(payload);
  });
}

export function interactivePlugin(onStatus: (data: unknown) => void): AsyncApiPlugin {
  const upstream = createWsPlugin({ allowUrlEditing: false });
  return {
    ...upstream,
    install(api) {
      api.on("ws:status", onStatus);
      const registerComponent: PluginAPI['registerComponent'] = (slot, component, options) => {
        if (slot !== PluginSlot.OPERATION) return api.registerComponent(slot, component, options);
        const Original = component as ComponentType<ComponentSlotProps<PluginSlot.OPERATION>>;
        const Supported = (props: ComponentSlotProps<PluginSlot.OPERATION>) => supportsWire(props.context)
          ? createElement(Original, props)
          : createElement('p', { role: 'note' }, 'Interactive sending is unavailable for this wire format. Only JSON text object and array contracts are supported; use the schema download for the complete contract.');
        api.registerComponent(PluginSlot.OPERATION, Supported, options);
      };
      return upstream.install({ ...api, registerComponent });
    },
    uninstall(api) { return upstream.uninstall?.(api); },
  };
}

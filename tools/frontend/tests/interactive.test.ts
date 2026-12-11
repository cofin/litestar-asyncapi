import { describe, it, expect } from 'vitest';
import { PluginSlot } from '@asyncapi/react-component';
import { parseForReact } from '../parse';
import { supportsWire } from '../interactive';

async function supported(payload: unknown, extra: Record<string, unknown> = {}, reply?: Record<string, unknown>, schemas?: Record<string, unknown>) {
  const message = { payload, contentType: 'application/json', ...extra };
  const schema = { asyncapi: '3.1.0', info: {title:'Test',version:'1'},
    channels: {events: {address:'/events', messages:{message}}, ...(reply ? {replies:{address:'/replies',messages:{reply}}} : {})},
    operations:{listen:{action:'receive', channel:{$ref:'#/channels/events'}, messages:[{$ref:'#/channels/events/messages/message'}],
      ...(reply ? {reply:{channel:{$ref:'#/channels/replies'},messages:[{$ref:'#/channels/replies/messages/reply'}]}} : {})}},
    ...(schemas ? {components:{schemas}} : {}) };
  const document = await parseForReact(schema);
  return supportsWire({slot:PluginSlot.OPERATION, document, operation:document.operations().get('listen')!,channel:document.channels().get('events')!,channelName:'events',type:'subscribe' as never});
}

describe('upstream wire-format boundary', () => {
  it('accepts JSON object/array contracts', async () => {
    expect(await supported({type:'object'})).toBe(true);
    expect(await supported({type:'array',items:{type:'string'}})).toBe(true);
  });
  it('accepts nullable object types, nullable unions, and valid allOf containers', async () => {
    expect(await supported({type:['object','null']})).toBe(true);
    expect(await supported({oneOf:[{type:'object',properties:{a:{type:'string'}}},{type:'object'}]})).toBe(true);
    expect(await supported({anyOf:[{type:'object'},{type:'array'}]})).toBe(true);
    expect(await supported({anyOf:[{type:'object'},{type:'null'}]})).toBe(true);
    expect(await supported({oneOf:[{type:'array'},{type:'null'}]})).toBe(true);
    expect(await supported({allOf:[{type:'object',properties:{a:{type:'string'}}},{description:'meta'}]})).toBe(true);
    expect(await supported({allOf:[{$ref:'#/components/schemas/Object'},{description:'wrapped'}]}, {}, undefined, {Object:{type:'object'}})).toBe(true);
  });
  it('accepts shared container references across union branches', async () => {
    const reference = {$ref:'#/components/schemas/Object'};
    expect(await supported({anyOf:[reference,{type:'array'},{anyOf:[reference,{type:'array'}]}]}, {}, undefined, {Object:{type:'object'}})).toBe(true);
  });
  it('declines unions, allOf conflicts, all-null unions, and cycles', async () => {
    expect(await supported({type:['object','string']})).toBe(false);
    expect(await supported({type:['null']})).toBe(false);
    expect(await supported({anyOf:[{type:'null'}]})).toBe(false);
    expect(await supported({oneOf:[{type:['null']}]})).toBe(false);
    expect(await supported({oneOf:[{type:'object'},{type:'string'}]})).toBe(false);
    expect(await supported({anyOf:[{type:'object'},{}]})).toBe(false);
    expect(await supported({oneOf:[{anyOf:[{type:'object'},{type:'integer'}]}]})).toBe(false);
    expect(await supported({oneOf:[{type:'object'}]},{'x-websocket-mode':'binary'})).toBe(false);
    expect(await supported({oneOf:[{$ref:'#/components/schemas/Loop'}]}, {}, undefined, {Loop:{oneOf:[{$ref:'#/components/schemas/Loop'}]}})).toBe(false);
    expect(await supported({allOf:[{type:'object'},{type:'string'}]})).toBe(false);
    expect(await supported({allOf:[{type:'object'},{type:'null'}]})).toBe(false);
    expect(await supported({allOf:[{type:'object'},{not:{}}]})).toBe(false);
    expect(await supported({allOf:[{type:'object'},false]})).toBe(false);
    expect(await supported({allOf:[{$ref:'#/components/schemas/Loop'}]}, {}, undefined, {Loop:{allOf:[{$ref:'#/components/schemas/Loop'}]}})).toBe(false);
  });
  it('declines binary, plain text, strings, unknown and mixed reply contracts', async () => {
    expect(await supported({type:'object'},{'x-websocket-mode':'binary'})).toBe(false);
    expect(await supported({type:'object'},{contentType:'text/plain'})).toBe(false);
    expect(await supported({type:'string'})).toBe(false);
    expect(await supported({})).toBe(false);
    expect(await supported(false)).toBe(false);
    expect(await supported({type:'object'}, {}, {payload:{type:'object'},contentType:'application/json','x-websocket-mode':'binary'})).toBe(false);
  });
});

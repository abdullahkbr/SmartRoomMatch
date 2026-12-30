import { describe, expect, it } from 'vitest';

import { createPendingStore, parsePending, pendingKey, serializePending, type PendingPayment, type PendingStorage } from '../pending';

const payment: PendingPayment = { orderId: 41, phone: '03001234567', total: 410, createdAt: 1_700_000_000_000 };

function memory(): PendingStorage & { data: Map<string, string>; failWrites: boolean; failReads: boolean } {
  const data = new Map<string, string>();
  const s = {
    data,
    failWrites: false,
    failReads: false,
    async read(key: string) {
      if (s.failReads) throw new Error('read');
      return data.get(key) ?? null;
    },
    async write(key: string, value: string) {
      if (s.failWrites) return false;
      data.set(key, value);
      return true;
    },
    async remove(key: string) {
      data.delete(key);
    },
  };
  return s;
}

describe('pending Safepay payment storage', () => {
  it('saves and loads the order number, phone and amount', async () => {
    const store = createPendingStore(memory());
    expect(await store.save(7, payment)).toBe(true);
    expect(await store.load(7)).toEqual(payment);
  });
  it('survives an app restart (a new store over the same secure storage)', async () => {
    const storage = memory();
    await createPendingStore(storage).save(7, payment);
    const afterRestart = createPendingStore(storage);
    expect(await afterRestart.load(7)).toEqual(payment);
  });
  it('is kept per customer: nobody else can read it', async () => {
    const storage = memory();
    const store = createPendingStore(storage);
    await store.save(7, payment);
    expect(await store.load(8)).toBeNull();
    // even if the saved text were copied under another customer's key
    storage.data.set(pendingKey(8), storage.data.get(pendingKey(7)) as string);
    expect(await createPendingStore(storage).load(8)).toBeNull();
  });
  it('two customers each keep their own', async () => {
    const store = createPendingStore(memory());
    await store.save(1, { ...payment, orderId: 11 });
    await store.save(2, { ...payment, orderId: 22 });
    expect((await store.load(1))?.orderId).toBe(11);
    expect((await store.load(2))?.orderId).toBe(22);
    await store.clear(1);
    expect(await store.load(1)).toBeNull();
    expect((await store.load(2))?.orderId).toBe(22);
  });
  it('treats corrupt, outdated or tampered data as nothing', () => {
    const good = serializePending(7, payment);
    expect(parsePending(good, 7)).toEqual(payment);
    const bads = [null, '', 'not json', '[]', '5', '{}', good.replace('"version":1', '"version":2'), good.replace('"orderId":41', '"orderId":0'), good.replace('"orderId":41', '"orderId":"41"'), good.replace('03001234567', '0300'), good.replace('03001234567', '0300-1234567'), good.replace('"total":410', '"total":-1')];
    for (const bad of bads) expect(parsePending(bad, 7)).toBeNull();
  });
  it('an unreadable storage gives no payment instead of crashing', async () => {
    const storage = memory();
    const store = createPendingStore(storage);
    await store.save(7, payment);
    storage.failReads = true;
    // a fresh store has no memory of it: unreadable storage looks like nothing waiting
    expect(await createPendingStore(storage).load(7)).toBeNull();
  });
  it('keeps the payment for this run when saving to secure storage fails', async () => {
    const storage = memory();
    storage.failWrites = true;
    const store = createPendingStore(storage);
    expect(await store.save(7, payment)).toBe(false);
    expect(await store.load(7)).toEqual(payment);
    expect(await createPendingStore(storage).load(7)).toBeNull();
  });
  it('clear removes it from storage and from this run', async () => {
    const storage = memory();
    const store = createPendingStore(storage);
    await store.save(7, payment);
    await store.clear(7);
    expect(storage.data.size).toBe(0);
    expect(await store.load(7)).toBeNull();
  });
  it('is never removed by merely loading it again and again', async () => {
    const store = createPendingStore(memory());
    await store.save(7, payment);
    for (let i = 0; i < 3; i++) expect(await store.load(7)).toEqual(payment);
  });
  it('uses a key SecureStore accepts, with no phone number in it', () => {
    expect(pendingKey(7)).toMatch(/^[A-Za-z0-9._-]+$/);
    expect(pendingKey(7)).not.toContain('0300');
  });
});

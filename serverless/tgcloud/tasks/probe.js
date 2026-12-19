// Feasibility probe: can Telegram's servers reach what Scout depends on?
// Run without deploying: npx tgcloud run tasks/probe
// Sends no messages and does not touch the database.
import { fetch } from 'sdk';

const OLX = 'https://www.olx.uz/api/v1/offers/';
const TASHKENT_RENTALS =
  `${OLX}?offset=0&limit=40&category_id=1147&region_id=5&city_id=4&sort_by=created_at:desc`;

async function check(name, fn) {
  const started = Date.now();
  let result;
  try {
    result = await fn();
  } catch (e) {
    result = { error: `${e.name}: ${e.message}` };
  }
  const line = { name, ms: Date.now() - started, ...result };
  console.log(JSON.stringify(line));
  return line;
}

export default async function () {
  const results = [];
  let first = null;

  results.push(await check('olx list', async () => {
    const res = await fetch(TASHKENT_RENTALS);
    const body = await res.text();
    if (!res.ok) return { status: res.status, body: body.slice(0, 200) };
    const offers = JSON.parse(body).data;
    first = offers[0] ?? null;
    return {
      status: res.status,
      chars: body.length,
      offers: offers.length,
      withDistrict: offers.filter((o) => o.location?.district?.name).length,
      newest: first?.created_time,
    };
  }));

  if (first) {
    results.push(await check('olx single offer', async () => {
      const res = await fetch(`${OLX}${first.id}/`);
      return { status: res.status };
    }));
  }

  // A removed listing must be distinguishable from a block (404 vs 403).
  results.push(await check('olx removed offer', async () => {
    const res = await fetch(`${OLX}1000/`);
    return { status: res.status };
  }));

  const photo = first?.photos?.[0]?.link?.replace('{width}', '200').replace('{height}', '200');
  if (photo) {
    results.push(await check('photo bytes', async () => {
      const res = await fetch(photo);
      for await (const chunk of res.body) {
        const binary = chunk instanceof Uint8Array;
        return {
          status: res.status,
          type: res.headers.get('content-type'),
          chunk: binary ? 'Uint8Array' : typeof chunk,
          head: binary ? Array.from(chunk.slice(0, 4)) : null,
        };
      }
      return { status: res.status, chunk: 'empty body' };
    }));
  }

  // No key on purpose: any HTTP status proves the host is reachable.
  results.push(await check('gemini reachable', async () => {
    const res = await fetch('https://generativelanguage.googleapis.com/v1beta/models');
    return { status: res.status };
  }));

  results.push(await check('cbu rate', async () => {
    const res = await fetch('https://cbu.uz/ru/arkhiv-kursov-valyut/json/USD/');
    const body = await res.json();
    return { status: res.status, rate: body[0]?.Rate };
  }));

  // 1000 cosine comparisons of 768-d vectors, about one matching pass.
  results.push(await check('cosine x1000', async () => {
    const a = Float32Array.from({ length: 768 }, (_, i) => Math.sin(i));
    const b = Float32Array.from({ length: 768 }, (_, i) => Math.cos(i));
    let sum = 0;
    for (let n = 0; n < 1000; n++) {
      let dot = 0;
      for (let i = 0; i < 768; i++) dot += a[i] * b[i];
      sum += dot;
    }
    return { finite: Number.isFinite(sum) };
  }));

  return results;
}

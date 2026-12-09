const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { mkdirSync, writeFileSync } = require('node:fs');
const { setTimeout: delay } = require('node:timers/promises');

const clientKey = 'ccr-fixture-client';
const limitedKey = 'ccr-fixture-image-limit';
const unlimitedKey = 'ccr-fixture-without-limit';
const providerKey = 'ccr-fixture-provider';
const imageModel = 'gpt-image-fixture';
const alternateModel = 'gpt-image-other-fixture';
const prompt = 'Kırmızı arka planı değiştir.';
const firstImage = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0xff]);
const secondImage = Buffer.from([0xff, 0xd8, 0xff, 0x00]);
const firstReference = { image_url: `data:image/png;base64,${firstImage.toString('base64')}` };
const secondReference = { image_url: `data:image/jpeg;base64,${secondImage.toString('base64')}` };
const fixtureOutput = { data: [{ b64_json: firstImage.toString('base64') }] };

function mockUpstream() {
  const { MockAgent, setGlobalDispatcher } = require('/app/node_modules/undici');
  const mock = new MockAgent();
  mock.disableNetConnect();
  setGlobalDispatcher(mock);
  const codex = mock.get('https://chatgpt.com');
  const openai = mock.get('https://api.openai.com');

  function intercept(origin, path, verify) {
    return origin.intercept({ path, method: 'POST' }).reply((request) => {
      try {
        const headers = new Headers(request.headers);
        assert.equal(headers.get('authorization'), `Bearer ${providerKey}`);
        verify(request.body, headers);
        return { statusCode: 200, data: fixtureOutput, responseOptions: { headers: { 'content-type': 'application/json' } } };
      } catch (error) {
        return { statusCode: 422, data: { error: { message: error.message } }, responseOptions: { headers: { 'content-type': 'application/json' } } };
      }
    });
  }

  intercept(codex, '/backend-api/codex/images/edits', (body, headers) => {
    assert.equal(headers.get('content-type'), 'application/json');
    assert.deepEqual(JSON.parse(body), { model: imageModel, prompt, images: [firstReference] });
  }).times(2);
  intercept(codex, '/backend-api/codex/images/edits', (body, headers) => {
    assert.equal(headers.get('content-type'), 'application/json');
    assert.deepEqual(JSON.parse(body), {
      model: imageModel, prompt, size: '1536x1024', quality: 'medium', n: 1, stream: false,
      mask: firstReference, images: [firstReference, secondReference],
    });
  });
  intercept(codex, '/backend-api/codex/images/edits', (body) => {
    assert.deepEqual(JSON.parse(body), { model: imageModel, prompt, images: [secondReference] });
  });
  intercept(codex, '/backend-api/codex/images/generations', (body) => {
    assert.deepEqual(JSON.parse(body), { model: imageModel, prompt, size: 'auto' });
  });
  intercept(openai, '/v1/images/edits', (body, headers) => {
    assert.match(headers.get('content-type'), /^multipart\/form-data; boundary=/);
    assert.ok(Buffer.from(body).includes(firstImage));
  });
}

function editForm(model = imageModel) {
  const form = new FormData();
  form.set('model', model);
  form.set('prompt', prompt);
  return form;
}

async function post(route, body, expectedStatus = 200, key = clientKey) {
  const headers = { authorization: `Bearer ${key}` };
  if (!(body instanceof FormData)) {
    headers['content-type'] = 'application/json';
    body = JSON.stringify(body);
  }
  const result = await fetch(`http://127.0.0.1:8080/v1/images/${route}`, {
    method: 'POST', headers, body, signal: AbortSignal.timeout(5000),
  });
  const payload = await result.json();
  assert.equal(result.status, expectedStatus, JSON.stringify(payload));
  return payload;
}

async function testContainer() {
  const dir = '/data/.claude-code-router';
  mkdirSync(dir, { recursive: true });
  writeFileSync(`${dir}/config.json`, JSON.stringify({
    APIKEYS: [
      { id: 'test-client', key: clientKey, limits: { tpd: 100000 } },
      { id: 'test-image-limit', key: limitedKey, limits: { ipd: 1 } },
      { id: 'test-without-limit', key: unlimitedKey },
    ],
    Providers: [
      { name: 'Codex Images', api_base_url: 'https://chatgpt.com/backend-api/codex', api_key: providerKey,
        type: 'openai_image_generations', models: [imageModel] },
      { name: 'OpenAI Images', api_base_url: 'https://api.openai.com/v1', api_key: providerKey,
        type: 'openai_image_generations', models: [alternateModel] },
    ],
  }));
  const server = spawn('ccr-docker-entrypoint', {
    env: { ...process.env, CCR_WEB_AUTH_TOKEN: 'fixture', NODE_OPTIONS: `--require=${__filename}` },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let logs = '';
  for (const stream of [server.stdout, server.stderr]) {
    stream.on('data', (chunk) => { logs = (logs + chunk).slice(-6000); });
  }
  try {
    let ready = false;
    for (let attempt = 0; attempt < 60 && server.exitCode === null; attempt++) {
      try {
        // The public health route can answer before the compatibility server's core is ready.
        await fetch('http://127.0.0.1:3457/health');
        ready = (await fetch('http://127.0.0.1:8080/health')).ok;
        if (ready) break;
      } catch {}
      await delay(250);
    }
    assert.ok(ready, 'CCR did not start');

    const png = new Blob([firstImage], { type: 'image/png' });
    const jpeg = new Blob([secondImage], { type: 'image/jpeg' });
    const single = editForm();
    single.append('image', png, 'first.png');
    assert.deepEqual(await post('edits', single, 200, limitedKey), fixtureOutput);
    const blocked = await post('edits', single, 429, limitedKey);
    assert.equal(blocked.error.details.metric, 'images');
    assert.equal(blocked.error.details.used, 1);
    assert.deepEqual(await post('edits', single, 200, unlimitedKey), fixtureOutput);

    const multiple = editForm();
    multiple.append('image[]', png, 'first.png');
    multiple.append('image[]', jpeg, 'second.jpg');
    multiple.append('mask', png, 'mask.png');
    for (const [name, value] of Object.entries({ size: '1536x1024', quality: 'medium', n: '1', stream: 'false' })) {
      multiple.set(name, value);
    }
    assert.deepEqual(await post('edits', multiple), fixtureOutput);
    await post('edits', editForm(), 400);
    assert.deepEqual(await post('edits', { model: imageModel, prompt, images: [secondReference] }), fixtureOutput);
    assert.deepEqual(await post('generations', { model: imageModel, prompt, size: 'auto' }), fixtureOutput);

    const other = editForm(alternateModel);
    other.append('image[]', png, 'first.png');
    assert.deepEqual(await post('edits', other), fixtureOutput);
    console.log('CCR image transport passed for limited and unlimited keys, multiple uploads, invalid input, JSON edits, generation, and other providers.');
  } catch (error) {
    console.error(logs);
    throw error;
  } finally {
    server.kill();
  }
}

if (require.main === module) {
  testContainer().catch((error) => { console.error(error); process.exitCode = 1; });
} else if (process.argv[1]?.endsWith('/gateway-bootstrap.js')) {
  mockUpstream();
}

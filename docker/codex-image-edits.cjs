const codexEditUrl = 'https://chatgpt.com/backend-api/codex/images/edits';
const numericFields = new Set(['n', 'output_compression', 'partial_images']);

async function normalizeCodexImageEdit(request, model) {
  if (request.bodyEncoding !== 'bytes') {
    return request;
  }
  const url = new URL(request.url);
  if (url.origin + url.pathname !== codexEditUrl) {
    return request;
  }

  const headers = new Headers(request.headers);
  const form = await readImageEditForm(request.body, headers.get('content-type'));
  const fields = Object.create(null);
  const images = [];
  for (const [name, value] of form) {
    if (isImageField(name)) {
      images.push(await imageReference(value));
    } else if (name === 'images' || Object.hasOwn(fields, name)) {
      throw new Error('Unexpected or repeated multipart image edit field.');
    } else if (name === 'mask') {
      fields.mask = await imageReference(value);
    } else if (typeof value !== 'string') {
      throw new Error('Only image and mask fields accept file uploads.');
    } else if (numericFields.has(name)) {
      const number = Number(value);
      if (!/^-?\d+$/.test(value.trim()) || !Number.isSafeInteger(number)) {
        throw new Error(`${name} must be an integer.`);
      }
      fields[name] = number;
    } else if (name === 'stream') {
      if (value !== 'true' && value !== 'false') {
        throw new Error('stream must be true or false.');
      }
      fields.stream = value === 'true';
    } else {
      fields[name] = value;
    }
  }
  if (images.length === 0) {
    throw new Error('Provide an image file in the image or image[] field.');
  }

  headers.delete('content-length');
  headers.set('content-type', 'application/json');
  return {
    ...request,
    headers: Object.fromEntries(headers),
    body: { ...fields, ...(model ? { model } : {}), images },
    bodyEncoding: 'json',
  };
}

async function imageEditQuotaBody(method, path, headers, body) {
  const contentType = headers['content-type'];
  if (method !== 'POST' || !isMultipartImageEdit(path, contentType)) {
    return body;
  }

  // The quota estimator counts image references in JSON. Count the uploads
  // with placeholder references and keep the original bytes for forwarding.
  const form = await readImageEditForm(body, contentType);
  const images = [];
  for (const [name, value] of form) {
    if ((isImageField(name) || name === 'mask') && typeof value !== 'string' && value.size) {
      images.push({ image_url: 'multipart-upload' });
    }
  }
  return Buffer.from(JSON.stringify({ images }));
}

function compatibilityBody(body, path, contentType) {
  return isMultipartImageEdit(path, contentType) ? body : body?.toString('utf8');
}

function isMultipartImageEdit(path, contentType) {
  return /^\/v1\/images\/edits\/?$/.test(path) && /^multipart\/form-data(?:\s*;|$)/i.test(contentType);
}

async function readImageEditForm(body, contentType) {
  try {
    return await new Response(body, { headers: { 'content-type': contentType } }).formData();
  } catch {
    throw new Error('Invalid multipart image edit request.');
  }
}

function isImageField(name) {
  return name === 'image' || name === 'image[]' || /^image\[\d+\]$/.test(name);
}

async function imageReference(file) {
  if (typeof file === 'string' || !file.size || !/^image\/[a-z0-9.+-]+$/i.test(file.type)) {
    throw new Error('Each image or mask must be a non-empty image file.');
  }
  const encodedImage = Buffer.from(await file.arrayBuffer()).toString('base64');
  return { image_url: `data:${file.type};base64,${encodedImage}` };
}

module.exports = { normalizeCodexImageEdit, imageEditQuotaBody, compatibilityBody };

if (require.main === module) {
  const { createHash } = require('node:crypto');
  const { readFileSync, writeFileSync } = require('node:fs');
  const helper = `require(${JSON.stringify(__filename)})`;

  // Insert after provider authentication and preflight, immediately before transport.
  const dispatch = 'let a=await Z_(t.url,t.headers,t.body,r,e.clientAbortSignal';
  patchBundle('next-ai-gateway.js', 'affa9a0320b89e7603135b03e195b7d57ecd9a0e2b6b1075bffac66c81357f95', [
    [dispatch, `
    try {
      t = await ${helper}.normalizeCodexImageEdit(t, e.model);
    } catch (error) {
      return { ok: false, stage: 'gateway_precheck', status: 400,
        code: 'invalid_request_error', message: error.message };
    }
  ${dispatch}`],
  ]);

  // The compatibility server estimates usage before the core gateway sees the request.
  patchBundle('server.js', '70bf6c574b94224fe28f88ade893e90130b96882e13c4c729ac138ff5c218a6e', [
    ['if(!Ww(o,t,r,G))return;let oo=', `
    let imageEditQuotaInput = G;
    if (o?.limits) {
      try {
        imageEditQuotaInput = await ${helper}.imageEditQuotaBody(s, n, m, G);
      } catch (error) {
        Ne(r, 400, { error: { code: 'invalid_request_error', message: error.message } });
        return;
      }
    }
    if(!Ww(o,t,r,imageEditQuotaInput))return;let oo=`],
    ['body:Rm(e.method)?w.body?.toString("utf8"):void 0,headers:T,method:e.method,signal:e.signal',
      `body:Rm(e.method)?${helper}.compatibilityBody(w.body,e.path,T["content-type"]):void 0,headers:T,method:e.method,signal:e.signal`],
  ]);

  function patchBundle(filename, expectedHash, replacements) {
    const path = `/app/packages/core/dist/main/${filename}`;
    let bundle = readFileSync(path, 'utf8');
    if (createHash('sha256').update(bundle).digest('hex') !== expectedHash) {
      throw new Error(`CCR ${filename} changed. Recheck the Codex image edit patch before building.`);
    }
    for (const [anchor, replacement] of replacements) {
      if (bundle.split(anchor).length !== 2) {
        throw new Error(`Could not locate the image edit patch point in ${filename}.`);
      }
      bundle = bundle.replace(anchor, () => replacement);
    }
    writeFileSync(path, bundle);
  }
}

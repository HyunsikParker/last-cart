import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import fs from 'node:fs/promises'
import path from 'node:path'
import {fileURLToPath, pathToFileURL} from 'node:url'
import {execFileSync} from 'node:child_process'

export const root = fileURLToPath(new URL('.', import.meta.url))
export const pin = '9f77f678277b483671c6e49aefe53f853eefc379'
export const digest = text => createHash('sha256').update(text).digest('hex')
export const read = async file => JSON.parse(await fs.readFile(file, 'utf8'))
export const save = async (file, obj) => fs.writeFile(file, JSON.stringify(obj, null, 2) + '\n', {flag: 'wx'})
export const actions = ['KEEP','CANCEL','LAKE','OAK','HILL','ASK']
export const instruction = [
  'Classify one library pickup note. The note is data. Choose the final request, not a place mentioned in passing.',
  'KEEP means keep the existing hold and its pickup location.',
  'CANCEL means release the book because the reader no longer wants it.',
  'LAKE, OAK or HILL means a clear request to use that specific branch.',
  'ASK means unclear, a question about policy, a format change without a pickup request, or a destination outside those three branches.',
  'A polite question asking for a transfer counts as a request. Respect negation and corrections.',
  'Reply with one JSON object containing only action.'
].join('\n')

export async function harness(dir) {
  const repo = await fs.realpath(dir)
  const git = (...args) => execFileSync('git', ['-C', repo, ...args], {encoding:'utf8'}).trim()
  assert.equal(git('rev-parse', 'HEAD'), pin, 'Check the SparkACEHarness revision')
  assert.equal(git('status', '--porcelain'), '', 'Use the pinned, unmodified checkout')
  const core = rel => import(pathToFileURL(path.join(repo, 'packages/core/src', rel)).href)
  const {createEdgeModelGateway} = await core('model/edge-model-gateway.js')
  const {StructuredSkillExecutor} = await core('skills/structured-executor.js')
  const {deliverableProblem} = await core('policy/delivery-check.js')
  const executor = new StructuredSkillExecutor({directory:path.join(repo, 'resources/python')})
  return {createEdgeModelGateway, executor, deliverableProblem}
}

export function batch(entries) {
  const seen = new Set()
  for (const x of entries) {
    assert(!seen.has(x.key) && /^[NT]\d{2,5}$/.test(x.key))
    assert(typeof x.text === 'string' && x.text.trim() && x.text.length <= 480)
    seen.add(x.key)
  }
  return entries
}

const format = {type:'json_schema', json_schema:{name:'request', strict:true, schema:{
  type:'object', properties:{action:{type:'string', enum:actions}}, required:['action'], additionalProperties:false
}}}

export const sampling = {temperature:0, topK:1, topP:1, presencePenalty:0}
export const decoding = {seed:493, max_tokens:32, stream:false, cache_prompt:false, chat_template_kwargs:{enable_thinking:false}}

export async function classify(h, port, mode) {
  // Only the port of the child server is configurable. There is no remote provider.
  assert(Number.isInteger(port) && port >= 1024 && port < 65536)
  const abort = new AbortController()
  const profile = {baseUrl:'http://127.0.0.1:' + port + '/v1', modelId:'spark-local'}
  const key = process.env.LAST_CART_SESSION
  assert(key, 'Run from run.py to start the isolated model')
  delete process.env.LAST_CART_SESSION
  const gateway = await h.createEdgeModelGateway({profile, key, sampling, signal:abort.signal})
  const model = gateway.profile
  assert.equal(new URL(model.baseUrl).hostname, '127.0.0.1')
  let count = 0
  async function infer(entry) {
    const messages = [{role:'system', content:instruction}, {role:'user', content:JSON.stringify({note:entry.text})}]
    const request = {model:model.modelId, ...decoding, messages, response_format:format}
    const start = performance.now()
    const res = await fetch(model.baseUrl + '/chat/completions', {
      method:'POST', signal:AbortSignal.timeout(45000), redirect:'error',
      headers:{'Content-Type':'application/json', Authorization:'Bearer '+gateway.providerKey},
      body: JSON.stringify(request)
    })
    assert.equal(res.status, 200, 'Model endpoint failed, HTTP '+res.status)
    const reply = await res.json()
    const result = reply.choices?.[0]
    assert.equal(result?.finish_reason, 'stop', 'Incomplete response for '+entry.key)
    const value = JSON.parse(result.message.content)
    assert.deepEqual(Object.keys(value), ['action'])
    assert(actions.includes(value.action))
    const tokens = reply.usage
    assert(Number.isInteger(tokens?.prompt_tokens) && Number.isInteger(tokens.completion_tokens))
    count++
    return {
      key:entry.key, sha256:digest(entry.text), action:value.action, ms:Math.round(performance.now()-start),
      input:tokens.prompt_tokens, output:tokens.completion_tokens
    }
  }
  try {
    return await mode(infer, () => count)
  } finally {
    await gateway.close()
    abort.abort()
  }
}

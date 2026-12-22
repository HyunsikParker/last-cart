import assert from 'node:assert/strict'
import fs from 'node:fs/promises'
import path from 'node:path'
import {digest, read, save, root} from './relay.mjs'

const skillDir = path.join(root, 'skill/last-cart')
const sources = ['cart.json','notes.json','votes.json','template.html']
const products = ['desk.html','pick.csv','packet.json']
const parameters = Object.fromEntries(['cart','notes','votes','template','html','csvfile','record']
  .map((key,i) => [key, [...sources,...products][i]]))

async function approve(work, details, events) {
  const allowed = details.tool === 'read' ? sources : products
  assert(['read','write'].includes(details.tool))
  assert.equal(details.skill, 'last-cart')
  assert.equal(details.operation, 'dispatch')
  for (const target of details.targets) {
    assert.equal(path.dirname(target), work)
    assert(allowed.includes(path.basename(target)))
  }
  if (details.tool === 'write') assert.deepEqual(details.targets.map(f=>path.basename(f)), products)
  events.push({step:details.tool, files:details.targets.map(f=>path.basename(f))})
}

async function compact(items) {
  const pairs = []
  for (const item of items) {
    const sum = digest(await fs.readFile(item.path))
    assert.equal(sum, item.sha256, 'Receipt no longer matches '+path.basename(item.path))
    pairs.push([path.basename(item.path), sum])
  }
  assert.equal(pairs.length, new Set(pairs.map(p=>p[0])).size)
  return Object.fromEntries(pairs)
}

export async function makeDesk(h, python, out, cart, notes, votes, late = null) {
  await fs.mkdir(out, {recursive:false})
  const here = await fs.realpath(out)
  await save(path.join(here,'cart.json'), cart)
  await save(path.join(here,'notes.json'), notes)
  await save(path.join(here,'votes.json'), votes)
  await fs.copyFile(path.join(root, 'desk.template.html'), path.join(here,'template.html'))
  const events = []
  let injected = false
  const authorize = async request => {
    await approve(here, request, events)
    if (late && request.tool === 'write') {
      // A second clerk records a late note after prepare but before execute.
      assert(!injected)
      const changed = path.join(here,'notes.json')
      const before = digest(await fs.readFile(changed))
      await fs.writeFile(changed, JSON.stringify([...notes, late], null, 2) + '\n')
      const after = digest(await fs.readFile(changed))
      assert.notEqual(before, after)
      events.push({step:'late note', key:late.key, before, after})
      injected = true
    }
  }
  const ac = new AbortController()
  const watchdog = setTimeout(()=>ac.abort(), 30000)
  let result
  try {
    result = await h.executor.execute({
      skill:{id:'last-cart', executor:'operations.json'}, baseDirectory:skillDir,
      operation:'dispatch', parameters, directory:here, python, signal:ac.signal,
      authorize, environment:{PATH:process.env.PATH, LANG:'en_US.UTF-8', PYTHONUTF8:'1'}
    })
  } catch (e) {
    const expected = 'The input or execution contract changed while awaiting approval.'
    if (!injected || !e.message.includes(expected)) throw e
    const files = await fs.readdir(here)
    assert(!products.some(name=>files.includes(name)))
    return {events, status:'rejected', error:expected, filesWritten:0}
  } finally {
    clearTimeout(watchdog)
  }
  assert(!late, 'The stale plan unexpectedly ran')
  const r = result.receipt
  assert.equal(r.operation,'dispatch')
  assert.equal(r.mutations.length, 0)
  const inputs = await compact(r.inputs)
  const outputs = await compact(r.outputs)
  const executor = await compact(r.executor)
  assert.deepEqual(Object.keys(inputs).sort(), [...sources].sort())
  assert.deepEqual(Object.keys(outputs).sort(), [...products].sort())
  const issue = h.deliverableProblem(path.join(here, 'pick.csv'))
  assert.equal(issue, null, issue || 'CSV did not pass the Harness check')
  const packet = await read(path.join(here,'packet.json'))
  assert.equal(packet.rows.length, cart.copies.length)
  return {status:'delivered', events, operation:r.operation, inputs, outputs, executor,
    copies:result.result.copies, notes:result.result.notes, desk:result.result.desk, csvProblem:issue}
}

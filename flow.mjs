import assert from 'node:assert/strict'
import fs from 'node:fs/promises'
import path from 'node:path'
import {harness, root, pin, actions, sampling, decoding, instruction,
        digest, read, save, batch, classify} from './relay.mjs'
import {makeDesk} from './dispatch.mjs'

const [source, python, output, mode, arg, resume] = process.argv.slice(2)
assert(mode==='run' || mode==='replay')
const kit=await harness(source)
const out=await fs.realpath(output)
const cart=await read(path.join(root,'example/cart.json'))
const first=batch(await read(path.join(root,'example/changes.json')))
const add=await read(path.join(root,'example/latest.json'))
const modelInputs = x=>({key:x.key,sha256:digest(x.text)})
const combined=batch([...first,add])
const recorded=[]
const inputFingerprint=digest(instruction)
const traceFile=path.join(out,'votes.jsonl')

async function go(predict) {
  const once=async n=>{
    const result=await predict(n)
    const {key,sha256,action,input,output,ms}=result
    assert.deepEqual({key,sha256},modelInputs(n))
    assert(actions.includes(action) || (key==='N16' && action==='UNREAD'))
    if(action==='UNREAD') assert(ms===0 && input===0 && output===0)
    else assert(input>0 && output>0)
    assert([ms,input,output].every(v=>Number.isSafeInteger(v)&&v>=0))
    const entry={key,sha256,action,ms,input,output}
    await fs.appendFile(traceFile,JSON.stringify(entry)+'\n',{flush:true})
    recorded.push(entry)
    // Bind decisions by note ID and text hash. Timings never change the printable output.
    return {key,sha256,action}
  }
  const votes=[]
  for(const n of first) votes.push(await once(n))
  const step=(id,notes,labels,late)=>makeDesk(kit,python,path.join(out,id),cart,notes,labels,late)
  const initial=await step('before', first,votes)
  const rejected=await step('race', first,votes,add)
  assert.equal(rejected.filesWritten,0)
  assert.equal(rejected.status,'rejected')
  console.log('Harness rejected the changed input. No stale sheet written.')
  const updated=[...votes,await once(add)]
  const final=await step('after',combined,updated)
  await save(path.join(out,'receipts.json'),{initial,rejected,final})
  console.log('Rebuilt with',final.notes,'notes for',final.copies,'copies.')
  // Only after the sheet exists do we read the separate wording test.
  const test=batch(await read(path.join(root,'tests/phrases.json')))
  for(const n of test) await once(n)
  assert.equal(new Set(recorded.map(x=>x.key)).size,recorded.length)
  await save(path.join(out,'trace.json'),{
    mode,harness:pin,instructionSha256:inputFingerprint,sampling,decoding,
    records:recorded
  })
}

if(mode==='run') {
  // The measured run stopped during one note. Preserve completed labels and
  // give that slot to the desk. Never ask Spark twice about the same message.
  let prefix=[]
  if (resume) {
    const old=await fs.readFile(resume,'utf8')
    assert.equal(digest(old),'2a644cfadfa3ae02d30f38ef9e3ba8d586f0ecd06cf96a0db351e039ed5c7778')
    prefix=old.trimEnd().split('\n').map(s=>JSON.parse(s))
    assert.equal(prefix.length,15)
    assert.equal(first[15].key,'N16')
    prefix.push({...modelInputs(first[15]),action:'UNREAD',ms:0,input:0,output:0})
  }
  await classify(kit,Number(arg),async (infer,calls)=>{
    await go(async n=>{
      if(recorded.length<prefix.length) return prefix[recorded.length]
      await fs.appendFile(path.join(out,'starts.jsonl'), JSON.stringify(modelInputs(n))+'\n', {flush:true})
      return infer(n)
    })
    assert.equal(calls()+prefix.length,recorded.length)
    console.log('Local Spark classifications through the Harness gateway:',calls())
  })
} else {
  const trace=await read(arg)
  assert.equal(trace.mode,'run','Replay needs the measured run file')
  assert.equal(trace.harness,pin)
  assert.equal(trace.instructionSha256,inputFingerprint)
  assert.deepEqual(trace.sampling,sampling)
  assert.deepEqual(trace.decoding,decoding)
  await go(async ()=>trace.records[recorded.length])
  assert.equal(recorded.length,trace.records.length)
  console.log('Replay from saved labels. No inference or new timings.')
}

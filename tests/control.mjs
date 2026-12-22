// Contract tests. Labels below are hand-set fixtures, never model measurements.
import assert from 'node:assert/strict'
import fs from 'node:fs/promises'
import path from 'node:path'
import os from 'node:os'
import {digest, harness, read} from '../relay.mjs'
import {makeDesk} from '../dispatch.mjs'

const [source,python,saveAt]=process.argv.slice(2)
const h=await harness(source)
const tmp=saveAt ? path.resolve(saveAt) : await fs.mkdtemp(path.join(os.tmpdir(),'cart-check-'))
if(saveAt) await fs.mkdir(tmp)
const cart={route:'R4',from:'Central',loaded:'12:00',asOf:'15:40',departure:'16:00',
  stops:['Lake','Oak','Hill'],copies:['000040','000041','000042','000043','000044','000045','000046','000047','000048']
  .map((barcode,i)=>({hold:'H'+(90+i),barcode,title:['Borrowed Time','Borrowed Time','A Day in April',
  'Names in the Margin','A Small Book','On the Lake','The Glass Orchard','Right of Way','An Empty Field'][i],
  edition:i===1?'Large print':'Hardback',bin:i===6?'Hill':'Lake'}))}
const notes=[
  ['H90','I have my own copy now. Please cancel it.','CANCEL'],
  ['H92','Leave it as is.','KEEP'],
  ['H93','It should go to Oak, please.','OAK'],
  ['H94','Could I have another format?','ASK'],
  ['H95','I can get to Oak or Hill.','HILL'],
  ['H96','Please bring it to the local branch.','OAK'],
  ['H97','Reserve it at Hill.','HILL'],
  ['H97','Actually I can pick it up at Oak.','OAK'],
  ['H98','Can you send the large print to Oak?','OAK','Large print']
].map(([hold,text,action,edition],i)=>({
  data:{key:'N'+(90+i),hold,text,at:'14:0'+i,...(edition?{edition}:{})},action}))
const batch=notes.map(n=>n.data)
const votes=notes.map(({data,action})=>({key:data.key,sha256:digest(data.text),action}))
const incoming={key:'N99',hold:'H91',text:'Please cancel my request for the large print copy.',at:'15:33'}
const folder=id=>path.join(tmp,id)
const audit=async (name,d,n,v,late)=>makeDesk(h,python,folder(name),d,n,v,late)

try {
  const x=await audit('standard',cart,batch,votes)
  assert.equal(x.copies,9)
  assert.equal(x.notes,9)
  assert.equal(x.desk,5)
  assert.equal(x.csvProblem,null)
  const view=await read(path.join(folder('standard'),'packet.json'))
  assert.deepEqual(view.rows.map(r=>r.kind),['PULL','ROUTE','KEEP','MOVE','DESK','DESK','DESK','DESK','DESK'])
  assert.equal(view.rows[3].to,'Oak')
  const stale=await audit('changed',cart,batch,votes,incoming)
  assert.equal(stale.status,'rejected')
  assert.equal(stale.filesWritten,0)
  const second=await audit('reversed',cart,[...batch].reverse(),[...votes].reverse())
  assert.deepEqual(second.outputs,x.outputs)
  const fails=[
    ['barcode',d=>{d.copies[0].barcode=d.copies[1].barcode},/Repeated barcode/],
    ['hold',d=>{d.copies[2].hold=d.copies[0].hold},/Repeated hold/],
    ['detached',(d,n)=>{n[3].hold='H123'},/cannot be tied/],
    ['edited',(d,n)=>{n[0].text+=' Later correction.'},/changed after/],
    ['duplicate',(d,n,v)=>{v[2]=v[3]},/Repeated key/],
    ['cutoff',(d,n)=>{n[1].at='15:41'},/Rebuild the snapshot/],
    ['unbound',(d,n,v)=>{v.shift()},/Missing or extra/],
    ['label',(d,n,v)=>{v[0].action='OK'},/Unknown or missing/]
  ]
  for (const [id,change,why] of fails) {
    const args=structuredClone([cart,batch,votes])
    change(...args)
    await assert.rejects(audit(id,...args),why)
    assert(!(await fs.readdir(folder(id))).includes('packet.json'))
  }
  const tricky=structuredClone(cart)
  tricky.copies[0].title='=1+2'
  tricky.copies[1].title='</script><b>Title</b>'
  await audit('catalog',tricky,batch,votes)
  const csv=await fs.readFile(path.join(folder('catalog'),'pick.csv'),'utf8')
  assert(csv.includes(",'=1+2,"))
  const html=await fs.readFile(path.join(folder('catalog'),'desk.html'),'utf8')
  assert(!html.includes('</script><b>Title</b>'))
  assert(!html.includes('%%LAST_CART%%'))
  const blank=path.join(tmp,'empty.csv')
  await fs.writeFile(blank,'')
  assert(h.deliverableProblem(blank))
  console.log('Fixture only: 9 dispatch decisions, 8 rejected inputs, 1 late change, order, HTML and CSV checks passed.')
} finally {
  if(!saveAt) await fs.rm(tmp,{recursive:true,force:true})
}

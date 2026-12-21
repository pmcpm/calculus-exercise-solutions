/* One read-only local query. Uses exactly the retriever shipped in the private learning page. */
'use strict';
const fs=require('node:fs'), path=require('node:path');
const dataDir=path.resolve(__dirname,'../kg/local/stage2'), read=n=>JSON.parse(fs.readFileSync(path.join(dataDir,n),'utf8'));
require(path.join(dataDir,'query.js'));
const engine=globalThis.KGQuery.create({...read('graph.json'),Q:read('questions.json'),I:read('term_questions.json')});
const req=JSON.parse(fs.readFileSync(0,'utf8'));
const snapshot=engine.ask(req.question,{ids:(req.ids||[]).filter(engine.valid),text:req.selected_text||''});
if(!snapshot.paths.every(p=>engine.validate(p)))throw Error('Unresolved evidence path');
process.stdout.write(JSON.stringify(snapshot));

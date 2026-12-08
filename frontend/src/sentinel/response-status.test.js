import { test } from 'node:test';
import assert from 'node:assert/strict';
import { responseStatus } from './response-status.js';

test('database route alone does not imply verification',()=>{
  assert.equal(responseStatus({route:'database'}),'unavailable');
  const verification={db_status:'ok',evidence_integrity:'bound',draft_accepted:true};
  assert.equal(responseStatus({route:'database',verification}),'verified');
  assert.equal(responseStatus({route:'database',verification:{...verification,draft_accepted:false}}),'partial');
});
test('document and hybrid evidence status',()=>{
  const verification={doc_status:'evidence',evidence_integrity:'bound',draft_accepted:true};
  assert.equal(responseStatus({route:'documents',verification}),'verified');
  assert.equal(responseStatus({route:'documents',verification:{evidence_sufficiency:'insufficient'}}),'knowledge_not_found');
  assert.equal(responseStatus({route:'hybrid',verification:{...verification,db_status:'error'}}),'partial');
});
test('historical answers and failures do not acquire verified labels',()=>{
  assert.equal(responseStatus({route:'database'},true),'historical');
  assert.equal(responseStatus({route:'database',verification:{evidence_integrity:'failed'}}),'error');
  assert.equal(responseStatus({route:'clarification'}),'clarification_required');
});

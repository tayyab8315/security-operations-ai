// Conservative status mapping: never infer verification from route alone.
export function responseStatus(raw, historical=false) {
  const route=raw?.route;
  const v=raw?.verification||{};
  if(route==='technical_error'||v.evidence_integrity==='failed') return 'error';
  if(route==='clarification') return 'clarification_required';
  if(route==='out_of_scope') return 'out_of_scope';
  if(route==='unsafe_request') return 'unsafe_request';
  if(historical) return 'historical';
  const db=route==='database'||route==='hybrid';
  const doc=route==='documents'||route==='hybrid';
  if(!db&&!doc) return 'ok';
  const dbOk=db&&v.db_status==='ok';
  const docOk=doc&&v.doc_status==='evidence'&&v.draft_accepted===true;
  if(v.doc_status==='error'&&!dbOk) return 'error';
  if(!db&&v.evidence_sufficiency==='insufficient') return 'knowledge_not_found';
  if(v.evidence_integrity!=='bound') return 'unavailable';
  if(db&&doc&&dbOk!==docOk) return 'partial';
  if(dbOk&&(!doc||docOk)) return v.draft_accepted===true?'verified':'partial';
  if(docOk&&!db) return 'verified';
  return db?'unavailable':'knowledge_not_found';
}

"""Native checkpoint integration with scripted model decisions (no live LLM).
Tests assert the real graph transports context, preserves isolation, and
retrieves again. They do not claim model follow-up accuracy.
"""
import json

from langgraph.checkpoint.memory import InMemorySaver

from app.text_to_sql.engine import QueryOutcome
from app.workflows import graph
from app.workflows.context import MAX_MESSAGES, prompt_context


def body(value):
    return {"choices":[{"message":{"content":value if isinstance(value,str) else json.dumps(value)}}]}


class ScriptedGateway:
    def __init__(self, decisions):
        self.decisions=iter(decisions)
        self.routing_inputs=[]
        self.routing_calls=0
        self.context_reviews=[]
        self.context_verdicts=iter(())

    def chat(self,*,task,messages,**kwargs):
        if task=="verification" and "Independently review contextual interpretation" in messages[0]["content"]:
            self.context_reviews.append(json.loads(messages[-1]["content"]))
            return body(next(self.context_verdicts,{"accepted":True}))
        if task in ("routing","verification") and "Classify intent for the active company" in messages[0]["content"]:
            data=json.loads(messages[-1]["content"])
            self.routing_inputs.append(data)
            self.routing_calls+=1
            return body(next(self.decisions))
        if task=="verification":
            return body({"supported":True,"issues":[],"accepted":True})
        return body("Verified response.")


class Engine:
    def __init__(self):
        self.calls=[]
    def ask(self,question,**kwargs):
        self.calls.append((question,kwargs))
        rows=[{"active_count":1,"former_count":1}] if len(self.calls)==1 else [{"name":"Example"}]
        return QueryOutcome(status="ok",question=question,rows=rows,columns=list(rows[0]),
                            summary="Verified result.",verification={"verified":True,"semantic_contract":{"version":1,"sha256":"fixture","requirements":{"entity_population":"active_employee"}}})


def turn(w,question,conversation=1,role="admin",business_user_id=None,user=7):
    return w.chat(user_id=user,user_email="fixture@example.test",role=role,
                  business_user_id=business_user_id,conversation_id=conversation,message=question)


def workflow(monkeypatch,decisions):
    saver=InMemorySaver()
    monkeypatch.setattr(graph,"get_checkpointer",lambda:saver)
    gateway=ScriptedGateway(decisions)
    engine=Engine()
    return graph.ChatWorkflow(gateway=gateway,engine=engine),gateway,engine


def db(question,relation="new",language="english",intent=None):
    return dict(route="database",language=language,standalone_question=question,
                context_relation=relation,is_follow_up=relation!="new",data_intent=intent)


def test_native_messages_and_verified_result_across_workflow_instances(monkeypatch):
    w,g,e=workflow(monkeypatch,[
        db("Count working and former guards",intent={"operation":"count","entity":"guard","requested_filters":["working and former populations"]}),
        db("List names of working and former guards","follow_up","roman_urdu",{"operation":"list","entity":"guard"}),
    ])
    assert turn(w,"Count working and former guards")["route"]=="database"
    fresh=graph.ChatWorkflow(gateway=g,engine=e)
    answer=turn(fresh,"mjy dono k name btao")
    assert answer["route"]=="database"
    ctx=g.routing_inputs[-1]["conversation_context"]
    assert [m["role"] for m in ctx["recent_messages"]]==["user","assistant"]
    assert ctx["last_verified_turn"]["result_sample"]==[{"active_count":1,"former_count":1}]
    assert ctx["last_verified_turn"]["semantic_contract"]["requirements"]["entity_population"]=="active_employee"
    assert ctx["last_verified_turn"]["intent_contract"]["version"]==1
    assert e.calls[-1][1]["canonical_intent"]["payload"]["relation"]=="follow_up"
    assert ctx["previous_turn"]["intent"]["operation"]=="count"
    assert e.calls[-1][0]=="List names of working and former guards"
    assert e.calls[-1][1]["original_question"]=="mjy dono k name btao"
    assert e.calls[-1][1]["conversation_context"]["relation"]=="follow_up"
    assert answer["data"]==[{"name":"Example"}]
    assert g.routing_calls==2 and len(e.calls)==2


def test_pending_clarification_preserves_original_operation(monkeypatch):
    clarification=dict(route="clarification",language="roman_urdu",
                       standalone_question="Count open shifts",context_relation="new",
                       clarification_question="Which definition of open shifts?")
    w,g,e=workflow(monkeypatch,[clarification,clarification,
        db("Count shifts with no guard assignment","clarification_answer","roman_urdu")])
    assert turn(w,"Total kitni open shifts hain?")["route"]=="clarification"
    assert not e.calls
    fresh=graph.ChatWorkflow(gateway=g,engine=e)
    assert turn(fresh,"Jo kisi guard ko assign nahi hui")["route"]=="database"
    pending=g.routing_inputs[-1]["conversation_context"]["pending_clarification"]
    assert pending["original_question"]=="Total kitni open shifts hain?"
    assert pending["resolved_question"]=="Count open shifts"
    assert e.calls[-1][1]["conversation_context"]["pending_clarification"]==pending
    assert e.calls[-1][1]["previous_clarification"]=="Which definition of open shifts?"
    snapshot=fresh.graph().get_state({"configurable":{"thread_id":graph.thread_id_for(1)}}).values
    assert snapshot["pending_clarification"]=={}
    assert len(snapshot["messages"])==4


def test_unrelated_topic_and_principal_change(monkeypatch):
    w,g,e=workflow(monkeypatch,[db("Count records"),db("Count other records"),
                                db("Count records"),db("Count records")])
    turn(w,"Count records")
    turn(w,"Count other records")
    assert g.routing_inputs[-1]["conversation_context"]["last_verified_turn"]
    assert e.calls[-1][1]["conversation_context"]=={}
    assert e.calls[-1][1]["reference_context"]["last_verified_turn"]
    turn(w,"Count records",role="guard",business_user_id=42)
    assert not g.routing_inputs[-1]["conversation_context"]["recent_messages"]
    assert g.routing_inputs[-1]["conversation_context"]["last_verified_turn"] is None
    turn(w,"Count records",conversation=2)
    assert not g.routing_inputs[-1]["conversation_context"]["recent_messages"]


def test_history_is_bounded_with_native_remove_messages(monkeypatch):
    w,g,e=workflow(monkeypatch,[db("Count records") for _ in range(11)])
    for n in range(11):
        turn(w,"Count records "+str(n))
    state=w.graph().get_state({"configurable":{"thread_id":graph.thread_id_for(1)}}).values
    assert len(state["messages"])==MAX_MESSAGES
    assert prompt_context(state)["recent_messages"][0]["text"]=="Count records 3"


def test_missing_context_never_executes_followup(monkeypatch):
    w,g,e=workflow(monkeypatch,[db("List referenced records","follow_up")])
    answer=turn(w,"Show names")
    assert answer["route"]=="clarification"
    assert not e.calls


def test_legacy_unbound_history_not_reused(monkeypatch):
    w,g,e=workflow(monkeypatch,[db("Count records")])
    w.graph().update_state({"configurable":{"thread_id":"conv-1"}},
                          {"history":[{"role":"assistant","text":"old unbound history"}]},as_node="persist")
    turn(w,"Count records")
    ctx=g.routing_inputs[-1]["conversation_context"]
    assert not ctx["recent_messages"]


def test_corrective_followup_removes_previous_assumed_filter(monkeypatch):
    w,g,e=workflow(monkeypatch,[
        db("Count currently employed guards",intent={"operation":"count","entity":"guard","requested_filters":["still employed"],"simple_metric":"active_guard_count"}),
        {**db("Count all guards regardless of employment status","correction","roman_urdu",
               {"operation":"count","entity":"guard","requested_filters":[]}),
         "interpreted_utterance":"I asked for the total."},
    ])
    turn(w,"tmhary pas kitny guards hai")
    answer=turn(w,"mny total pochy")
    assert answer["route"]=="database"
    assert e.calls[-1][0]=="Count all guards regardless of employment status"
    context=e.calls[-1][1]["conversation_context"]
    assert context["relation"]=="correction"
    assert context["interpreted_utterance"]=="I asked for the total."
    assert context["previous_turn"]["intent"]["requested_filters"]==["still employed"]
    assert e.calls[-1][1]["data_intent"]["simple_metric"] is None
    assert g.routing_calls==2


def test_context_clarification_disagreement_requires_two_matching_reviews(monkeypatch):
    mistaken=dict(route="clarification",language="roman_urdu",standalone_question="Count purchase orders",
                  context_relation="new",clarification_question="Which purchase orders?")
    corrected={**db("Count all guards","correction","roman_urdu",{"entity":"guard","operation":"count"}),
               "interpreted_utterance":"I asked for the total."}
    w,g,e=workflow(monkeypatch,[db("Count currently employed guards"),mistaken,corrected,corrected])
    turn(w,"tmhary pas kitny guards hai")
    answer=turn(w,"mny total pochy")
    assert answer["route"]=="database"
    assert answer["verification"]["routing"]["scope_review"]=="context_reconciled"
    assert answer["verification"]["routing"]["reconciliation_attempts"]==1
    assert e.calls[-1][0]=="Count all guards"
    assert g.routing_calls==4


def test_context_review_conflict_remains_clarification(monkeypatch):
    mistaken=dict(route="clarification",language="english",standalone_question="Count records",
                  context_relation="follow_up",clarification_question="Which record population?")
    w,g,e=workflow(monkeypatch,[db("Count records"),mistaken,
                               db("Count all records","correction"),db("Count only archived records","correction")])
    turn(w,"Count records")
    assert turn(w,"I mean the full set")["route"]=="clarification"
    assert len(e.calls)==1


def test_scope_refusal_is_not_overridden_by_context_recovery(monkeypatch):
    w,g,e=workflow(monkeypatch,[db("Count records"),
        dict(route="out_of_scope",context_relation="new"),
        db("Count all records","correction")])
    turn(w,"Count records")
    result=turn(w,"Unrelated request")
    assert result["route"]=="technical_error"
    assert len(e.calls)==1 and g.routing_calls==3


def test_language_switch_followup_preserves_constraints_and_current_language(monkeypatch):
    w,g,e=workflow(monkeypatch,[
        db("Count patrol scans at site 4 in November 2026",language="english",
           intent={"operation":"count","entity":"patrol scans","requested_filters":["site 4","November 2026"]}),
        db("List the IDs of patrol scans at site 4 in November 2026","follow_up","spanish",
           {"operation":"list","entity":"patrol scans","requested_filters":["site 4","November 2026"]}),
        db("List the IDs of patrol scans at site 4 in October 2026","correction","roman_urdu",
           {"operation":"list","entity":"patrol scans","requested_filters":["site 4","October 2026"]}),
    ])
    assert turn(w,"Count patrol scans at site 4 in November 2026")["route"]=="database"
    assert turn(w,"Ahora muestra sus identificadores")["language"]=="spanish"
    assert e.calls[-1][0]=="List the IDs of patrol scans at site 4 in November 2026"
    assert e.calls[-1][1]["data_intent"]["requested_filters"]==["site 4","November 2026"]
    result=turn(w,"October k btao")
    assert result["language"]=="roman_urdu"
    assert e.calls[-1][1]["original_question"]=="October k btao"
    assert e.calls[-1][1]["data_intent"]["requested_filters"]==["site 4","October 2026"]
    assert e.calls[-1][1]["conversation_context"]["relation"]=="correction"
    assert len(e.calls)==3


def test_mislabeled_new_followup_is_independently_corrected(monkeypatch):
    fragment = db("inn mn sy kitny males hain?", "new","roman_urdu")
    expanded = db("Count male employees within the currently employed population","follow_up","roman_urdu")
    w,g,e = workflow(monkeypatch,[db("Count currently employed employees"),fragment])
    g.context_verdicts=iter([{"accepted":False,"replacement":expanded},{"accepted":True}])
    turn(w,"How many employees are currently employed?")
    result=turn(w,"inn mn sy kitny males hain?")
    assert result["route"]=="database"
    assert result["resolved_question"]==expanded["standalone_question"]
    assert result["verification"]["routing"]["context_review"]=="corrected"
    assert e.calls[-1][0]==expanded["standalone_question"]
    assert e.calls[-1][1]["conversation_context"]["relation"]=="follow_up"
    assert g.context_reviews[0]["original_input"]["conversation_context"]["last_verified_turn"]
    assert g.routing_calls==2 and len(g.context_reviews)==2


def test_unresolved_context_never_reaches_database(monkeypatch):
    fragment=db("How many of them are male?","new")
    w,g,e=workflow(monkeypatch,[db("Count current employees"),fragment])
    g.context_verdicts=iter([{"accepted":False,"clarification_question":"Which population do you mean?"}])
    turn(w,"Count current employees")
    result=turn(w,"How many of them are male?")
    assert result["route"]=="clarification"
    assert len(e.calls)==1
    assert result["verification"]["routing"]["status"]=="context_unresolved"


def test_complete_repeat_is_not_rejected_by_string_equality(monkeypatch):
    question="Count open shifts"
    w,g,e=workflow(monkeypatch,[db(question),db(question,"follow_up")])
    g.context_verdicts=iter([{"accepted":True}])
    turn(w,question)
    result=turn(w,question)
    assert result["route"]=="database"
    assert len(e.calls)==2
    assert result["verification"]["routing"]["context_review"]=="accepted"


def test_context_review_cannot_override_retrieval_route(monkeypatch):
    w,g,e=workflow(monkeypatch,[db("Count records"),db("Count other records")])
    g.context_verdicts=iter([{"accepted":False,"replacement":{"route":"schema_metadata","metadata_operation":"table_list"}}])
    turn(w,"Count records")
    assert turn(w,"Count other records")["route"]=="clarification"
    assert len(e.calls)==1

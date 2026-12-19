import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lossmap.arms import run_arm_a_full, run_arm_b_retrieval, run_arm_c_compacted
from lossmap.example import toy_replay
from lossmap.render import load_and_render, render_trail_data
from lossmap.savant import SavantClient, SavantError, read_events
from lossmap.schema import validate_lossmap_output
from lossmap.scoring import aggregate_trail_metrics, calculate_trail_pair_metrics, score_tier2_single

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples"
def load(name):
    return json.loads((EX / name).read_text())
def cli(*args):
    return subprocess.run([sys.executable, "-m", "lossmap", *map(str,args)],
                          cwd=ROOT, capture_output=True, text=True)

class Stub:
    def __init__(self):
        self.calls = []
    def chat(self, messages, **opts):
        self.calls.append((messages, opts))
        if opts.get("response_schema",{}).get("name") == "lossmap_retrieval_query":
            content = json.dumps({"ready_to_judge":True,"queries":[],"symbols":[],"unit_indices":[],"rationale":"Enough excerpts."})
        elif opts.get("response_schema"):
            content = json.dumps(load("illustrative-prediction.json"))
        else:
            content = "A customer field was renamed after a handoff."
        return {"content":content,"raw":{"choices":[{"finish_reason":"stop"}],"usage":{}}}

class Release(unittest.TestCase):
    def test_read_whole_trace_exactly_once(self):
        trace = load_and_render(EX/"trace.json")
        mock = Stub()
        rec = run_arm_a_full(mock,trace,mode="lossmap",reasoning_effort="high",max_tokens=65536)
        self.assertTrue(rec["schema_valid"]); self.assertEqual(len(mock.calls),1)
        messages, opts = mock.calls[0]
        self.assertIn(trace.text,messages[1]["content"])
        self.assertEqual(opts["model"],"subq-savant-1.4"); self.assertTrue(opts["stream"])
        self.assertEqual(opts["max_tokens"],65536); self.assertEqual(opts["reasoning_effort"],"high")

    def test_retrieval_and_summary_are_distinct(self):
        trace = load_and_render(EX/"trace.json")
        for method,arm in [(run_arm_b_retrieval,"B"),(run_arm_c_compacted,"C")]:
            with self.subTest(arm=arm):
                mock=Stub(); rec=method(mock,trace,mode="lossmap")
                self.assertTrue(rec["schema_valid"]); self.assertEqual(rec["arm"],arm)
                self.assertGreaterEqual(len(mock.calls),2)

    def test_unknown_or_empty_history_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"bad.json"
            for content in ({},{"steps":[]}):
                p.write_text(json.dumps(content))
                self.assertNotEqual(cli("render",p).returncode,0)

    def test_trace_render_contains_stable_ids(self):
        t=render_trail_data({"spans":[{"span_id":"parent","span_name":"task","child_spans":[{"span_id":"child","span_name":"sort"}]}]})
        self.assertEqual(t.span_ids,["parent","child"]); self.assertIn("span_id=child",t.text)
        short=load_and_render(EX/"trace.json")
        self.assertEqual(short.span_ids,["0","1","2","3","4","5"])
        self.assertIn("STEP 0003",short.units[3].body)
        self.assertLess(short.units[0].end_line,short.units[-1].start_line)

    def test_offline_demo_checks_actual_serialized_records(self):
        r=toy_replay()
        self.assertEqual(r["without_rule"]["passed"],2); self.assertEqual(r["with_rule"]["passed"],3)
        self.assertNotIn("recordId",r["without_rule"]["result"]["items"][0])
        self.assertEqual(r["with_rule"]["result"]["items"][0]["recordId"],1)
        self.assertEqual(json.loads(cli("demo").stdout)["with_rule"]["passed"],3)

    def test_invalid_spans_and_labels(self):
        proposed=load("illustrative-prediction.json")
        self.assertTrue(validate_lossmap_output(proposed,max_step_index=5)[0])
        proposed["decisive"]["lost_at"]=99
        self.assertFalse(validate_lossmap_output(proposed,max_step_index=5)[0])
        p=cli("check",EX/"trace.json",EX/"illustrative-prediction.json")
        self.assertEqual(p.returncode,0); self.assertTrue(json.loads(p.stdout)["valid"])

    def test_score_includes_any_candidate_not_just_first_choice(self):
        proposed=load("illustrative-prediction.json"); truth=load("labels.json")
        proposed["decisive"]["lost_at"]=0
        result=score_tier2_single(truth,proposed,step_tol=1)
        self.assertTrue(result["loss_step_exact"])
        self.assertFalse(result["decisive_exact"])
        p=cli("score",EX/"trace.json",EX/"illustrative-prediction.json",EX/"labels.json")
        self.assertTrue(json.loads(p.stdout)["loss_step_exact"])

    def test_real_metric_is_per_history(self):
        alpha={"errors":[{"category":"Formatting Errors","location":"a"}]}
        beta={"errors":[{"category":"Formatting Errors","location":f"b{i}"} for i in range(3)]}
        empty={"errors":[]}
        pairs=[calculate_trail_pair_metrics(alpha,alpha),calculate_trail_pair_metrics(beta,empty)]
        self.assertEqual(aggregate_trail_metrics(pairs)["joint_accuracy"],0.5)  # not 1/4

    def test_inspect_needs_network_opt_in_and_key(self):
        p=cli("inspect",EX/"trace.json")
        self.assertNotEqual(p.returncode,0); self.assertIn("No request sent",p.stderr)
        with patch.dict(os.environ,{},clear=True), self.assertRaises(SavantError):
            SavantClient()

    def test_sse_accepts_only_final_content(self):
        stream=[b'data: {"choices":[{"delta":{"reasoning":"ignored","content":"hello"}}]}\n',
                b'data: {"choices":[{"delta":{"content":"!"},"finish_reason":"stop"}],"usage":{"completion_tokens":1}}\n',
                b'data: [DONE]\n']
        out=read_events(stream)
        self.assertEqual(out["content"],"hello!"); self.assertNotIn("ignored",str(out))
        self.assertEqual(out["raw"]["usage"]["completion_tokens"],1)

    def test_sse_rejects_partial_and_invalid_results(self):
        for seq in ([b'data: {"choices":[]}'],[b'data: not-json'],[b'data: {"error":{ "message":"stop" }}'],
                    [b'data: {"choices":[{"finish_reason":"length"}]}',b'data: [DONE]']):
            with self.subTest(seq=seq), self.assertRaises(SavantError): read_events(seq)

    def test_streaming_request_contract_without_a_real_key(self):
        with patch.dict(os.environ,{"SUBQ_API_KEY":"offline-unit-test"},clear=True):
            client=SavantClient()
        requests=[]
        def capture(request,timeout):
            requests.append(request)
            return io.BytesIO(b'data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}\ndata: [DONE]\n')
        client._open=capture
        self.assertEqual(client.chat([{"role":"user","content":"hello"}],label="test",
                                     response_schema={"name":"sample","schema":{"type":"object"}})["content"],"ok")
        request=requests[0]; self.assertEqual(request.full_url,"https://api.subq.ai/v1/chat/completions")
        payload=json.loads(request.data)
        self.assertTrue(payload["stream"]); self.assertTrue(payload["response_format"]["json_schema"]["strict"])

    def test_report_counts_agree_with_machine_readable_export(self):
        data=json.loads((ROOT/"evidence/results.json").read_text())
        planted=data["planted"]; self.assertEqual(planted["total_cases"],24)
        self.assertEqual(planted["within_3"],{"full":23,"retrieval":2,"rolling_summary":0})
        self.assertEqual(planted["exact"]["full"],21)
        self.assertEqual(data["real"]["histories"],13)
        self.assertFalse(data["replay"]["isolates_effect_of_checkpoint"])
        self.assertFalse(data["provenance"]["training_study_run"])

if __name__ == "__main__": unittest.main()

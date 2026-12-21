"""Follow-ups, original exam witnesses, validated subgraphs and local logging."""
from pathlib import Path
import json
import sqlite3
import tempfile
from unittest import TestCase
from fastapi.testclient import TestClient
from .app import create_app
from .engine import Run
from .journal import Journal
from .schema import QAAsk
from .retrieval import Corpus

ROOT=Path(__file__).resolve().parents[2]

class StudyRoutesTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c=Corpus(ROOT,dense=False)

    def ask(self,text,history=(),ids=(),**options):
        q=QAAsk(question=text,reader_section="xiti8-2",ids=list(ids),**options)
        run=Run(self.c,None,q,[{"question":t,"answer":"第八章的旧答复"} for t in history],lambda _:None,
                use_retrieval_models=False)
        r=run.run()
        for path in r["paths"]:
            self.assertTrue(path["source_ids"])
            for i,eid in enumerate(path["edges"]):
                edge=self.c.base.edge_map[eid]
                endpoints=[edge["a"],edge["b"]][::path["directions"][i]]
                self.assertEqual(endpoints,path["nodes"][i:i+2])
        return run,r

    def test_reader_does_not_override_dialogue(self):
        history=["第三章考哪些知识点？","具体到3-1呢？"]
        _,a=self.ask(history[1],history[:1])
        self.assertEqual(a["resolved_scope"]["section"],"xiti3-1")
        outline=next(x for x in a["facts"] if x["kind"]=="chapter_outline")
        for term in ("midterm","final"):
            proofs=[self.c.q[k] for k in outline["representative_ids"] if term in k and "证" in self.c.q[k]["stem"]]
            for topic in ("C0301","C0302"):
                self.assertTrue(any(topic in p["main"]+p["methods"] for p in proofs))
        _,a=self.ask("这章哪些补充结论考试时用的比较多，需要额外看看的？",history)
        self.assertEqual(a["resolved_scope"]["chapter"],3)
        self.assertIsNone(a["resolved_scope"]["section"])
        self.assertTrue(a["paths"])
        self.assertIn("supp-16",str(a["paths"]))
        self.assertIn("supp-22",str(a["paths"]))
        _,a=self.ask("第七章考什么？",history)
        self.assertEqual(a["resolved_scope"]["chapter"],7)

    def test_sections_are_not_exam_years_or_specific_problems(self):
        for text in ["习题3-1第9题怎么做？","AII 2017-2018 期末第12题"]:
            _,r=self.ask(text)
            self.assertIsNone(r["resolved_scope"]["section"])

    def test_global_resets(self):
        run,r=self.ask("有哪些知识是前面铺垫了，然后后面章节才会用的",["第三章有哪些考点","具体到3-1呢"])
        self.assertEqual(r["history_used"],0)
        self.assertIsNone(r["resolved_scope"]["chapter"])
        self.assertGreaterEqual(len(run.bundle.packet),12)
        text=str(run.bundle.prompt())
        for key in ("坐标","三重积分","曲面积分","曲线积分","换序","洛必达"):
            self.assertIn(key,text)
        self.assertTrue({"L052","R034","L071","L072"}<=set(r["edge_map"]))

    def test_ds_applications(self):
        run,r=self.ask("弧微分在整书都有哪些地方会用到？")
        for key in ("xiti9-1#q-9","zongxiti4#exam-17","xiti8-4#q-7"):
            self.assertIn(key,[x.source_id for x in run.bundle.packet.values()])
            self.assertTrue(any(p["nodes"][0]=="C0330" and key in p["nodes"] for p in r["paths"]))
        self.assertTrue(any(len(p["edges"])==2 for p in r["paths"]))

    def test_selected_stats_with_no_exam_filter(self):
        run,r=self.ask("这个考试考得多吗",ids=["supp-16"])
        self.assertEqual(r["tool_calls"][-1]["name"],"get_exam_stats")
        self.assertTrue(r["paths"])
        result=run._finish("建议先练构造辅助函数。","answer","model_answer")
        self.assertEqual(result["markdown"],"建议先练构造辅助函数。")

    def test_logging(self):
        with tempfile.TemporaryDirectory() as directory:
            j=Journal(Path(directory))
            q=QAAsk(question="密码=123456 查第三章")
            event={"event":"answer","data":{"markdown":"回答","history_turn":{"receipt":"hidden"},
                   "verification_receipt":"hidden","tool_calls":[{"name":"get_exam_stats","receipt":"hidden"}]}}
            self.assertTrue(j.record(q,event))
            for _ in range(2):self.assertTrue(j.save("d","same",1,"问题","回答"))
            db=sqlite3.connect(j.path)
            rows=db.execute("select * from turns").fetchall()
            db.close()
            self.assertEqual(len(rows),2)
            self.assertNotIn("hidden",str(rows))
            self.assertNotIn("123456",str(rows))
            self.assertIn("get_exam_stats",str(rows))
        with TestClient(create_app(corpus=self.c,model=None,state_dir=None,legacy_dir=None)) as client:
            self.assertEqual(client.get("/kg/local/qa-logs/turns.sqlite3").status_code,404)
            self.assertEqual(client.post("/api/chat/restore-log",json={},
                headers={"origin":"https://invalid.example"}).status_code,403)

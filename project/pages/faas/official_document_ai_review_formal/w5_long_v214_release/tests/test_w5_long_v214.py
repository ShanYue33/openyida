import unittest
import detail_quality as q
import text_evidence as t


class LongAttachment(unittest.TestCase):
    def setUp(self):
        self.term = "Affliliate Involvment Letter"
        self.fixed = "Affiliate Involvement Letter"
        self.name = "X"*48 + "-" + self.term + ".pdf"
        self.detail = dict(originalSnippet=self.name, rule="W5 错别字与文字准确性", location="上传附件标题第2项")
        self.source = dict(source="attachment", sourceId="attachment:2", parts=[self.name], complete=True)
        self.option = dict(correctedSnippet=self.name.replace(self.term,self.fixed),
                           meaningPreserved=True,contextSupported=True,reason="两个拼写错误")
        self.entry = dict(decision="confirmed",textCheck=dict(kind="ordinary_word",basis="lexical_norm",
                          originalAcceptable=False,options=[self.option]))

    def project(self):
        return q.attachment_edit_window(self.entry,dict(detail=self.detail),[self.source])

    def test_whole_words(self):
        self.assertEqual(len(self.name),81)
        e,d = self.project()
        self.assertEqual(d["originalSnippet"],self.term)
        result=t.check(e,d)
        self.assertEqual(result["correctedSnippet"],self.fixed)
        self.assertEqual(self.name.replace(self.term,self.fixed),self.option["correctedSnippet"])

    def test_other_attachment(self):
        self.source["sourceId"]="attachment:1"
        self.assertEqual(self.project()[1],self.detail)

    def test_no_body_exception(self):
        self.detail["location"]="正文第1行"
        self.assertEqual(self.project()[1],self.detail)

    def test_other_rule(self):
        self.detail["rule"]="K4"
        self.assertEqual(self.project()[1],self.detail)

    def test_partial_source(self):
        self.source["complete"]=False
        self.assertEqual(self.project()[1],self.detail)

    def test_repeated_span(self):
        self.source["parts"]=[self.name+"-"+self.term]
        self.assertEqual(self.project()[1],self.detail)

    def test_distant_changes(self):
        self.option["correctedSnippet"]="Z"+self.option["correctedSnippet"][1:]
        self.assertEqual(self.project()[1],self.detail)

    def test_no_support(self):
        self.option["contextSupported"]=False
        self.assertEqual(t.check(*self.project())["decision"],"uncertain")

    def test_local_source_when_document_not_in_prompt(self):
        import json
        self.detail.update(issueTitle="文字存在错别字", riskLevel="黄色预警", description="标题英文拼写错误",
                           suggestion="请核实英文拼写。", handleType="人工确认")
        self.entry.update(id="a",reasonCode="defect_confirmed",reason="英文拼写错误",
                          detail={k:self.detail[k] for k in ("issueTitle","description","suggestion")})
        raw=json.dumps(dict(verdicts=[self.entry]))
        batch=[dict(id="a",detail=self.detail)]
        self.assertEqual(q.decisions(raw,batch,[])["a"]["decision"],"uncertain")
        result=q.decisions(raw,batch,[],attachment_sources=[self.source])["a"]
        self.assertEqual(result["decision"],"confirmed")
        self.assertEqual(result["detail"]["originalSnippet"],self.term)
        self.assertEqual(result["correctedSnippet"],self.fixed)

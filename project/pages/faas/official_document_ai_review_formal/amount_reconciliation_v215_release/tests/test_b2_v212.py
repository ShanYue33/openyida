import unittest
import review_core as c


class AttachmentListTests(unittest.TestCase):
    def detail(self, body, uploads, state="available"):
        return c.build_attachment_consistency_detail(dict(
            mode="formal", bodyText=body, attachmentTitles=uploads,
            _attachmentFieldReadState=state))

    def test_no_list(self):
        d = self.detail("妥否，请批示。", ["合同.pdf", "发票.pdf"])
        self.assertEqual((d["riskLevel"], d["handleType"]), ("黄色预警", "人工确认"))
        self.assertIn("2个", d["description"])

    def test_no_files(self):
        self.assertFalse(self.detail("请批示。", []))

    def test_unavailable(self):
        self.assertFalse(self.detail("请批示。", ["旧文件.pdf"], "unavailable"))

    def test_extra_evidence(self):
        self.assertFalse(self.detail("附件：合同", ["发票.pdf", "合同.pdf"]))

    def test_missing_upload(self):
        self.assertEqual(self.detail("附件：合同", [])["riskLevel"], "红色风险")

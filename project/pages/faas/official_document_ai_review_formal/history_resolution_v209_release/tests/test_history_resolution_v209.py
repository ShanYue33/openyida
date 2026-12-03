import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
os.environ.update(YIDA_ENV_PROFILE='formal', YIDA_RUNTIME_CONFIG_PATH=str(BASE/'formal-runtime-config.json'),
                  YIDA_WRITE_ENABLED='false')
import history_resolution as h
import review_core as c


class PairedHistoryTests(unittest.TestCase):
    def replay(self, payload, first, frozen=None):
        rf = c.REVIEW_RECORD_FIELDS
        snapshot = c.review_source_snapshot(payload)
        if frozen:
            self.assertEqual(snapshot['records'], frozen['sourceSnapshot']['records'])
            self.assertEqual(snapshot['cells'], frozen['sourceSnapshot']['cells'])
            snapshot = frozen['sourceSnapshot']
        payload['_historyResolutionContext'] = {'snapshotSha256': snapshot['sha256'], 'complete': True}
        payload['_sourceHistoryJob'] = {
            'resolutionEvidence': {key: value for key, value in (frozen or {}).get('resolutionEvidence', {}).items()
                                   if value['decision'] == 'corrected'},
        }
        with patch.object(c, 'review_source_snapshot', return_value=snapshot), \
                patch.object(c, 'update_review_record_detail_subtable') as write, \
                patch.object(c, 'call_dingtalk_ai', side_effect=AssertionError('No fresh model call expected')) as ai:
            c.reconcile_pilot_history_status(payload, 'CURRENT', [], [({}, first, 'ORIGINAL')])
        ai.assert_not_called()
        central = write.call_args.args[2]
        sf = c.get_form_config(payload)
        projected = c.build_source_detail_rows_from_review_record_rows(central, sf, preserve_status=True)
        history = c.build_pilot_history_rows(projected, sf)
        statuses = {row[rf['detailIssueTitle']]: row[rf['detailResolved']] for row in central}
        self.assertEqual({row[sf['historyDetailIssueTitle']]: row[sf['historyDetailResolved']] for row in history}, statuses)
        return statuses

    def test_reworded_closing_still_violates_f5(self):
        old = dict(sourceFormUuid=c.HISTORY_STATUS_PILOT_FORM_UUID, sourceFormInstId='SOURCE',
                   documentTitle='关于设备采购的请示', documentType='请示',
                   bodyText='<p>拟申请购置办公设备。</p><p>以上妥否，请批示。</p>')
        new = dict(old, bodyText='<p>拟申请购置办公设备。</p><p>以上请领导研究批示。</p>')
        detail = c.detect_f5_details(old, c.parse_document_structure(old))
        self.assertEqual(len(detail), 1)
        rf = c.REVIEW_RECORD_FIELDS
        rows = c.build_record_detail_rows(detail, rf)
        s = c.review_source_snapshot(old)
        record = {rf['detailTable']: rows, rf['flowActionPayload']: {'sourceSync': {
            'sourceSnapshotSha256': s['sha256'],
            'data': c.source_sync_pack({'historyJob': {'sourceSnapshot': s, 'currentRows': rows}}),
        }}}
        self.assertEqual(self.replay(new, record), {'请示结束语不符合规范': c.HISTORY_STATUS_STILL})

    def test_w5_cannot_borrow_a_preexisting_correct_line(self):
        before = '拟在下周自向供应商函询，确认供货时间。'
        after = '拟在下周向供应商函询，确认供货时间。'
        candidate = {'id': 'w5', 'kind': 'body', 'ruleIds': ['W5'], 'detail': {
            'issueTitle': '文字存在多字', 'location': '正文第1行', 'originalSnippet': before,
            'description': '原文存在漏字或多字，最小修改结果见建议。',
            'suggestion': '建议修改为“'+after+'”。',
        }}
        original = {'verifiedFinding': True, 'tableCell': False, 'context': before}
        saved = {'records': [{'sourceId': 'body', 'text': after}]}
        positive = h.rule_bound_resolution(c, candidate, original, before, saved, {})
        self.assertEqual(positive['decision'], 'corrected')
        self.assertIsNone(h.rule_bound_resolution(c, candidate, original, before+'\n'+after, saved, {}))
        saved['records'][0]['text'] = before.replace('下周', '本周')
        self.assertIsNone(h.rule_bound_resolution(c, candidate, original, before, saved, {}))

    @unittest.skipUnless(
        all(os.environ.get(key) for key in ('YIDA_HISTORY_REPLAY_BEFORE', 'YIDA_HISTORY_REPLAY_AFTER')),
        'Set the local saved read-only audit files',
    )
    def test_replays_saved_rounds(self):
        first, second = (
            json.loads(Path(os.environ[key]).read_text(encoding='utf-8'))
            for key in ('YIDA_HISTORY_REPLAY_BEFORE', 'YIDA_HISTORY_REPLAY_AFTER')
        )
        rf = c.REVIEW_RECORD_FIELDS
        before, after = (item['central']['formData'] for item in (first, second))
        job = c.source_sync_unpack(c.parse_flow_compensation_task(after)['sourceSync']['data'])['historyJob']
        authored = second['authored']
        payload = dict(sourceFormUuid=after[rf['sourceFormUuid']], sourceFormInstId=after[rf['sourceInstanceId']],
                       processInstanceId=second['source']['processInstanceId'], documentType='请示',
                       documentTitle=authored['documentTitle'], bodyText=authored['bodyRichText'],
                       attachments=authored['attachments'])
        self.assertEqual(self.replay(payload, before, job), {
            '请示结束语不符合规范': h.RESOLVED,
            '涉外结算金额未明确税务属性': c.HISTORY_STATUS_NOT_DETECTED,
            '文字存在多字': h.RESOLVED,
            '重复字疑误': h.RESOLVED,
        })
        receipts = payload['_sourceHistoryJob']['resolutionEvidence'].values()
        self.assertEqual({item.get('method') for item in receipts},
                         {None, 'paired-f5-tail', 'paired-w5-verified-deletion'})


if __name__ == '__main__':
    unittest.main()

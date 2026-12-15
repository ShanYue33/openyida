import copy,json,sys,unittest
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import review_core as c
import source_recovery as r

class HistoryDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        names=('IssueTitle','RiskLevel','Rule','Location','OriginalSnippet','Description','Suggestion','HandleType','Resolved')
        self.sf={'detailTable':'current','historyDetailTable':'history'}
        for prefix in ('detail','historyDetail'):
            self.sf.update({prefix+n:prefix+n for n in names})
        self.rf=c.REVIEW_RECORD_FIELDS
        self.row={self.rf['detailIssueTitle']:'重复字',self.rf['detailRule']:'K4 标点与文字表述规范',
                  self.rf['detailOriginalSnippet']:'结结束',self.rf['detailResolved']:c.HISTORY_STATUS_CURRENT}
        self.job={'currentRows':[self.row],'ruleIds':['K4'],'priorSourceRows':[],'preparedRows':[self.row]}
        self.saved={'patch':{},'historyJob':self.job}
        self.task={'sourceSync':{'data':c.source_sync_pack(self.saved)}}
        self.p={'_flowCompensationTask':self.task}
        self.actual={self.rf['detailTable']:[]}
        self.stack.enter_context(patch.object(c,'get_form_config',return_value=self.sf))
        self.stack.enter_context(patch.object(c,'read_flow_compensation_record',side_effect=lambda *a:{'formData':copy.deepcopy(self.actual)}))
        self.store=self.stack.enter_context(patch.object(c,'save_source_sync_task'))
        self.fence=self.stack.enter_context(patch.object(c,'assert_source_sync_write_fence'))
        self.write=self.stack.enter_context(patch.object(c,'update_review_record_detail_subtable',side_effect=lambda p,i,rows,**kw:self.actual.update({self.rf['detailTable']:copy.deepcopy(rows)})))
    def deliver(self):return r.deliver_history(c,self.p,'record',self.task,self.saved)
    def test_response_lost_after_central_history_commit_is_read_back(self):
        def write(p,i,rows,**kw):
            self.actual[self.rf['detailTable']]=copy.deepcopy(rows)
            raise TimeoutError('lost response')
        self.write.side_effect=write
        self.deliver();self.deliver()
        self.assertEqual(self.write.call_count,1)
        self.assertEqual(len(self.saved['patch']['current']),1)
        self.assertEqual(self.saved['patch']['history'],[])
    def test_silent_central_history_loss_stops_source_sync(self):
        self.write.side_effect=lambda *a,**kw:None
        with self.assertRaises(c.ReviewError) as err:self.deliver()
        self.assertEqual(err.exception.code,'SOURCE_SYNC_SCHEMA_MISMATCH')
        self.assertNotIn('history',self.saved['patch'])
    def test_history_fetch_failure_retains_input_for_cross_request_recovery(self):
        del self.job['preparedRows']
        with patch.object(c,'reconcile_historical_review_detail_resolution',side_effect=TimeoutError('history query')):
            with self.assertRaises(TimeoutError):self.deliver()
        durable=c.source_sync_unpack(self.task['sourceSync']['data'])
        self.assertEqual(durable['historyJob']['currentRows'],[self.row])
        self.saved=json.loads(json.dumps(durable))
        def recover(p,*a):p['_sourceHistoryJob']['preparedRows']=[self.row]
        with patch.object(c,'reconcile_historical_review_detail_resolution',side_effect=recover):self.deliver()
        self.assertEqual(len(self.saved['patch']['current']),1)
    def test_source_only_legacy_history_is_preserved_without_duplication(self):
        old={'historyDetailIssueTitle':'原历史','historyDetailRule':'F2','historyDetailOriginalSnippet':'批准：张三','historyDetailResolved':'历史记录'}
        self.p['_sourceHistoryJob']={'priorSourceRows':[old]}
        rows=r.preserve_source_history(c,self.p,[self.row])
        self.assertEqual(len(rows),2)
        self.assertEqual(r.preserve_source_history(c,self.p,rows),rows)
        self.assertEqual(rows[1][self.rf['detailOriginalSnippet']],'批准：张三')
    def test_source_drift_prevents_central_history_write(self):
        self.fence.side_effect=c.ReviewError('SOURCE_SYNC_CONFLICT','round changed')
        with self.assertRaises(c.ReviewError):self.deliver()
        self.write.assert_not_called()
    def test_yida_read_alias_is_not_a_stale_status_write_requirement(self):
        self.job['preparedRows'][0][self.rf['detailResolved']+'_id']='否'
        self.actual[self.rf['detailTable']]=[dict(self.row,**{self.rf['detailResolved']+'_id':c.HISTORY_STATUS_CURRENT})]
        self.deliver()
        self.write.assert_not_called()
        self.assertNotIn(self.rf['detailResolved']+'_id',self.job['preparedRows'][0])

if __name__=='__main__':unittest.main()

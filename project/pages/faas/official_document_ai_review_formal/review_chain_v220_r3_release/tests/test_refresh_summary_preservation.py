import pathlib,sys,unittest
from contextlib import ExitStack
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import review_core as c

class ResultSummaryPreservationTests(unittest.TestCase):
    def check_preservation(self,original):
        request={'requestId':'summary-preservation','sourceFormUuid':'form','expectedRecordId':'old','expectedSourceSnapshotSha256':'hash'}
        source={'record':'old','summary_field':original}
        def hydrate(p):
            p.update(mode='formal',summary='',documentTitle='合成标题',bodyText='合成正文。',attachmentTitles=[],_reviewSourceHash='hash',_sourceFormData=source,reviewCount=2,returnModifyCount=1)
        def pipeline(p,request_id=''):
            self.assertEqual(p['summary'],'','Stored summary must not enter review evidence')
            p.update(summary='模型产生的不同摘要',_summaryGeneratedByAi=True)
            p['_sourceDiagnostics']={'typoReview':{'complete':True,'windowCount':1,'checkedWindowIds':['1']},
                'omissionReview':{'complete':True,'sentenceCount':2,'checkedSentenceIds':['1','2']}}
            return {'details':[],'documentSummary':'模型产生的不同摘要'}
        def preserved(p,*args,**kwargs):
            self.assertEqual(p['summary'],original)
            self.assertFalse(p['_summaryGeneratedByAi'])
            return {}
        def create(p,*args,**kwargs):
            preserved(p)
            receipt=p['_flowCompensationTask']['reviewCheckStatus']
            self.assertTrue(receipt['w5']['complete'])
            self.assertEqual(receipt['w5Omission']['checkedCount'],2)
            return 'new'
        with ExitStack() as stack:
            def mock(name,**kw):return stack.enter_context(patch.object(c,name,**kw))
            stack.enter_context(patch.object(c.source_recovery,'verify',side_effect=lambda _,p:p.update(sourceFormInstId='source')))
            mock('require_formal_runtime_ready');mock('hydrate_formal_payload',side_effect=hydrate)
            mock('get_form_config',return_value={'recordId':'record'});mock('get_source_field_config',return_value={'summary':'summary_field'})
            mock('fetch_source_instance',return_value={});mock('extract_source_form_data',return_value=source)
            mock('find_same_submission_record',return_value=None);mock('assert_live_review_source_unchanged')
            mock('run_ai_review_pipeline',side_effect=pipeline);mock('apply_deterministic_reviews');mock('apply_final_source_boundary')
            mock('ensure_document_summary',side_effect=AssertionError('No extra summary generation in result-only refresh'))
            mock('apply_generated_document_summary',side_effect=AssertionError('Must not replace the preserved summary'))
            central=mock('create_review_record',side_effect=create);source_patch=mock('update_formal_success',side_effect=preserved)
            mock('safe_reconcile_review_detail_resolution',return_value='');mock('save_source_sync_task');mock('synchronize_source_result')
            mock('build_result',return_value={});mock('notify_formal_review_result',side_effect=AssertionError('No notification'))
            result=c.refresh_result_only(request)
            self.assertEqual(result['summaryStatus'],'preserved_result_only')
            self.assertEqual(result['flowActionStatus'],'not_attempted')
            central.assert_called_once();self.assertEqual(source_patch.call_count,2)
    def test_existing_summary_preserved_in_new_central_and_source(self):
        self.check_preservation('原有摘要，保留原日期和原表述。')
    def test_intentionally_empty_summary_stays_empty_in_both_projections(self):
        self.check_preservation('')

if __name__=='__main__':unittest.main()

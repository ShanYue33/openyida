"""Source identity and result-sync policy. No AI or workflow operations."""
import hashlib
import hmac
import json
import os

VERSION = 'source-recovery-v1-server-binding'
_KEY = os.urandom(32)


def binding(c, p):
    return [str(p.get('appType') or c.APP_TYPE_DEFAULT),
            str(p.get('sourceFormUuid') or p.get('formUuid') or ''),
            str(p.get('sourceFormInstId') or p.get('formInstId') or ''),
            str(p.get('processInstanceId') or p.get('procInstId') or '')]


def seal(values):
    return hmac.new(_KEY, json.dumps(values, ensure_ascii=False).encode(), hashlib.sha256).hexdigest()


def verified(c, p):
    values = binding(c, p)
    proof = p.get('_serverSourceIdentity') or {}
    return (proof.get('binding') == values and
            hmac.compare_digest(str(proof.get('seal') or ''), seal(values)))


def verify(c, p, force=False):
    """A serialized task carries identifiers, never authority. Reprove on resume."""
    if p.get('mode') != 'formal':
        return None
    if not force and verified(c, p):
        return None
    app, form_uuid, source_id, process_id = binding(c, p)
    if form_uuid and form_uuid not in c.FORM_SOURCE_FIELDS:
        raise c.ReviewError('SOURCE_IDENTITY_MISMATCH', 'Source form is not configured')
    process = None
    if process_id:
        process = c.fetch_dingtalk_yida_process_instance(p, process_id)
        actual_process = c.find_first_value(process, ['processInstanceId', 'procInstId', 'procInsId'])
        actual_form = c.find_first_value(process, ['formUuid', 'sourceFormUuid'])
        linked = c.find_first_value(process, ['formInstanceId', 'formInstId'])
        if actual_process != process_id or not actual_form or (form_uuid and actual_form != form_uuid):
            raise c.ReviewError('SOURCE_IDENTITY_MISMATCH', 'Process ID or source form association differs')
        form_uuid = form_uuid or actual_form
        source_id = source_id or linked or process_id
        if linked and source_id != linked:
            raise c.ReviewError('SOURCE_IDENTITY_MISMATCH', 'Process belongs to another form instance')
    if not source_id or not form_uuid or form_uuid not in c.FORM_SOURCE_FIELDS:
        raise c.ReviewError('SOURCE_IDENTITY_UNVERIFIED', 'Missing configured source identity')
    # Do not fall through to other source forms while validating a binding.
    read_payload = dict(p, sourceFormUuid=form_uuid, _strictSourceFormUuid=form_uuid)
    form = c.fetch_dingtalk_yida_form_instance_by_id(read_payload, source_id)
    actual_id = c.find_first_value(form, ['formInstanceId', 'formInstId'])
    actual_form = c.find_first_value(form, ['formUuid', 'sourceFormUuid'])
    if actual_id != source_id or actual_form != form_uuid:
        raise c.ReviewError('SOURCE_IDENTITY_MISMATCH', 'Form lookup did not confirm the exact identity')
    form_process = c.find_first_value(form, ['processInstanceId', 'procInstId', 'procInsId'])
    if process_id and form_process and form_process != process_id:
        raise c.ReviewError('SOURCE_IDENTITY_MISMATCH', 'Form belongs to another process')
    if process_id:
        linked = c.find_first_value(process, ['formInstanceId', 'formInstId'])
        if source_id != process_id and not (linked == source_id or form_process == process_id):
            raise c.ReviewError('SOURCE_IDENTITY_UNVERIFIED', 'Distinct IDs require an explicit server association')
        # Same-ID process forms may omit a separate form ID in process info.
        # Both authenticated APIs must return the exact ID and form UUID, and
        # the authored fields must agree. A caller flag never grants authority.
        sf = c.FORM_SOURCE_FIELDS[form_uuid]
        a, b = c.extract_source_form_data(process, sf), c.extract_source_form_data(form, sf)
        for name in ('documentTitle', 'bodyRichText', 'attachments'):
            key = sf.get(name)
            if key and a.get(key) != b.get(key):
                raise c.ReviewError('SOURCE_IDENTITY_SNAPSHOT_CHANGED', 'Source changed between identity reads')
    p.update(sourceFormUuid=form_uuid, sourceFormInstId=source_id, formInstId=source_id)
    values = binding(c, p)
    p['_serverSourceIdentity'] = {'binding': values, 'seal': seal(values)}
    return {'process': process, 'form': form}


def error_policy(c, error):
    code = str(getattr(error, 'code', ''))
    text = c.safe_error(error, 2000).lower()
    if (c.is_permission_error(error) or code.startswith(('SOURCE_IDENTITY_', 'SOURCE_FORM_', 'SOURCE_PROCESS_'))
            or code in ('UNKNOWN_FORM', 'PARAM_MISSING', 'ENV_MISSING', 'SOURCE_FIELDS_UNAVAILABLE',
                        'REVIEW_SOURCE_CHANGED', 'SOURCE_SYNC_CONFLICT', 'SOURCE_SYNC_SCHEMA_MISMATCH',
                        'FAILURE_RESULT_CHANGED', 'REFRESH_RECORD_CHANGED', 'SOURCE_ACTOR_TASK_CHANGED')
            or any(s in text for s in ('invalid field', 'field not found', 'schema mismatch', '字段不存在'))):
        return 'blocked'
    return 'retry'


def differing_fields(c, p, actual, patch):
    return [key for key, value in patch.items()
            if not c.source_sync_patch_matches(p, actual, {key: value})]


def record_failure(c, p, sync, error):
    latest = c.source_sync_diagnostics(p, error)
    fields = c.get_form_config(p)
    latest['unsyncedFields'] = [{'fieldId': f, 'name': next((k for k, v in fields.items() if v == f), f)}
                              for f in p.get('_sourceSyncMissingFields', [])]
    latest['retryPolicy'] = error_policy(c, error)
    sync.setdefault('firstFailure', sync.get('primaryDiagnostics') or sync.get('diagnostics') or latest)
    sync['latestFailure'] = latest
    sync['primaryDiagnostics'] = sync['firstFailure']
    sync['diagnostics'] = latest
    sync['status'] = 'blocked' if latest['retryPolicy'] == 'blocked' else 'pending'
    return latest


def prepare_history(c, p, parsed):
    if not c.is_history_status_pilot(p) or not c.should_reconcile_review_detail_resolution(p, parsed):
        return
    fields = c.get_form_config(p)
    p.setdefault('_sourceHistoryJob', {
        'currentRows': c.build_record_detail_rows(c.issue_grouping.atoms(parsed.get('details') or []), c.REVIEW_RECORD_FIELDS),
        'ruleIds': sorted(c.review_detail_rule_ids(parsed.get('details') or [])),
        'priorSourceRows': (p.get('_sourceFormData') or {}).get(fields['historyDetailTable']) or [],
        'sourceSnapshot': c.review_source_snapshot(p),
    })


def preserve_source_history(c, p, rows):
    """Retain source-only legacy history as well as the central history view."""
    job = p.get('_sourceHistoryJob') or {}
    sf, rf = c.get_form_config(p), c.REVIEW_RECORD_FIELDS
    names = ('IssueTitle','RiskLevel','Rule','Location','OriginalSnippet','Description','Suggestion','HandleType','Resolved')
    # Read aliases such as selectField_x_id are generated by Yida. They may
    # still contain the old status after its display value changes; they are
    # not editable review fields or evidence for a failed business write.
    out = [{rf['detail'+n]: row.get(rf['detail'+n], '') for n in names if rf.get('detail'+n)} for row in rows]
    known = {c.pilot_occurrence_key(row, rf) for row in out
             if row.get(rf['detailResolved']) != c.HISTORY_STATUS_CURRENT}
    for row in job.get('priorSourceRows', []):
        item = {rf['detail'+n]: row.get(sf.get('historyDetail'+n), '') for n in names if rf.get('detail'+n)}
        key = c.pilot_occurrence_key(item, rf)
        if any(c.simple_text_value(item.get(rf.get('detail'+n))) for n in ('IssueTitle','Rule','OriginalSnippet')) and key not in known:
            out.append(item);known.add(key)
    return out


def deliver_history(c, p, record_id, task, saved):
    """Rebuild/deliver an already saved history projection without model calls."""
    job = saved['historyJob']
    p['_sourceHistoryJob'] = job
    if 'preparedRows' not in job:
        try:
            c.reconcile_historical_review_detail_resolution(p, set(job['ruleIds']), record_id, job['currentRows'])
        finally:
            # Persist the exact planned rows even when the table response fails.
            task['sourceSync']['data'] = c.source_sync_pack(saved)
            c.save_source_sync_task(p, record_id)
        if 'preparedRows' not in job:
            raise c.ReviewError('SOURCE_HISTORY_NOT_READY', 'Central history preparation is incomplete')
    rows = preserve_source_history(c, p, job['preparedRows'])
    job['preparedRows'] = rows
    rf, sf = c.REVIEW_RECORD_FIELDS, c.get_form_config(p)
    expected = {rf['detailTable']: rows}
    actual = c.read_flow_compensation_record(p, record_id)['formData']
    if not c.source_sync_patch_matches(p, actual, expected):
        c.assert_source_sync_write_fence(p)
        try:
            c.update_review_record_detail_subtable(p, record_id, rows, raw_pilot=True)
        except Exception:
            actual = c.read_flow_compensation_record(p, record_id)['formData']
            if not c.source_sync_patch_matches(p, actual, expected):raise
        actual = c.read_flow_compensation_record(p, record_id)['formData']
        if not c.source_sync_patch_matches(p, actual, expected):
            p['_sourceSyncMissingFields'] = [rf['detailTable']]
            raise c.ReviewError('SOURCE_SYNC_SCHEMA_MISMATCH', 'Central current/history rows did not persist')
    projected = c.build_source_detail_rows_from_review_record_rows(rows, sf, preserve_status=True)
    current = [x for x in projected if x.get(sf['detailResolved']) == c.HISTORY_STATUS_CURRENT]
    if not current and p.get('_sourceAiDetailRows'):
        pending_amount = (task.get('reviewCheckStatus') or {}).get('amountReview',{}).get('pendingCount')
        current = [c.failure_no_current_notice_row(sf) if pending_amount else c.pilot_no_current_notice_row(sf)]
    saved['patch'][sf['detailTable']] = current
    saved['patch'][sf['historyDetailTable']] = c.build_pilot_history_rows(projected, sf)
    task['sourceSync']['data'] = c.source_sync_pack(saved)
    c.save_source_sync_task(p, record_id)

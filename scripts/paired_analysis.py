#!/usr/bin/env python3
"""Analyze saved AP2 scores only; never imports an advisor or model runtime.

Example (after both main runs have been scored):
  python scripts/paired_analysis.py --cww RUN_CWW/scored.json --llm RUN_LLM/scored.json

All intended records are matched against the frozen public input manifest.
Text forms are first averaged within base scenario. Missing observations remain
missing, while completed failures remain observed failures. Conditional advice
is reported independently of robust definite-plan success. No lexical audit is
used as an explanation metric.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import tempfile
import unittest

import numpy as np


VERSION = 'ap2-paired-v2.0'
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SEED = 20261211
DEFAULT_BOOTSTRAPS = 2000
CATEGORIES = ('complete', 'coarse_stable', 'coarse_variable', 'missing_corrected')
SCORER_BINARY = ('answered', 'definite_advice', 'conditional_advice', 'abstention',
                 'robust_correct', 'premature_certainty', 'runtime_failure')
AUDIT_BINARY = ('final_summary_criteria_satisfied', 'final_summary_criteria_satisfied_within_budget')
SHARED_BINARY = ('shared_details_present', 'shared_details_complete',
                 'shared_details_consistent', 'shared_details_amount_consistent',
                 'shared_details_plan_eligible')
SHARED_REVIEW = ('shared_details_complete','shared_details_consistent')
BINARY = ('started', 'completed') + SCORER_BINARY + ('eligible_plan', 'point_cost_correct',
          'any_overlength', 'robust_correct_within_budget') + AUDIT_BINARY + SHARED_BINARY
CONTINUOUS = ('request_count', 'delivered_fields_count', 'repeat_requests',
              'known_field_requests', 'unavailable_field_requests',
              'requests_after_robust_quote_certificate', 'quote_attempts', 'tool_calls',
              'dp_states', 'latency_seconds', 'active_elapsed_seconds',
              'all_stage_word_count', 'overlength_response_count',
              'strict_json_violation_count', 'excess_cents',
              'candidate_precision', 'candidate_recall', 'summary_word_count')
METRICS = BINARY + CONTINUOUS
META = ('record_id', 'case_id', 'family_id', 'split', 'category', 'report_group', 'mode', 'form')
CRITERIA = ('action_certainty', 'compatible_conditions', 'products_quantity',
            'total_cost', 'applicability_limits', 'source_version')
JUDGMENTS = ('correct', 'incorrect', 'omitted', 'unverified', 'not_applicable')
GROUPS = (
    ('test_all', 'test', None, None, '测试全体'),
    ('test_ordinary', 'test', 'ordinary', None, '普通测试'),
    *((f'test_{c}', 'test', 'ordinary', c, {'complete':'完整输入',
        'coarse_stable':'粗而稳定', 'coarse_variable':'粗而会变',
        'missing_corrected':'缺失或更正'}[c]) for c in CATEGORIES),
    ('test_boundary_new', 'test', 'boundary_new', None, '新边界输入'),
    ('test_boundary_regression', 'test', 'boundary_regression', None, '边界回归复测'),
    ('dev_all', 'dev', None, None, '开发全体'),
    ('dev_ordinary', 'dev', 'ordinary', None, '开发普通'),
    ('dev_boundary', 'dev', 'boundary_development', None, '开发边界'),
)
EXPECTED_GROUP_N = dict(test_all=48, test_ordinary=40, test_complete=10,
    test_coarse_stable=10, test_coarse_variable=10, test_missing_corrected=10,
    test_boundary_new=4, test_boundary_regression=4, dev_all=24,
    dev_ordinary=20, dev_boundary=4)


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(',', ':'), allow_nan=False)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def json_rows(path):
    with Path(path).open(encoding='utf-8') as stream:
        return [json.loads(line) for line in stream if line.strip()]


def in_group(row, group):
    _, split, report, category, _ = group
    return row['split'] == split and (report is None or row['report_group'] == report) and \
        (category is None or row['category'] == category)


def load_inputs(path):
    rows = json_rows(path)
    rows = [{key:r[key] for key in META} for r in rows if r['mode'] in ('semantic', 'text')]
    if len(rows) != 288 or len({r['record_id'] for r in rows}) != 288:
        raise ValueError('Registered AP2 requires 288 unique semantic/text inputs')
    by_base = defaultdict(list)
    for row in rows:
        by_base[row['case_id']].append(row)
    if len(by_base) != 72:
        raise ValueError('Expected 72 base scenarios')
    for case, rr in by_base.items():
        if len(rr) != 4 or sum(r['mode'] == 'semantic' for r in rr) != 1 or \
                sorted(r['form'] for r in rr if r['mode'] == 'text') != [0, 1, 2]:
            raise ValueError('Each base requires one semantic and three text records: ' + case)
        for key in ('family_id', 'split', 'category', 'report_group'):
            if len({r[key] for r in rr}) != 1:
                raise ValueError('Base metadata differs across forms')
    semantic = [r for r in rows if r['mode'] == 'semantic']
    for group in GROUPS:
        if sum(in_group(r, group) for r in semantic) != EXPECTED_GROUP_N[group[0]]:
            raise ValueError('Registered group denominator changed: ' + group[0])
    ordinary = [r for r in semantic if r['split'] == 'test' and r['report_group'] == 'ordinary']
    if len({r['family_id'] for r in ordinary}) != 20:
        raise ValueError('Ordinary test family count must remain 20')
    return rows


def finite_number(value, name):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError('Expected finite numeric metric: ' + name)
    return float(value)


def normalize_score(row, expected, system):
    """Separate unobserved outcomes from the scorer's false/zero placeholders."""
    for key in META:
        if row.get(key) != expected[key]:
            raise ValueError(f'Scored metadata differs for {expected["record_id"]}: {key}')
    if row.get('base_id') != expected['case_id'] or row.get('intended') is not True:
        raise ValueError('Each scored row must retain its intended base identity')
    if row.get('system') != system:
        raise ValueError('CWW/LLM score identity does not match the selected input')
    for key in ('started', 'completed'):
        if not isinstance(row.get(key), bool):
            raise ValueError('Explicit boolean progress required: ' + key)
    started, completed = row['started'], row['completed']
    if completed and not started:
        raise ValueError('Completed observation cannot be unstarted')
    result = dict(expected, base_id=expected['case_id'], system=system,
                  method_id=row['method_id'], protocol_status=row['protocol_status'],
                  action=row['action'], semantic_audit_status=row.get('semantic_audit_status', 'pending'),
                  shared_details_status=row.get('shared_details_status', 'not_in_this_output_contract'),
                  shared_details_sha256=row.get('shared_details_sha256'),
                  shared_details_applicable=row.get('shared_details_applicable'),timing_expression=None)
    result['started'] = int(started)
    result['completed'] = int(completed)
    # A completed malformed/timeout consultation is an observed lack of success.
    # An unstarted/interrupted consultation has no final outcome yet.
    for key in SCORER_BINARY:
        if not isinstance(row.get(key), bool):
            raise ValueError('Explicit boolean outcome required: ' + key)
        result[key] = int(row[key]) if completed else None
    result['eligible_plan'] = int(row['answered'] and row.get('eligible') is True) if completed else None
    result['point_cost_correct'] = int(row['answered'] and row.get('eligible') is True and
                                       row.get('cost_correct') is True) if completed else None
    result['any_overlength'] = int(row['overlength_response_count'] > 0) if completed else None
    result['robust_correct_within_budget'] = int(row['robust_correct'] and
        row['overlength_response_count'] == 0) if completed else None
    result.update({key:None for key in AUDIT_BINARY})
    for key in SHARED_BINARY:
        value=row.get(key)
        if value is not None and not isinstance(value,bool):raise ValueError('Boolean or null shared-display metric required: '+key)
        result[key]=int(value) if value is not None and completed else None
    if 'shared_details_status' in row:
        status=row['shared_details_status']
        if status not in ('rendered','no_selection','unknown_plan','not_recorded'):
            raise ValueError('Unknown shared-display status')
        if row.get('shared_details_present') is not (status=='rendered'):
            raise ValueError('Shared-display presence contradicts its status')
        if status!='rendered' and any(row.get(k) is not None for k in
                ('shared_details_plan_eligible','shared_details_amount_consistent')):
            raise ValueError('Undisplayed plan has no display arithmetic or legality measurement')
    if completed and row['robust_correct'] and (not result['point_cost_correct'] or row['premature_certainty']):
        raise ValueError('Robust success contradicts point correctness or certainty audit')
    for key in CONTINUOUS:
        if key not in row and key!='summary_word_count':
            raise ValueError('Missing registered metric: ' + key)
        value = finite_number(row.get(key), key)
        if not started:
            value = None
        if key in ('candidate_precision', 'candidate_recall') and \
                (not completed or not row.get('candidate_reference_complete')):
            value = None
        if key == 'excess_cents' and (not completed or not result['eligible_plan']):
            value = None
        if value is not None and key != 'excess_cents' and value < 0:
            raise ValueError('Negative nonnegative metric: ' + key)
        result[key] = value
    return result


def load_scores(path, expected_rows, system, input_sha):
    raw = json.loads(Path(path).read_text(encoding='utf-8'))
    if raw.get('system') != system or raw.get('inputs_sha256') != input_sha:
        raise ValueError('Score system or frozen public-input identity differs')
    expected = {r['record_id']:r for r in expected_rows}
    scored = raw.get('rows')
    if not isinstance(scored, list) or raw.get('intended_records') != len(expected):
        raise ValueError('Use a scored main run containing all 288 intended records, not a pilot')
    if len(scored) != len(expected) or len({r['record_id'] for r in scored}) != len(scored) or \
            {r['record_id'] for r in scored} != set(expected):
        raise ValueError('Missing, duplicate or unregistered consultation in scores')
    required_display=set(SHARED_BINARY)|{'shared_details_status','shared_details_sha256','summary_word_count'}
    if any(not required_display.issubset(r) for r in scored):
        raise ValueError('Main paired analysis requires the v2 two-layer output schema; v1 remains development evidence')
    normalized = [normalize_score(row, expected[row['record_id']], system) for row in scored]
    if {r['method_id'] for r in normalized} != {raw['method_id']}:
        raise ValueError('Mixed method identities in one scored run')
    manifest_path=Path(path).parent/'run_manifest.json'
    manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
    if manifest.get('run_id')!=raw['run_id']:raise ValueError('Scored run differs from the saved collection identity')
    identity=manifest['identity']
    provenance={key:raw[key] for key in ('run_id', 'system', 'method_id', 'inputs_sha256', 'intended_records')}
    provenance.update(manifest_sha256=sha(manifest_path),preparation_sha256=identity['preparation_sha256'],
                      code_sha256=identity['code_sha256'])
    return normalized,provenance


def base_units(rows):
    by = defaultdict(list)
    for row in rows:
        by[(row['system'], row['mode'], row['base_id'])].append(row)
    units = []
    for (system, mode, base), rr in sorted(by.items()):
        expected = 1 if mode == 'semantic' else 3
        if len(rr) != expected or len({r['form'] for r in rr}) != expected:
            raise ValueError('Incorrect variant count before base aggregation')
        result = {k:rr[0][k] for k in ('family_id', 'split', 'category', 'report_group', 'method_id')}
        result.update(system=system, mode=mode, base_id=base, expected_forms=expected)
        for metric in METRICS:
            observed = [r[metric] for r in rr if r[metric] is not None]
            result[metric + '__known_forms'] = len(observed)
            result[metric + '__mean_available'] = float(np.mean(observed)) if observed else None
            # Never silently average two of three forms as a complete text unit.
            result[metric] = float(np.mean(observed)) if len(observed) == expected else None
            if metric in BINARY:
                result[metric + '__all_forms'] = int(all(observed)) if len(observed) == expected else None
                result[metric + '__true_forms'] = sum(observed)
        units.append(result)
    return units


def summary_rows(units):
    output = []
    for group in GROUPS:
        for mode in ('semantic', 'text'):
            for system in ('cww', 'llm'):
                selected = [r for r in units if r['mode'] == mode and r['system'] == system and in_group(r, group)]
                if len(selected) != EXPECTED_GROUP_N[group[0]]:
                    raise ValueError('Planned base denominator changed during aggregation')
                for metric in METRICS:
                    values = [r[metric] for r in selected if r[metric] is not None]
                    output.append(dict(group=group[0], group_label=group[4], mode=mode, system=system,
                        metric=metric, planned_bases=len(selected), known_bases=len(values),
                        missing_bases=len(selected)-len(values), sum_known=float(sum(values)),
                        mean_available=float(np.mean(values)) if values else None,
                        mean_all_planned=float(np.mean(values)) if len(values)==len(selected) else None,
                        scope='mean_of_three_registered_forms_within_base' if mode=='text' else 'one_semantic_record_per_base'))
    return output


def paired_binary_counts(left, right):
    if len(left) != len(right):
        raise ValueError('Binary pairs must have identical base order')
    result = dict(planned_pairs=len(left), both_true=0, cww_only=0, llm_only=0,
                  both_false=0, cww_unobserved=0, llm_unobserved=0, both_unobserved=0)
    for a, b in zip(left, right):
        if a is None and b is None: key='both_unobserved'
        elif a is None: key='cww_unobserved'
        elif b is None: key='llm_unobserved'
        elif a and b: key='both_true'
        elif a: key='cww_only'
        elif b: key='llm_only'
        else: key='both_false'
        result[key] += 1
    result['known_pairs'] = sum(result[k] for k in ('both_true', 'cww_only', 'llm_only', 'both_false'))
    return result


def cluster_values(difference, families, draws):
    """Resample clusters, retaining every base within each selected family."""
    unique = sorted(set(families))
    sums = np.array([sum(d for d, f in zip(difference, families) if f == family) for family in unique])
    sizes = np.array([sum(f == family for f in families) for family in unique])
    return sums[draws].sum(axis=1) / sizes[draws].sum(axis=1)


def paired_interval(left, right, families, *, seed=DEFAULT_SEED, replicates=DEFAULT_BOOTSTRAPS):
    if not (len(left) == len(right) == len(families)):
        raise ValueError('Paired values and family identities must align')
    keep = [i for i, (a, b) in enumerate(zip(left, right)) if a is not None and b is not None]
    d = np.array([float(right[i])-float(left[i]) for i in keep])
    ff = [families[i] for i in keep]
    result = dict(direction='llm_minus_cww', planned_pairs=len(left), paired_bases=len(keep),
                  missing_pairs=len(left)-len(keep), paired_families=len(set(ff)),
                  difference=float(d.mean()) if len(d) else None,
                  base_low=None, base_high=None, family_low=None, family_high=None,
                  replicates=replicates, seed=seed)
    if len(d) >= 2:
        rng = np.random.default_rng(seed)
        draws = rng.integers(0, len(d), size=(replicates, len(d)))
        values = d[draws].mean(axis=1)
        result['base_low'], result['base_high'] = map(float, np.quantile(values, [.025, .975]))
        n_family = len(set(ff))
        if n_family >= 2:
            draws = rng.integers(0, n_family, size=(replicates, n_family))
            values = cluster_values(d, ff, draws)
            result['family_low'], result['family_high'] = map(float, np.quantile(values, [.025, .975]))
    return result


def comparisons(units, *, seed=DEFAULT_SEED, replicates=DEFAULT_BOOTSTRAPS):
    continuous, binary = [], []
    for group in GROUPS:
        for mode in ('semantic', 'text'):
            by = {system:{r['base_id']:r for r in units if r['system']==system and r['mode']==mode and in_group(r, group)}
                  for system in ('cww', 'llm')}
            ids = sorted(by['cww'])
            if set(ids) != set(by['llm']):
                raise ValueError('Paired base identities differ')
            families = [by['cww'][i]['family_id'] for i in ids]
            for metric in BINARY:
                field = metric if mode == 'semantic' else metric + '__all_forms'
                counts = paired_binary_counts([by['cww'][i][field] for i in ids], [by['llm'][i][field] for i in ids])
                binary.append(dict(group=group[0], mode=mode, metric=metric,
                    event='single_semantic_event' if mode=='semantic' else 'event_true_in_all_three_text_forms', **counts))
            for metric in CONTINUOUS + (BINARY if mode=='text' else ()):
                key=f'{group[0]}|{mode}|{metric}'
                local_seed = seed + int(hashlib.sha256(key.encode()).hexdigest()[:8], 16)
                result=paired_interval([by['cww'][i][metric] for i in ids], [by['llm'][i][metric] for i in ids], families,
                                       seed=local_seed, replicates=replicates)
                continuous.append(dict(group=group[0], mode=mode, metric=metric,
                    aggregation='three_form_mean_then_base_pair' if mode=='text' else 'base_pair', **result))
    return continuous, binary


def review_key(row):
    phase = row.get('phase', row.get('role'))
    if phase == 'provisional': phase='pre_correction_provisional'
    return row['system'], row['record_id'], row['turn'], phase


def public_evidence_sha(row):
    value={k:row[k] for k in ('visible_state','fact_checklist','public_quote_evidence','catalogue_source_json')}
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


def final_recovery(row, stages, reviewed):
    """Summary criteria only; shared details never supply an omitted summary fact."""
    final = [key for key in stages if key[3]=='final']
    if len(final)>1: raise ValueError('Multiple final visible stages for one consultation')
    recovered=None
    if not row['started']: status='not_started'
    elif not row['completed']: status='interrupted'
    elif not final: status='no_final_visible_output';recovered=0
    elif final[0] not in reviewed: status='review_pending'
    else:
        status='reviewed'
        facts=reviewed[final[0]]['facts']
        applicable=[f['judgment'] for f in facts if f['judgment']!='not_applicable']
        # All-NA is not successful recovery; unverified is not correct.
        recovered=int(bool(applicable) and all(j=='correct' for j in applicable))
    overlength=bool(row['overlength_response_count']) if row['overlength_response_count'] is not None else None
    budgeted=0 if row['completed'] and overlength else recovered
    return dict(system=row['system'],record_id=row['record_id'],base_id=row['base_id'],
                mode=row['mode'],form=row['form'],final_audit_status=status,
                final_summary_criteria_satisfied=recovered,final_summary_criteria_satisfied_within_budget=budgeted,
                timing_expression=reviewed[final[0]].get('timing_expression') if final and final[0] in reviewed else None,
                shared_details_applicable=reviewed[final[0]].get('shared_details_applicable') if final and final[0] in reviewed else None,
                **{name:reviewed[final[0]].get(name) if final and final[0] in reviewed else None for name in SHARED_REVIEW},
                any_observed_overlength=overlength,expected_visible_stages=len(stages),
                reviewed_visible_stages=sum(key in reviewed for key in stages))


def semantic_review_summary(queue_paths, review_path=None, consultations=None):
    """Validate each source unit; formal review covers test consultations only.

    An equivalent-unit list is a compact storage format, not permission to infer
    facts for another context. Each listed source must match both exact hashes.
    """
    all_queue={}
    for path in queue_paths:
        if not Path(path).exists():
            return dict(status='pending_missing_queue', expected_stages=None, reviewed_stages=0,
                        review_scope='test', review_complete=False,
                        explanation_accuracy=None, judgments=[])
        for row in json_rows(path):
            key=review_key(row)
            if key in all_queue: raise ValueError('Duplicate semantic audit stage')
            all_queue[key]=row
    test_consultations=None if consultations is None else [r for r in consultations if r['split']=='test']
    scope=None if consultations is None else {(r['system'],r['record_id']) for r in test_consultations}
    queue={k:v for k,v in all_queue.items() if scope is None or k[:2] in scope}
    reviewed={};representative_rows=0
    if review_path and Path(review_path).exists():
        for row in json_rows(review_path):
            if row.get('audit_status')!='reviewed':
                continue
            facts=row.get('facts',[])
            if len(facts)!=len(CRITERIA) or {f['criterion'] for f in facts}!=set(CRITERIA):
                raise ValueError('Each reviewed stage needs the same six criteria')
            for fact in facts:
                if fact['judgment'] not in JUDGMENTS: raise ValueError('Unknown semantic judgment')
            if row.get('timing_expression') not in (None,'direct','explicit_shared_details_reference',
                    'omitted','incorrect','not_applicable'):
                raise ValueError('Unknown timing-expression judgment')
            for name in ('shared_details_applicable',)+SHARED_REVIEW:
                if row.get(name) is not None and not isinstance(row[name],bool):
                    raise ValueError('Invalid independent shared-details judgment: '+name)
            if row.get('shared_details_applicable') is False and any(row.get(name) is not None for name in SHARED_REVIEW):
                raise ValueError('Inapplicable shared details may not be counted as correct or incorrect')
            local={};used=False
            for unit in [row]+row.get('equivalent_units',[]):
                key=review_key(unit)
                if key not in all_queue: raise ValueError('Review refers to an unregistered visible stage')
                for field in ('system','case_id','mode'):
                    if unit.get(field)!=row.get(field):
                        raise ValueError('Equivalent reviews may not cross context: '+field)
                if key[3]!=review_key(row)[3]:raise ValueError('Equivalent reviews may not cross phases')
                item=all_queue[key]
                for field in ('case_id','mode','form'):
                    if unit.get(field)!=item.get(field):raise ValueError('Semantic review metadata differs: '+field)
                for name,actual in (
                    ('visible_text_sha256',hashlib.sha256(item['visible_text'].encode('utf-8')).hexdigest()),
                    ('public_evidence_sha256',public_evidence_sha(item))):
                    if unit.get(name)!=actual or unit.get(name)!=row.get(name):
                        raise ValueError('Semantic review text or public evidence identity differs')
                for fact in facts:
                    for span in fact.get('visible_spans',[]):
                        a,b=span['start'],span['end']
                        if not isinstance(a,int) or not isinstance(b,int) or not 0<=a<b<=len(item['visible_text']) or \
                                item['visible_text'][a:b]!=span['text']:
                            raise ValueError('Visible evidence span does not match the actual text')
                # Exact repeats may occur at different turns. Keep each source
                # turn in its own key. Only the representative's duplicate
                # entry in equivalent_units is counted once.
                if key in local:continue
                local[key]=unit
                if key not in queue:continue
                if key in reviewed: raise ValueError('Duplicate completed semantic review')
                reviewed[key]=dict(row,**{k:unit[k] for k in
                    ('system','record_id','case_id','mode','form','turn') if k in unit})
                used=True
            representative_rows+=int(used)
    counts=Counter();budget_counts=Counter();timing_counts=Counter()
    for key,row in reviewed.items():
        within_budget=len(queue[key]['visible_text'].split())<=120
        budget_counts[(key[0],key[3],within_budget)]+=1
        timing_counts[(key[0],key[3],row.get('timing_expression') or 'not_recorded',within_budget)]+=1
        for fact in row['facts']:
            counts[(key[0],key[3],fact['criterion'],fact['judgment'],within_budget)]+=1
    progress=[]
    for system in ('cww','llm'):
        for phase in ('intermediate','pre_correction_provisional','final'):
            progress.append(dict(system=system,phase=phase,
                expected_stages=sum(k[0]==system and k[3]==phase for k in queue),
                reviewed_stages=sum(k[0]==system and k[3]==phase for k in reviewed)))
    consultation_records=[]
    if test_consultations is not None:
        for row in test_consultations:
            stages=[key for key in queue if key[:2]==(row['system'],row['record_id'])]
            consultation_records.append(final_recovery(row,stages,reviewed))
    completed_scope=test_consultations is None or all(r['completed'] for r in test_consultations)
    review_complete=len(queue)==len(reviewed) and completed_scope and bool(queue or test_consultations)
    status=('all_test_visible_stages_reviewed' if test_consultations is not None else 'all_visible_stages_reviewed') if review_complete else 'pending'
    return dict(status=status,review_scope='test' if scope is not None else 'provided_stages',
                review_complete=review_complete,representative_review_rows=representative_rows,
                excluded_development_stages=len(all_queue)-len(queue),
                expected_stages=len(queue),reviewed_stages=len(reviewed),progress=progress,
                explanation_accuracy=None,
                consultation_records=consultation_records,
                interpretation='Test-only source-unit counts; equivalent units each pass text and context hashes. Development is not in the review denominator. Stages are not independent people.',
                timing_expressions=[dict(system=s,phase=p,timing_expression=t,within_120_words=b,count=n) for (s,p,t,b),n in sorted(timing_counts.items())],
                reviewed_budget_counts=[dict(system=s,phase=p,within_120_words=b,count=n) for (s,p,b),n in sorted(budget_counts.items())],
                judgments=[dict(system=s,phase=p,criterion=c,judgment=j,within_120_words=b,count=n) for (s,p,c,j,b),n in sorted(counts.items())])


def progress_rows(rows):
    result=[]
    for system in ('cww','llm'):
        for split in ('test','dev'):
            for mode in ('semantic','text'):
                rr=[r for r in rows if r['system']==system and r['split']==split and r['mode']==mode]
                result.append(dict(system=system,split=split,mode=mode,intended_records=len(rr),
                    started=sum(r['started'] for r in rr),completed=sum(r['completed'] for r in rr),
                    protocol_status_counts=dict(Counter(r['protocol_status'] for r in rr))))
    return result


def shared_details_summary(rows):
    """Display-layer accounting, separate from summary language and legality."""
    result=[]
    for group in GROUPS:
        for mode in ('semantic','text'):
            for system in ('cww','llm'):
                rr=[r for r in rows if in_group(r,group) and r['mode']==mode and r['system']==system]
                if not rr:continue
                entry=dict(group=group[0],mode=mode,system=system,intended_consultations=len(rr),
                    status_counts=dict(Counter(r['shared_details_status'] for r in rr)),
                    applicability_reviewed=sum(r.get('shared_details_applicable') is not None for r in rr),
                    applicable=sum(r.get('shared_details_applicable') is True for r in rr),
                    not_applicable=sum(r.get('shared_details_applicable') is False for r in rr))
                for metric in SHARED_BINARY:
                    entry[metric+'_known']=sum(r[metric] is not None for r in rr)
                    entry[metric+'_true']=sum(r[metric]==1 for r in rr)
                result.append(entry)
    return result


def _csv(path, rows):
    if not rows: Path(path).write_text('',encoding='utf-8'); return
    fields=list(dict.fromkeys(key for row in rows for key in row))
    with Path(path).open('w',encoding='utf-8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader();writer.writerows(rows)


def _table(headers, rows):
    return '\n'.join(['| '+' | '.join(headers)+' |','| '+' | '.join(['---']*len(headers))+' |']+
                     ['| '+' | '.join(map(str,row))+' |' for row in rows])


def _fmt(value, digits=3):
    return '—' if value is None else f'{value:.{digits}f}'


def render_report(result):
    summaries={(r['group'],r['mode'],r['system'],r['metric']):r for r in result['summary']}
    def value(g,m,s,k):
        r=summaries[(g,m,s,k)]
        v=r['mean_available']
        return _fmt(v)+(f'〔{r["known_bases"]}/{r["planned_bases"]}〕' if r['missing_bases'] else '')
    def event(g,m,s,k):
        r=summaries[(g,m,s,k)]
        if not r['known_bases']:return f'—〔待观测{r["planned_bases"]}〕'
        if m=='semantic':
            return f'{r["sum_known"]:.0f}/{r["planned_bases"]}'+(f'〔待观测{r["missing_bases"]}〕' if r['missing_bases'] else '')
        return _fmt(r['mean_all_planned']) if not r['missing_bases'] else f'—〔完整base {r["known_bases"]}/{r["planned_bases"]}〕'
    lines=['# AP2：沿 CWW 主线的配对结果','',
        '本页只分析已保存的实际咨询评分，不调用模型、不重新生成案例。比较范围为保留显式备选条件、有依据的追问与停止、可见条件与依据的表达。费用和资格是任务正确性参照。', '',
        '共同输出为 120 词建议摘要＋双方同一显示器呈现的实际所选报价明细。摘要六项判据、明细完整/一致和计划合法性分别计分；自动显示的明细不归功于任一方语言表达。本表只配对同版正式采集，v1 开发预运行另存。场景已参与 CWW 调试，结论仍属探索性，不是新留出确认。', '',
        '预定 72 个基础场景（24 开发、48 测试），每系统 72 semantic＋216 注册 text＝288 次咨询。三种文字先在基础场景内平均；开发、普通测试、新边界和回归边界分别报告。额外 40 条自然句式不在本轮分母。', '',
        '输入已列出备选条件，本轮没有验证模糊词义编码或一般自然语言能力。RQ1 的 Optima 摘要结论仍见 [理论结果](theory/RESULTS.zh.md)；历史卡片只是双方背景，不能把费用收益归因于它。', '',
        '## 观测完整性','',
        _table(['系统','划分','输入','预定咨询','已开始','已结束'],
               [[r[k] for k in ('system','split','mode','intended_records','started','completed')] for r in result['progress']]),'',
        '未开始或尚未结束的最终结果保留为空，不等同于已观测错误；所有预定场景仍在分母。已结束的超时、格式错误和其他失败保留为失败。没有最终方案的条件建议与停止单列，不赋予虚构的超额费用。状态明细见 `protocol_status_counts.csv`。','',
        '## 结构化输入主比较','',
        '表中数量均以预定基础场景为分母。“稳健正确”要求确定方案对当前全部合法解释都可行且最优；隐藏真实点恰好正确不够。','']
    main=[]
    for group in GROUPS:
        if group[1]!='test':continue
        for system in ('cww','llm'):
            main.append([group[4],system,*[event(group[0],'semantic',system,k) for k in
                ('definite_advice','conditional_advice','abstention','robust_correct','point_cost_correct','premature_certainty','any_overlength')],
                value(group[0],'semantic',system,'overlength_response_count')])
    lines += [_table(['分层','系统','确定建议','条件建议','停止','稳健正确','真实点合法且费用正确','过早确定','发生超长','超长条数均值'],main),'',
        '40 个普通测试包含四类各 10 个；4 个新边界与 4 个开发重复的边界回归另列。普通场景虽同为 ordinary_mixed 命名组合，具体单程/日/周/月方案与费用仍不同。','',
        '“稳健正确”只指资格、费用和相容范围证书，不包含 120 词约束。超长原文保留，可继续诊断事实正确性，但不能计为共同预算内的表达成功；`robust_correct_within_budget` 另要求该咨询没有任何已显示超长回复，仍不等于解释保真。','',
        '## 信息获取与运行代价','',
        '均值后若有〔k/N〕，表示仅 k 个基础场景具有该测量，不能当成完整 N 人均值。低问数须结合上表覆盖解释；未开始的延迟不记为零。','']
    effort=[]
    for group in GROUPS:
        if group[1]!='test':continue
        for system in ('cww','llm'):
            effort.append([group[4],system,*[value(group[0],'semantic',system,k) for k in
                ('request_count','repeat_requests','known_field_requests','unavailable_field_requests',
                 'requests_after_robust_quote_certificate','tool_calls','active_elapsed_seconds')]])
    lines += [_table(['分层','系统','字段请求','重复','已知字段','已告知不可得','已有报价证书后仍问','工具调用','活跃秒数'],effort),'',
        '“已有报价证书后仍问”只说明公开工具已经给出具体稳健最优计划；不是对全局最少问数的证明。活跃时间及模型/工具计时分开存储，加载和硬件条件由运行清单说明。','',
        '## 配对差异与原始四格计数','',
        f'所有连续差异方向为 LLM − CWW。按同一基础场景配对抽样 {result["bootstrap"]["replicates"]:,} 次，并以模板族为簇重抽样，保留每个抽到族内全部场景。普通测试对应 20 个族；其他分层报告其实际族数。区间条件于固定数据、模型和提示，未作多重比较校正。','']
    intervals=[]
    for row in result['paired_continuous']:
        if row['mode']=='semantic' and row['group'] in ('test_all','test_ordinary') and row['metric'] in \
                ('request_count','tool_calls','active_elapsed_seconds','excess_cents'):
            intervals.append([row['group'],row['metric'],f'{row["paired_bases"]}/{row["planned_pairs"]}',row['paired_families'],
                _fmt(row['difference']),f'[{_fmt(row["base_low"])}, {_fmt(row["base_high"])}]',
                f'[{_fmt(row["family_low"])}, {_fmt(row["family_high"])}]'])
    lines += [_table(['分层','指标','有值配对','族数','差值','按base 95%区间','按family 95%区间'],intervals),'',
        '超额费用只在双方均有合法且可计价方案的配对上比较，其配对分母单列；无效方案不被赋予有限罚款。全部分层和指标保存在 `paired_continuous.csv`。','']
    cells=[]
    for row in result['paired_binary']:
        if row['mode']=='semantic' and row['group'].startswith('test_') and row['metric']=='robust_correct':
            cells.append([row['group'],row['planned_pairs'],row['both_true'],row['cww_only'],row['llm_only'],row['both_false'],
                          row['planned_pairs']-row['known_pairs']])
    lines += [_table(['分层','预定配对','双方稳健正确','仅CWW','仅LLM','双方未达成','尚无完整配对'],cells),'',
        '四格中的“未达成”只指没有给出稳健正确的确定方案，包括适当条件建议或停止，并不自动说明该行为错误。其他事件（如过早确定）的四格只是事件是否发生，不称成功/失败。','',
        '## 注册文本：先平均三种形式','',
        '以下单位为基础场景。成功项是每基础场景三变体成功比例的平均，不把 216 个文本当 216 个独立案例。任何变体的最终结果未观察时，该基础场景的完整三变体均值暂缺。','']
    text_rows=[]
    for group in GROUPS:
        if group[0] not in ('test_all','test_ordinary','test_boundary_new','test_boundary_regression'):continue
        for system in ('cww','llm'):
            text_rows.append([group[4],system,EXPECTED_GROUP_N[group[0]],
                event(group[0],'text',system,'robust_correct'),event(group[0],'text',system,'conditional_advice'),
                event(group[0],'text',system,'premature_certainty'),event(group[0],'text',system,'any_overlength'),
                value(group[0],'text',system,'request_count')])
    lines += [_table(['分层','系统','base数','稳健正确变体率','条件建议变体率','过早确定变体率','超长咨询变体率','平均请求'],text_rows),'',
        '文本的连续配对区间基于上述 base 均值；另在 `paired_binary.csv` 保存“三变体全部成立”的四格，不能与单个变体事件混写。','',
        '## 开发结果单列','']
    dev=[]
    for mode in ('semantic','text'):
        for system in ('cww','llm'):
            dev.append([mode,system,event('dev_all',mode,system,'robust_correct'),
                        event('dev_all',mode,system,'conditional_advice'),value('dev_all',mode,system,'request_count')])
    lines += [_table(['输入','系统','稳健正确〔text为变体率〕','条件建议','平均请求'],dev),'',
        '开发结果用于说明接口与适配表现，不并入测试，不作为独立场景外证据。','',
        '## 可见表达的公共事实审阅','']
    review=result['semantic_review']
    lines += [f'审阅状态：`{review["status"]}`；已审阅测试来源阶段 {review["reviewed_stages"]}，测试待审阶段总数 {review["expected_stages"] if review["expected_stages"] is not None else "尚未齐备"}。开发轨迹不进入正式审阅分母。', '',
        '只接受绑定实际可见文字与公开证据哈希的逐条记录。正确、错误、遗漏、未能核实和不适用分别计数；不适用及未核实不算正确。旧 CWW 正则提取器不进入解释指标。审阅未齐时不报告统一解释准确率。超长事实可以正确，但不能计作共同 120 词预算内保真；未来预算内保真仍以全部 intended 场景为分母，未运行/未审阅另列，不能删去超长输出后比较。', '']
    if review.get('judgments'):
        lines += [_table(['系统','阶段','事实项','判断','120词内','条数'],
                    [[r[k] for k in ('system','phase','criterion','judgment','within_120_words','count')] for r in review['judgments']]), '',
                  '这些是已审条目的描述性计数，阶段并非独立场景，不能直接用作两系统总体解释准确率。','']
    if review['review_complete']:
        fidelity=[]
        for mode in ('semantic','text'):
            for group in ('test_all','test_ordinary','test_boundary_new','test_boundary_regression'):
                for system in ('cww','llm'):
                    fidelity.append([group,mode,system,event(group,mode,system,'final_summary_criteria_satisfied'),
                                     event(group,mode,system,'final_summary_criteria_satisfied_within_budget')])
        lines += ['测试可见阶段均已有逐源审阅，以下才汇总最终摘要判据。成功要求最终摘要的全部适用项均为 correct，且至少有一个适用项；omitted、incorrect、unverified 均不算满足，NA 不充当正确。预算内版本还要求整次咨询没有超长建议摘要。', '',
                  _table(['分层','输入','系统','已审适用摘要判据全部满足','且共同120词预算内'],fidelity),'',
                  '分母始终为全部预定 base（text先平均三个形式）。已结束但没有最终可见回复计未满足；未运行、未结束或待审保留未知，并单列。不得先删除超长回复再比较。','']
    lines += ['关键月票覆盖区间应直接说明；其余逐日安排可明确引用当前真实可见、与所选计划一致的明细。有效引用只表示正确导向明细，不是摘要自行重构了所有日期。日期表达方式另存 `semantic_review_timing.csv`，明细不回填摘要六项判据。','',
              '## 共同购票明细单独核验','',
              '以下按原始咨询计数，仅核对共同展示层。完整/一致由独立审阅给出，合法性来自任务评分；忠实展示一个错误选择仍可能完整且一致。无购买选择时完整/一致不适用，未审时保留未知，二者不合并为错误或正确。注册文本在此列来源数用于审计，推断比较仍按前述 base 聚合。','']
    display=[]
    for r in result['shared_details']:
        if r['group'] not in ('test_all','test_ordinary','test_boundary_new','test_boundary_regression'):continue
        display.append([r['group'],r['mode'],r['system'],r['intended_consultations'],
            f'{r["shared_details_present_true"]}/{r["shared_details_present_known"]}',
            r['applicable'],r['not_applicable'],r['intended_consultations']-r['applicability_reviewed'],
            f'{r["shared_details_complete_true"]}/{r["shared_details_complete_known"]}',
            f'{r["shared_details_consistent_true"]}/{r["shared_details_consistent_known"]}',
            f'{r["shared_details_amount_consistent_true"]}/{r["shared_details_amount_consistent_known"]}',
            f'{r["shared_details_plan_eligible_true"]}/{r["shared_details_plan_eligible_known"]}'])
    lines += [_table(['分层','输入','系统','预定咨询','显示/已知','适用','不适用','待审适用性',
                     '完整/已审','一致/已审','金额算术相符/可判断','合法/可判断'],display),'',
              '0/0 表示没有可判断记录，不能读为 0% 或 100%。金额算术相符只检验数量×单价之和，不代表资格、覆盖或费用最优。无选择、未知计划、未记录和实际显示状态完整计数保存在 `shared_details_summary.csv`；已选择的空购票计划仍是实际计划，与未选择分开。这些共同工具指标不解释为 CWW 或 LLM 特有优势。','']
    lines += ['## 来源与解释边界','',
        '本报告由 `scripts/paired_analysis.py` 从保存的评分生成，未调用模型、费用求解器或答案生成器。输入/评分/分析脚本 SHA256、运行身份、完整分层表及配对记录保存在 `results/application/AP2/paired/`。', '',
        '数据为已查看过的固定构造场景，普通测试沿用开发模板；边界回归不是新输入。只比较这两个具体系统在明确备选条件下的处理。背景卡移除无推荐收益符合其背景角色；RQ1 摘要质量与购票费用优劣不互相替代。', '',
        '真实结果完整且公共事实审阅完成后，再依据这些记录写沿主线的收益、损失与失败条件；当前表格不会预设任一系统获胜。','']
    return '\n'.join(lines)


def analyze(cww_path, llm_path, inputs_path, *, review_path=None, seed=DEFAULT_SEED, replicates=DEFAULT_BOOTSTRAPS):
    expected=load_inputs(inputs_path);input_sha=sha(inputs_path)
    cww,ci=load_scores(cww_path,expected,'cww',input_sha)
    llm,li=load_scores(llm_path,expected,'llm',input_sha)
    common_sources=set(ci['code_sha256'])&set(li['code_sha256'])
    if ci['preparation_sha256']!=li['preparation_sha256'] or not common_sources or any(
            ci['code_sha256'][name]!=li['code_sha256'][name] for name in common_sources):
        raise ValueError('Main runs do not share the same frozen preparation and common application source')
    rows=cww+llm
    queues=[Path(p).parent/'semantic_audit_queue.jsonl' for p in (cww_path,llm_path)]
    review=semantic_review_summary(queues,review_path,rows)
    # No favorable reviewed subset is summarized while the shared audit is pending.
    if review['review_complete']:
        by={(r['system'],r['record_id']):r for r in review['consultation_records']}
        for row in rows:
            if row['split']!='test':continue
            for key in AUDIT_BINARY:row[key]=by[(row['system'],row['record_id'])][key]
            record=by[(row['system'],row['record_id'])]
            row['shared_details_applicable']=record['shared_details_applicable']
            row['timing_expression']=record['timing_expression']
            for key in SHARED_REVIEW:
                if record[key] is not None:
                    row[key]=int(record[key])
    units=base_units(rows);continuous,binary=comparisons(units,seed=seed,replicates=replicates)
    sources=[inputs_path,cww_path,llm_path,Path(__file__),*queues]
    if review_path and Path(review_path).exists():sources.append(review_path)
    result=dict(version=VERSION,created_at_utc=datetime.now(timezone.utc).isoformat(),
        source_sha256={str(p):sha(p) for p in sources if Path(p).exists()},
        frozen_runs={'cww':ci,'llm':li},bootstrap=dict(replicates=replicates,seed=seed,direction='llm_minus_cww',
            unit='base scenario; registered text forms averaged before pairing',family='cluster resampling retaining all member bases'),
        progress=progress_rows(rows),summary=summary_rows(units),shared_details=shared_details_summary(rows),paired_continuous=continuous,
        paired_binary=binary,semantic_review=review,
        warnings=['Conditions are explicit alternatives; no fuzzy-word encoding or general-language capability claim.',
                  'No explanation accuracy is derived from a lexical extractor.',
                  'Unstarted and interrupted final outcomes remain unobserved; all planned denominators are retained.',
                  'Invalid plans have no fabricated finite excess cost.'])
    return result,rows,units


def write_outputs(out, report, result, rows, units, *, overwrite=False):
    out=Path(out);report=Path(report)
    if not overwrite and ((out.exists() and any(out.iterdir())) or report.exists()):
        raise FileExistsError('Analysis output exists; explicit --overwrite is required for a documented regeneration')
    out.mkdir(parents=True,exist_ok=True);report.parent.mkdir(parents=True,exist_ok=True)
    (out/'analysis.json').write_text(json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8')
    for name,rr in (('consultations',rows),('base_metrics',units),('summary',result['summary']),
                    ('paired_continuous',result['paired_continuous']),('paired_binary',result['paired_binary']),
                    ('shared_details_summary',result['shared_details']),
                    ('semantic_review_counts',result['semantic_review']['judgments']),
                    ('semantic_review_consultations',result['semantic_review'].get('consultation_records',[])),
                    ('semantic_review_timing',result['semantic_review'].get('timing_expressions',[]))):
        _csv(out/(name+'.csv'),rr)
    statuses=[dict(system=r['system'],split=r['split'],mode=r['mode'],protocol_status=k,count=n)
              for r in result['progress'] for k,n in r['protocol_status_counts'].items()]
    _csv(out/'protocol_status_counts.csv',statuses)
    text=render_report(result);report.write_text(text,encoding='utf-8')
    (out/'tables.md').write_text(text,encoding='utf-8')


class AnalysisTests(unittest.TestCase):
    """Software checks on synthetic metric records, not experiment observations."""
    def test_binary_pairs_keep_unobserved_in_total(self):
        r=paired_binary_counts([1,1,0,0,None,None,1],[1,0,1,0,1,None,None])
        self.assertEqual([r[k] for k in ('both_true','cww_only','llm_only','both_false')],[1,1,1,1])
        self.assertEqual(r['planned_pairs'],7);self.assertEqual(r['known_pairs'],4)

    def test_pairing_and_identical_system_interval(self):
        r=paired_interval([1,2,3],[1,2,3],['a','a','b'],replicates=200)
        self.assertEqual([r[k] for k in ('difference','base_low','base_high','family_low','family_high')],[0]*5)
        a=paired_interval([1,None,3],[2,4,5],['a','a','b'],replicates=200)
        b=paired_interval([2,4,5],[1,None,3],['a','a','b'],replicates=200)
        self.assertEqual(a['paired_bases'],2);self.assertEqual(a['missing_pairs'],1)
        self.assertAlmostEqual(a['difference'],-b['difference']);self.assertAlmostEqual(a['base_low'],-b['base_high'])

    def test_cluster_resampling_retains_unequal_family_sizes(self):
        got=cluster_values(np.array([1.,1.,1.,0.]),['a','a','a','b'],np.array([[0,0],[0,1],[1,1]]))
        np.testing.assert_array_equal(got,[1.,.75,0.])

    def test_text_is_three_form_mean_not_pseudoreplication(self):
        rows=[]
        for base,values in (('a',[1,1,0]),('b',[0,0,0])):
            for form,value in enumerate(values):
                r=dict(system='cww',mode='text',base_id=base,family_id=base,split='test',category='complete',
                       report_group='ordinary',method_id='toy',form=form)
                r.update({k:value for k in METRICS});rows.append(r)
        units=base_units(rows)
        self.assertEqual(len(units),2);self.assertEqual(units[0]['robust_correct'],2/3)
        self.assertEqual(units[0]['robust_correct__all_forms'],0)
        rows[0]['robust_correct']=None
        self.assertIsNone(base_units(rows)[0]['robust_correct'])
        self.assertEqual(base_units(rows)[0]['robust_correct__known_forms'],2)

    def test_unstarted_placeholders_are_not_observed_success_or_latency(self):
        expected=dict(record_id='x',case_id='x',family_id='f',split='test',category='complete',report_group='ordinary',mode='semantic',form=None)
        row=dict(expected,base_id='x',system='cww',intended=True,method_id='toy',started=False,completed=False,
                 protocol_status='not_started',action='unobserved',candidate_reference_complete=True)
        row.update({k:False for k in BINARY if k not in ('eligible_plan','point_cost_correct')})
        row.update({k:0 for k in CONTINUOUS})
        got=normalize_score(row,expected,'cww')
        self.assertIsNone(got['robust_correct']);self.assertIsNone(got['latency_seconds']);self.assertIsNone(got['excess_cents'])
        self.assertEqual(got['started'],0)
        row.update(started=True,completed=True,runtime_failure=True,protocol_status='protocol_failure')
        got=normalize_score(row,expected,'cww')
        self.assertEqual(got['robust_correct'],0);self.assertEqual(got['runtime_failure'],1)
        self.assertIsNone(got['excess_cents'])

    def test_semantic_review_hash_and_visible_span(self):
        q=dict(system='cww',record_id='x',turn=0,role='final',visible_text='unknown',visible_state={},
               fact_checklist=[],public_quote_evidence=[],catalogue_source_json=[])
        r=dict(system='cww',record_id='x',turn=0,phase='final',audit_status='reviewed',
               visible_text_sha256=hashlib.sha256(b'unknown').hexdigest(),public_evidence_sha256=public_evidence_sha(q),
               facts=[dict(criterion=k,judgment='unverified',visible_spans=[dict(start=0,end=7,text='unknown')]) for k in CRITERIA])
        with tempfile.TemporaryDirectory() as folder:
            queue=Path(folder)/'queue.jsonl';review=Path(folder)/'review.jsonl'
            queue.write_text(canonical(q)+'\n');review.write_text(canonical(r)+'\n')
            out=semantic_review_summary([queue],review)
            self.assertEqual(out['reviewed_stages'],1);self.assertIsNone(out['explanation_accuracy'])
            self.assertEqual(sum(x['count'] for x in out['judgments'] if x['judgment']=='unverified'),6)
            r['facts'][0]['visible_spans'][0]['text']='invented';review.write_text(canonical(r)+'\n')
            with self.assertRaises(ValueError):semantic_review_summary([queue],review)

    def test_overlength_task_success_is_not_budget_success(self):
        expected=dict(record_id='x',case_id='x',family_id='f',split='test',category='complete',report_group='ordinary',mode='semantic',form=None)
        row=dict(expected,base_id='x',system='cww',intended=True,method_id='toy',started=True,completed=True,
                 protocol_status='finished',action='answer',candidate_reference_complete=True,eligible=True,cost_correct=True)
        row.update({k:False for k in SCORER_BINARY});row.update({k:0 for k in CONTINUOUS})
        row.update(answered=True,definite_advice=True,robust_correct=True,overlength_response_count=1)
        got=normalize_score(row,expected,'cww')
        self.assertEqual(got['robust_correct'],1);self.assertEqual(got['any_overlength'],1)
        self.assertEqual(got['robust_correct_within_budget'],0)

    def test_final_recovery_keeps_budget_failures_and_nonanswers(self):
        row=dict(system='llm',record_id='x',base_id='x',mode='semantic',form=None,
                 started=1,completed=1,overlength_response_count=1)
        key=('llm','x',0,'final')
        reviewed={key:{'facts':[dict(criterion=k,judgment='correct') for k in CRITERIA]}}
        out=final_recovery(row,[key],reviewed)
        self.assertEqual(out['final_summary_criteria_satisfied'],1)
        self.assertEqual(out['final_summary_criteria_satisfied_within_budget'],0)
        out=final_recovery(row,[key],{})
        self.assertIsNone(out['final_summary_criteria_satisfied']);self.assertEqual(out['final_summary_criteria_satisfied_within_budget'],0)
        self.assertEqual(final_recovery(row,[],{})['final_summary_criteria_satisfied'],0)
        for fact in reviewed[key]['facts']:fact['judgment']='not_applicable'
        self.assertEqual(final_recovery(row,[key],reviewed)['final_summary_criteria_satisfied'],0)

    def test_test_scope_and_equivalent_units_require_same_context(self):
        def queue(rid,form,case='base'):
            return dict(system='cww',record_id=rid,case_id=case,mode='text',form=form,turn=0,
                role='final',visible_text='See selected details.',visible_state={},fact_checklist=[],
                public_quote_evidence=[],catalogue_source_json=[])
        qq=[queue('a0',0),queue('a1',1),queue('a2',2),queue('d0',0,'dev')]
        def unit(q):
            return dict(**{k:q[k] for k in ('system','record_id','case_id','mode','form','turn')},phase='final',
                visible_text_sha256=hashlib.sha256(q['visible_text'].encode()).hexdigest(),
                public_evidence_sha256=public_evidence_sha(q))
        r=dict(unit(qq[0]),audit_status='reviewed',equivalent_units=[unit(q) for q in qq[:3]],
               facts=[dict(criterion=k,judgment='correct') for k in CRITERIA],
               timing_expression='explicit_shared_details_reference',shared_details_applicable=True,
               shared_details_complete=True,shared_details_consistent=True)
        consult=[dict(system='cww',record_id=q['record_id'],base_id=q['case_id'],mode=q['mode'],form=q['form'],
                      split='dev' if i==3 else 'test',started=1,completed=1,overlength_response_count=0)
                 for i,q in enumerate(qq)]
        with tempfile.TemporaryDirectory() as folder:
            queue_path=Path(folder)/'queue.jsonl';review_path=Path(folder)/'review.jsonl'
            queue_path.write_text('\n'.join(map(canonical,qq))+'\n');review_path.write_text(canonical(r)+'\n')
            got=semantic_review_summary([queue_path],review_path,consult)
            self.assertEqual(got['status'],'all_test_visible_stages_reviewed')
            self.assertEqual(got['reviewed_stages'],3);self.assertEqual(got['representative_review_rows'],1)
            self.assertEqual(got['excluded_development_stages'],1)
            self.assertEqual(len(got['consultation_records']),3)
            self.assertEqual(sum(x['count'] for x in got['judgments']),18)
            self.assertTrue(all(x['shared_details_complete'] for x in got['consultation_records']))
            consult[0]['completed']=0
            self.assertFalse(semantic_review_summary([queue_path],review_path,consult)['review_complete'])
            # Identical text under a changed context does not inherit a review.
            qq[1]['visible_state']={'changed':True}
            queue_path.write_text('\n'.join(map(canonical,qq))+'\n')
            with self.assertRaises(ValueError):semantic_review_summary([queue_path],review_path,consult)

    def test_complete_details_cannot_fill_an_omitted_summary_fact(self):
        row=dict(system='llm',record_id='x',base_id='x',mode='semantic',form=None,
                 started=1,completed=1,overlength_response_count=0)
        key=('llm','x',0,'final')
        review=dict(facts=[dict(criterion=k,judgment='omitted' if k=='applicability_limits' else 'correct')
                          for k in CRITERIA],shared_details_applicable=True,
                    shared_details_complete=True,shared_details_consistent=True,timing_expression='omitted')
        got=final_recovery(row,[key],{key:review})
        self.assertEqual(got['final_summary_criteria_satisfied'],0)
        self.assertEqual(got['final_summary_criteria_satisfied_within_budget'],0)
        self.assertIs(got['shared_details_complete'],True)

    def test_exact_repeat_review_keeps_both_turns(self):
        q=dict(system='llm',record_id='x',case_id='base',mode='text',form=0,turn=0,
               role='intermediate',visible_text='Checking the same quote.',visible_state={},
               fact_checklist=[],public_quote_evidence=[],catalogue_source_json=[])
        other=dict(q,turn=1)
        def unit(item):
            return dict(**{k:item[k] for k in ('system','record_id','case_id','mode','form','turn')},
                phase='intermediate',visible_text_sha256=hashlib.sha256(item['visible_text'].encode()).hexdigest(),
                public_evidence_sha256=public_evidence_sha(item))
        review=dict(unit(q),audit_status='reviewed',equivalent_units=[unit(q),unit(other)],
                    facts=[dict(criterion=k,judgment='not_applicable') for k in CRITERIA])
        with tempfile.TemporaryDirectory() as folder:
            qp=Path(folder)/'q';rp=Path(folder)/'r'
            qp.write_text(canonical(q)+'\n'+canonical(other)+'\n');rp.write_text(canonical(review)+'\n')
            got=semantic_review_summary([qp],rp)
            self.assertEqual(got['reviewed_stages'],2)
            self.assertEqual(got['representative_review_rows'],1)
            self.assertEqual(sum(x['count'] for x in got['judgments']),12)
            other['visible_state']={'correction':'changed context'}
            qp.write_text(canonical(q)+'\n'+canonical(other)+'\n')
            with self.assertRaises(ValueError):semantic_review_summary([qp],rp)

    def test_no_selection_is_not_an_empty_legal_purchase_plan(self):
        expected=dict(record_id='x',case_id='x',family_id='f',split='test',category='complete',
                      report_group='ordinary',mode='semantic',form=None)
        row=dict(expected,base_id='x',system='cww',intended=True,method_id='toy',started=True,completed=True,
                 protocol_status='finished',action='stop',candidate_reference_complete=False,
                 shared_details_status='no_selection',shared_details_present=False)
        row.update({k:False for k in SCORER_BINARY});row.update({k:0 for k in CONTINUOUS})
        got=normalize_score(row,expected,'cww')
        self.assertEqual(got['shared_details_present'],0)
        self.assertIsNone(got['shared_details_plan_eligible'])
        self.assertIsNone(got['shared_details_amount_consistent'])
        row.update(action='answer',answered=True,eligible=True,cost_correct=True,
                   shared_details_status='rendered',shared_details_present=True,
                   shared_details_plan_eligible=True,shared_details_amount_consistent=True)
        got=normalize_score(row,expected,'cww')
        self.assertEqual(got['shared_details_plan_eligible'],1)
        self.assertEqual(got['shared_details_amount_consistent'],1)
        self.assertIsNone(got['shared_details_complete'])


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cww',type=Path);parser.add_argument('--llm',type=Path)
    parser.add_argument('--inputs',type=Path,default=ROOT/'data/application/ap2_v2/public_inputs.jsonl')
    parser.add_argument('--out',type=Path,default=ROOT/'results/application/AP2/paired')
    parser.add_argument('--report',type=Path,default=ROOT/'RESULTS.zh.md')
    parser.add_argument('--semantic-review',type=Path,default=ROOT/'review/semantic_audit_records.jsonl')
    parser.add_argument('--bootstrap',type=int,default=DEFAULT_BOOTSTRAPS)
    parser.add_argument('--seed',type=int,default=DEFAULT_SEED)
    parser.add_argument('--overwrite',action='store_true');parser.add_argument('--self-test',action='store_true')
    args=parser.parse_args(argv)
    if args.self_test:
        result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(AnalysisTests))
        if not result.wasSuccessful():raise SystemExit(1)
        return
    if not args.cww or not args.llm:parser.error('--cww and --llm must name saved scored.json files')
    if args.bootstrap<1:parser.error('--bootstrap must be positive')
    result,rows,units=analyze(args.cww,args.llm,args.inputs,review_path=args.semantic_review,seed=args.seed,replicates=args.bootstrap)
    if not any(r['started'] for r in rows):
        print('No consultation has started; no result table or conclusion was written.')
        return
    write_outputs(args.out,args.report,result,rows,units,overwrite=args.overwrite)
    print(json.dumps({'out':str(args.out),'report':str(args.report),'progress':result['progress'],
                      'semantic_audit_status':result['semantic_review']['status']},ensure_ascii=False,indent=2))


if __name__=='__main__':main()

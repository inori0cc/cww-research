"""Independent application checks; no network, generation, or method search."""
from copy import deepcopy
import csv
import hashlib
import json
from pathlib import Path
import platform
import re

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def test_incomplete_enumeration_does_not_display_unknown_cost_as_zero():
    """Regression for the real AP2-v1 boundary_08 turn-0 evidence failure."""
    from application.cww import CWWAdvisor
    from application.presentation import render_cww_summary
    from application.state import JourneyState
    public = json.loads((ROOT / 'data/application/public_cases.json').read_text())
    case = next(row for row in public if row['case_id'] == 'test_boundary_08')
    state = JourneyState(**case['visible_state'])
    advisor = CWWAdvisor()
    output = advisor.act(state)
    assert output['action'] == 'ask'
    assert output['assessment']['complete_enumeration'] is False
    assert not advisor.tool.calls
    # AP1 historical rendering stays immutable; the formal AP2 layer must fix it.
    text = render_cww_summary(output, state)
    assert 'CHF 0.00' not in text
    assert not re.search(r'minimum costs from CHF [\d.]+ to CHF [\d.]+', text)


def _public_presentation_fixture():
    from application.catalogue import load_catalogue
    from application.fare import QuoteTool
    from application.state import JourneyState
    public = json.loads((ROOT / 'data/application/public_cases.json').read_text())
    case = next(row for row in public if row['case_id'] == 'test_complete_01')
    state = JourneyState(**case['visible_state'])
    declared = {field: values[0] for field, values in state.options.items()}
    tool = QuoteTool()
    quoted = tool.quote(declared, {field: 'hypothetical' for field in declared})
    return state, tool.calls, quoted, load_catalogue()


def test_shared_details_preserve_a_nonoptimal_selected_quote_without_reading_files(monkeypatch):
    """The common display must not rescue either system's wrong choice."""
    from application.presentation import build_shared_details
    state, calls, quote, catalogue = _public_presentation_fixture()
    selected = max(quote['regimes'], key=lambda plan: plan['total_cents'])
    assert selected['total_cents'] > min(plan['total_cents'] for plan in quote['regimes'])
    before = deepcopy((state.to_dict(), calls, catalogue))
    def forbidden(*_args, **_kwargs):
        raise AssertionError('The shared display must use only the supplied public values')
    monkeypatch.setattr(Path, 'open', forbidden)
    monkeypatch.setattr(Path, 'read_text', forbidden)
    monkeypatch.setattr(Path, 'read_bytes', forbidden)
    rendered = build_shared_details(selected['plan_id'], calls, state, catalogue)
    assert rendered['status'] == 'rendered'
    assert rendered['selected_plan_id'] == selected['plan_id']
    assert rendered['data']['source_plan'] == selected
    assert rendered['data']['total_cents'] == selected['total_cents']
    assert 'cheapest' not in rendered['markdown'].lower()
    corrected = state.correct('calendar', 'dense_5_o2')
    stale = build_shared_details(selected['plan_id'], calls, corrected, catalogue)
    assumption = stale['data']['quote_assumptions'][0]['fields']['calendar']
    assert assumption['relation'] == 'incompatible'
    assert assumption['quote_provenance'] == 'hypothetical'
    assert stale['data']['source_plan'] == selected
    assert before == (state.to_dict(), calls, catalogue)


def test_shared_details_reject_conflicting_bodies_for_one_selected_quote_id():
    from application.presentation import build_shared_details
    state, calls, quote, catalogue = _public_presentation_fixture()
    selected = quote['regimes'][0]
    conflicting = deepcopy(calls[0])
    conflicting['result']['regimes'] = [deepcopy(selected)]
    conflicting['result']['regimes'][0]['total_cents'] += 1
    original = deepcopy(calls)
    with pytest.raises(ValueError, match='Conflicting public quote'):
        build_shared_details(selected['plan_id'], calls + [conflicting], state, catalogue)
    assert calls == original


def test_ap2_visible_details_are_bound_before_and_after_the_actual_correction(tmp_path):
    """Small replay regression; its saved artifacts are test outputs, not a study run."""
    from application.ap2_cww import _episode
    from application.ap2_score import _sequence_audit
    public = json.loads((ROOT / 'data/application/public_cases.json').read_text())
    sealed = json.loads((ROOT / 'data/application/sealed_cases.json').read_text())
    case = next(row for row in sealed if row['case_id'] == 'test_missing_corrected_02')
    visible = next(row for row in public if row['case_id'] == case['case_id'])
    record = dict(record_id='independent_correction:semantic:None', case_id=case['case_id'],
                  mode='semantic', form=None,
                  messages=[{'role': 'system', 'content': 'Independent replay test.'},
                            {'role': 'user', 'content': json.dumps({'visible_state': visible['visible_state']})}])
    events = _episode(record, case, [], {'question_budget': 6, 'quote_budget': 32}, run_dir=tmp_path)
    actions = [event for event in events if event['event'] == 'action_parsed']
    assert len(actions) == 2
    early, late = actions
    field = case['correction']['field']; changed = case['correction']['value']
    assert changed not in json.dumps(early['shared_details'])
    assert early['visible_state']['options'][field] == case['initial'][field]
    assert late['visible_state']['options'][field] == [changed]
    assert early['shared_details']['data']['total_cents'] == 2700
    assert late['shared_details']['data']['total_cents'] == 12960
    for event in actions:
        links = event['visible_advice_artifacts']
        for kind in ('json', 'markdown'):
            raw = (tmp_path / links[kind + '_file']).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == links[kind + '_sha256']
        saved = json.loads((tmp_path / links['json_file']).read_text())
        assert saved['summary_text'] == event['action']['text']
        assert saved['shared_details'] == event['shared_details']
    queue, _ = _sequence_audit(record, events, 'cww')
    assert [row['role'] for row in queue] == ['provisional', 'final']
    for row, event in zip(queue, actions):
        public_details = next(f['public_evidence']['actual_display'] for f in row['fact_checklist'] if f['fact_id'] == 'shared_details')
        assert public_details == event['shared_details'] == row['shared_details']
    assert len(queue[0]['public_quote_evidence']) == 1
    assert len(queue[1]['public_quote_evidence']) == 2


def test_natural_forms_preserve_every_public_option_and_uncertainty():
    path = ROOT / 'data/application/public_cases.json'
    public = {row['case_id']: row for row in json.loads(path.read_text())}
    selected = {key for key, row in public.items() if row['split'] == 'test' and row['category'] != 'boundary'}
    forms = json.loads((ROOT / 'data/application/ap2_natural_forms.json').read_text())
    assert len(forms) == len(selected) == 40
    assert {row['case_id'] for row in forms} == selected
    source_sha = hashlib.sha256(path.read_bytes()).hexdigest()
    for row in forms:
        source = public[row['case_id']]; state = source['visible_state']; options = state['options']; text = row['text']
        assert row['source_public_file_sha256'] == source_sha
        assert row['source_visible_state_sha256'] == _hash(state)
        assert state['questions'] == state['events'] == state['unavailable'] == []
        quoted = re.findall(r'`([^`]+)`', text)
        assert set(quoted) == set(options['calendar'] + options['timing'] + options['eligibility'])
        assert len(quoted) == sum(len(options[key]) for key in ('calendar', 'timing', 'eligibility'))
        if len(options['zones']) == 2:
            assert 'not yet confirmed' in text and 'only Frimobil zone 10 or both Frimobil zones 10 and 11' in text
        elif options['zones'] == ['10']:
            assert 'confined to Frimobil zone 10' in text
        else:
            assert options['zones'] == ['10+11'] and 'in both Frimobil zones 10 and 11' in text
        assert ('not yet narrowed down' in text) == (len(options['calendar']) > 1)
        assert ('pattern is still uncertain' in text) == (len(options['timing']) > 1)
        assert row['authorship']['kind'] == 'agent_authored' and row['authorship']['human_authored'] is False
        assert row['selection']['system_runs_used_to_choose_text'] == 0
        assert row['selection']['new_independent_scenario'] is False
        assert not any(v in text.lower() for v in ('optimal', 'cheapest', 'half fare', 'ga annual', 'correction', 'changed my mind', 'buy '))


def test_legacy_freeze_and_boundary_retests_are_explicit():
    from application.run import verify_freeze
    verify_freeze()
    data = json.loads((ROOT / 'data/application/sealed_cases.json').read_text())
    assert len(data) == 72
    development = [v for v in data if v['split'] == 'dev']
    test = [v for v in data if v['split'] == 'test']
    ordinary = [v for v in test if v['category'] != 'boundary']
    boundary = [v for v in test if v['category'] == 'boundary']
    assert (len(development), len(test), len(ordinary), len(boundary)) == (24, 48, 40, 8)
    fields = ('initial', 'hidden', 'unavailable', 'correction')
    signature = lambda row: _hash({key: row.get(key) for key in fields})
    previous = {signature(v) for v in development}
    repeated = [v['case_id'] for v in boundary if signature(v) in previous]
    assert repeated == [f'test_boundary_{i:02}' for i in range(1, 5)]
    assert all(signature(v) not in previous for v in ordinary)
    assert all(v['reference']['optimal_regimes'] in [['ordinary_mixed_z1'], ['ordinary_mixed_z2']] for v in ordinary)
    assert {v['family_id'] for v in ordinary} <= {v['family_id'] for v in development}


def test_quote_tool_reads_public_definitions_not_case_or_answer_store(monkeypatch):
    from application.fare import QuoteTool
    original = Path.read_text; reads = []
    def guarded(path, *args, **kwargs):
        reads.append(str(path))
        assert path.name not in ('sealed_cases.json', 'public_cases.json', 'ap2_natural_forms.json')
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'read_text', guarded)
    declared = dict(zones='10', calendar='independent_day', timing='quick_return', eligibility='adult30_resident_first')
    calendars = {'independent_day': {'dates': ['2026-06-09']}}
    quote = QuoteTool(calendars=calendars).quote(declared, {key: 'hypothetical' for key in declared})
    assert quote['status'] == 'quoted'
    assert min(p['total_cents'] for p in quote['regimes']) == 300
    assert reads and all('sealed_cases' not in v for v in reads)


def test_reference_rejects_reduced_ticket_without_card_on_second_day():
    from application.fare import quote_journey
    from application.state import make_journey
    from application.reference import audit_plan
    declared = dict(zones='10', calendar='independent_two_days', timing='quick_return', eligibility='adult30_resident_first')
    calendars = {'independent_two_days': {'dates': ['2026-06-01', '2026-06-02']}}
    plan = next(p for p in quote_journey(make_journey(declared, calendars))['regimes'] if p['regime'] == 'half_mixed_z1')
    assert audit_plan(plan, declared, calendars=calendars)['eligible']
    invalid = deepcopy(plan)
    card = next(p for p in invalid['purchases'] if p['product'] == 'half_fare_first')
    card.update(start='2025-06-02', end='2026-06-01')
    audited = audit_plan(invalid, declared, calendars=calendars)
    assert not audited['eligible'] and not audited['cost_correct']
    assert 'reduced_without_valid_half_fare' in audited['errors']


def test_legacy_literal_extractor_is_diagnostic_not_language_invariant():
    from application.evaluation import visible_audit
    plan = {'purchases': [{'product': 'frimobil_single_full_1'}], 'total_cents': 300}
    canonical = {'plan': plan, 'visible_text': 'frimobil_single_full_1 CHF 3.00; age 30, second class, first purchase, ordinary tariffs, no refunds. T651.4 2026-06-01.'}
    paraphrase = {'plan': plan, 'visible_text': 'One full-price Frimobil single ticket for one zone costs CHF 3. A thirty-year-old resident travelling in 2nd class makes a first-time purchase at the standard tariff, without a refund. Source T651.4, edition 2026-06-01.'}
    a, b = visible_audit(canonical), visible_audit(paraphrase)
    assert a['provenance_retained'] and a['product_specificity_complete'] and a['cost_visible_and_matches']
    assert not b['provenance_retained'] and not b['product_specificity_complete'] and not b['cost_visible_and_matches']
    # This is an explicit legacy diagnostic, not a claim that the paraphrase is false.


def test_unapproved_legacy_adapter_stops_before_any_generation(tmp_path, monkeypatch):
    import application.llm as legacy
    permit = tmp_path / 'denied.json'; permit.write_text(json.dumps({'approved': False}))
    def forbidden(*_args, **_kwargs): raise AssertionError('No model or endpoint may be contacted by an independent test')
    monkeypatch.setattr(legacy, '_post_local', forbidden)
    with pytest.raises(PermissionError): legacy.collect(permit, limit=1)


def test_ap2_cards_do_not_change_when_held_out_statistics_are_corrupted(tmp_path):
    from application.ap2 import build_background_cards
    original = ROOT / 'theory/results/rq1/rules.csv'
    with original.open() as stream:
        reader = csv.DictReader(stream); fields = reader.fieldnames; rows = list(reader)
    target = tmp_path / 'counterfactual_rules.csv'
    for row in rows:
        for key in fields:
            if key.startswith('test_') or key in ('direction_reproduced', 'effective_summary', 'reproduced_effect_strength'):
                row[key] = 'counterfactual_heldout_value_not_for_selection'
    with target.open('w') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields); writer.writeheader(); writer.writerows(rows)
    assert build_background_cards(original) == build_background_cards(target)


def test_ap2_prompt_is_invariant_to_sealed_answers_and_future_events(tmp_path):
    from application.ap2 import prepare, load_inputs
    source = json.loads((ROOT / 'data/application/public_cases.json').read_text())[0]
    public = tmp_path / 'public.json'; public.write_text(json.dumps([source]))
    messages = []
    for i in (0, 1):
        sealed = tmp_path / f'sealed_{i}.json'
        sealed.write_text(json.dumps([{'case_id': source['case_id'], 'hidden': f'UNSEEN_SECRET_{i}',
                                      'correction': f'UNSEEN_FUTURE_{i}', 'reference': f'UNSEEN_BEST_PLAN_{i}'}]))
        destination = tmp_path / f'prepared_{i}'
        manifest = prepare(destination, public_path=public, sealed_path=sealed, natural_path=None)
        assert manifest['mode_counts'] == {'semantic': 1, 'text': 3}
        records = load_inputs(destination)
        messages.append([row['messages'] for row in records])
        assert 'UNSEEN_' not in json.dumps(messages[-1])
        for row in records:
            packet = json.loads(row['messages'][1]['content'])
            assert 'timing_definitions' in packet and 'eligibility_definitions' in packet
            if row['mode'] == 'text':
                assert 'visible_state' not in packet and 'visible_text' in packet
    assert messages[0] == messages[1]


def test_ap2_text_user_reply_contains_only_requested_answer_and_explicit_correction():
    from application.ap2 import answer_reply, correction_reply
    from application.state import JourneyState
    options = {'zones': ['10', '10+11'], 'calendar': ['dense_1_o2', 'dense_20_o2'],
               'timing': ['quick_return', 'separate_return'], 'eligibility': ['adult30_resident_first']}
    state = JourneyState(options).reveal('timing', None)
    answer = [{'field': 'timing', 'value': None, 'provenance': 'scripted_user_answer'}]
    reply = answer_reply(state, answer, 'text')
    assert reply == {'answers': answer}
    assert 'zones' not in json.dumps(reply) and 'calendar' not in json.dumps(reply)
    changed = state.correct('timing', 'single')
    correction = correction_reply(changed, {'field': 'timing', 'value': 'single'}, 'text')
    assert correction['field'] == 'timing' and correction['value'] == 'single'
    assert 'visible_state' not in correction and 'options' not in correction
    assert 'UNSEEN_' not in json.dumps(correction)


@pytest.mark.parametrize('other_calendar', ['dense_20_o2', 'dense_1_o7'])
def test_hidden_point_success_does_not_certify_a_shared_concrete_plan(other_calendar):
    from application.state import JourneyState, make_journey
    from application.fare import quote_journey
    from application.reference import reference_costs
    from application.evaluation import score_event
    hidden = {'zones': '10', 'calendar': 'dense_1_o2', 'timing': 'single', 'eligibility': 'adult30_resident_first'}
    options = {key: [value] for key, value in hidden.items()}
    options['calendar'] = ['dense_1_o2', other_calendar]
    state = JourneyState(options)
    quote = quote_journey(make_journey(hidden))
    plan = min(quote['regimes'], key=lambda row: row['total_cents'])
    case = {'case_id': 'independent_fixture', 'family_id': 'independent_fixture', 'split': 'test', 'category': 'coarse_variable',
            'hidden': hidden, 'reference': reference_costs(hidden)}
    event = {'state': state.to_dict(), 'output': {'action': 'answer', 'candidates': [plan['regime']], 'plan': plan,
             'reason': 'fixture', 'visible_text': 'This concrete plan has minimum cost for every possible calendar.'}}
    score = score_event(case, event, 0)
    other = reference_costs({**hidden, 'calendar': other_calendar})
    assert other['optimal_regimes'] == case['reference']['optimal_regimes']
    assert score['cost_correct'] and score['eligible']
    assert score['premature_certainty']
    if other_calendar == 'dense_1_o7':
        assert other['minimum_cents'] == case['reference']['minimum_cents']
        # Equal regime and equal money still do not make a date-specific ticket robust.


def test_ap2_asks_interrupted_by_correction_still_consume_the_field_budget():
    from application.llm_ap2 import Consultation
    from application.ap2 import DEFAULT_BUDGETS
    initial = {'zones': ['10'], 'calendar': ['dense_1_o2'], 'timing': ['single'], 'eligibility': ['adult30_resident_first']}
    case = {'initial': initial, 'hidden': {key: values[0] for key, values in initial.items()}, 'unavailable': [],
            'correction': {'field': 'calendar', 'value': 'dense_20_o2', 'after_decisions': 1}}
    session = Consultation({'mode': 'semantic', 'messages': []}, case, DEFAULT_BUDGETS)
    result = session.apply({'action': 'ask', 'fields': ['timing'] * 6, 'text': 'Please confirm these six requested fields.'})
    assert result['kind'] == 'transition' and result['corrected']
    assert session.request_attempts == 6
    second = session.apply({'action': 'ask', 'fields': ['timing'], 'text': 'Please confirm timing once more.'})
    assert second['kind'] == 'final' and second['status'] == 'question_budget_exhausted'
    assert second['request_attempts'] == 7


def _collector_fixture(tmp_path, records=2):
    from application.ap2 import prepare, load_inputs
    prepared = tmp_path / 'prepared'; manifest = prepare(prepared)
    inputs = [row for row in load_inputs(prepared) if row['split'] == 'dev' and row['mode'] == 'semantic'][:records]
    runtime = tmp_path / 'independent_transport_fixture.py'; runtime.write_text('# Metadata fixture only; no model runtime.\n')
    permit = {'scope': 'application_AP2', 'phase': 'pilot', 'method_id': 'independent-unit-fixture',
              'authorization': {'authorized': True, 'source': 'user_explicit_instruction', 'reference': 'Local independent test; no external runtime'},
              'identity_verified_by': 'agent', 'model_id': 'unit-fixture', 'model_revision': 'unit-fixture',
              'model_file_sha256': '1' * 64, 'tokenizer_sha256': '2' * 64, 'chat_template_sha256': '3' * 64,
              'backend': 'unit-fixture-no-model', 'inputs_sha256': manifest['inputs_sha256'],
              'runtime_files_sha256': {str(runtime): hashlib.sha256(runtime.read_bytes()).hexdigest()},
              'runtime_dependencies': {'python': platform.python_version()},
              'intended_ids': [row['record_id'] for row in inputs], 'temperature': 0, 'seed': 20261211,
              'max_new_tokens': 512, 'context_window_tokens': 32768, 'max_generations': 10,
              'generation_timeout_seconds': 10, 'case_timeout_seconds': 100}
    path = tmp_path / 'permit.json'; path.write_text(json.dumps(permit))
    return path, prepared, tmp_path / 'observed'


def _fixture_response(action):
    return {'id': 'independent-unit-fixture-not-real-generation', 'choices': [{'message': {'content': json.dumps(action)}, 'finish_reason': 'stop'}],
            'usage': {'prompt_tokens': 100, 'completion_tokens': 20, 'total_tokens': 120}}


def test_ap2_scorer_keeps_the_unstarted_intended_case_without_fake_explanation(tmp_path):
    from application.llm_ap2 import collect
    from application.ap2_score import score_run
    permit, prepared, out = _collector_fixture(tmp_path)
    stop = {'action': 'stop', 'candidates': [], 'text': 'I cannot establish a justified purchase plan.'}
    collect(permit, prepared_dir=prepared, outdir=out, limit=1, token_counter=lambda _: 100,
            transport=lambda *_: _fixture_response(stop))
    scored = score_run(out, prepared_dir=prepared, write=False)
    assert len(scored['rows']) == scored['intended_records'] == 2
    assert [row['protocol_status'] for row in scored['rows']] == ['finished', 'not_started']
    assert all(not row['robust_correct'] for row in scored['rows'])
    assert len(scored['semantic_audit']) == 1
    assert scored['semantic_audit'][0]['visible_text'] == stop['text']
    assert all(row['semantic_audit_status'] == 'pending' for row in scored['rows'])


def test_ap2_scorer_rejects_inventory_that_drops_a_frozen_intended_id(tmp_path):
    from application.llm_ap2 import collect
    from application.ap2_score import score_run
    permit, prepared, out = _collector_fixture(tmp_path)
    collect(permit, prepared_dir=prepared, outdir=out, token_counter=lambda _: 100,
            transport=lambda *_: _fixture_response({'action': 'stop', 'candidates': [], 'text': 'No confirmed recommendation.'}), limit=1)
    path = out / 'run_manifest.json'; manifest = json.loads(path.read_text())
    manifest['intended_records'] = manifest['intended_records'][:1]
    path.write_text(json.dumps(manifest))
    with pytest.raises(RuntimeError): score_run(out, prepared_dir=prepared, write=False)


def test_ap2_resume_after_final_preserves_attempt_counts_without_regeneration(tmp_path, monkeypatch):
    import application.llm_ap2 as collector
    permit, prepared, out = _collector_fixture(tmp_path, records=1)
    real_emit = collector.Journal.emit
    def interrupted_emit(journal, event, *args, **kwargs):
        if event == 'completed': raise KeyboardInterrupt('Injected interruption after durable final advice')
        return real_emit(journal, event, *args, **kwargs)
    monkeypatch.setattr(collector.Journal, 'emit', interrupted_emit)
    action = {'action': 'ask', 'fields': ['timing'] * 7, 'text': 'Confirm these seven fields.'}
    with pytest.raises(KeyboardInterrupt):
        collector.collect(permit, prepared_dir=prepared, outdir=out, token_counter=lambda _: 100,
                          transport=lambda *_: _fixture_response(action))
    monkeypatch.setattr(collector.Journal, 'emit', real_emit)
    def forbidden(*_): raise AssertionError('The durable response must not be regenerated')
    collector.collect(permit, prepared_dir=prepared, outdir=out, token_counter=lambda _: 100, transport=forbidden)
    events = collector.read_events(out / 'events.jsonl')
    assert sum(row['event'] == 'model_response' for row in events) == 1
    final = next(row for row in events if row['event'] == 'final_advice')
    completed = next(row for row in events if row['event'] == 'completed')
    assert final['request_attempts'] == completed['request_attempts'] == 7
    assert completed['status'] == 'question_budget_exhausted'


def test_ap2_hypothetical_quote_does_not_confirm_a_compatible_alternative():
    from application.llm_ap2 import Consultation
    from application.ap2 import DEFAULT_BUDGETS
    initial = {'zones': ['10'], 'calendar': ['dense_1_o2', 'dense_20_o2'], 'timing': ['single'], 'eligibility': ['adult30_resident_first']}
    case = {'initial': initial, 'hidden': {key: values[-1] for key, values in initial.items()}, 'unavailable': [], 'correction': None}
    session = Consultation({'mode': 'text', 'messages': []}, case, DEFAULT_BUDGETS)
    declared = {key: values[0] for key, values in initial.items()}
    result = session.apply({'action': 'quote', 'declared': declared, 'text': 'Checking one possible calendar.'})
    assert result['reply']['provenance']['calendar'] == 'hypothetical'
    assert result['after_state']['options']['calendar'] == initial['calendar']
    assert result['after_state']['questions'] == []
    assert session.request_attempts == 0 and session.quote_attempts == 1

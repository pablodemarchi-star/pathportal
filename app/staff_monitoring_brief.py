"""Compact, generalised staff-facing copy, independent of internal case histories."""
import re
from datetime import date

SENIOR_CONTEXT = (
    'As a senior staff member, your expertise makes you a key reference for the team. '
    'This review takes a more exacting look at consistency, procedural accuracy and the example you set. '
    'Feedback is intended to support your continued development and strengthen your positive influence on colleagues.'
)

PDF_OVERVIEWS = {
    'strong': 'Your performance demonstrates a strong contribution to examination delivery. Continue to build on these strengths and maintain consistent preparation across future assignments.',
    'meets': 'Your performance meets the expected standard in the areas assessed. Maintain these strengths and continue developing a dependable, well-prepared approach to examination delivery.',
    'improvement': 'Your performance has strengths to build on, alongside areas that require improvement. Give the priorities below deliberate attention when preparing for future examination assignments.',
    'significant': 'Substantial improvement is required to meet the standard expected for examination delivery. Address the priorities below with careful preparation and consistent application of Path Examinations guidelines.',
    'insufficient': 'There is not enough individual evidence to reach a fair overall performance conclusion. Use future assignments to demonstrate your preparation, procedural accuracy and contribution to examination delivery.',
}
STRENGTHS = {
    'arrival': 'Preparation and punctuality support a dependable start to examination delivery.',
    'attitude': 'Your approach to collaboration supports the work of the examination team.',
    'responsibilities': 'You demonstrate an appropriate understanding of your role and its responsibilities.',
    'staff_id': 'You meet the expected staff identification requirements.',
    'dress_code': 'Your professional presentation meets the standard expected for examination delivery.',
    'language': 'Your use of English supports the expected examination delivery standard.',
    'exam_environment': 'You provide an appropriate environment for examination delivery.',
    'it_skills': 'Your technical skills support effective use of the required examination tools.',
}
IMPROVEMENTS = {
    'arrival': 'Allow sufficient time to confirm your assignment, prepare the room and complete setup before candidates arrive.',
    'attitude': 'Strengthen practical teamwork through clear communication, timely support and appropriate initiative.',
    'responsibilities': 'Confirm your assigned room and responsibilities, and consistently follow the procedures in the Path Examinations guidelines.',
    'staff_id': 'Include your staff ID in your preparation checklist and wear it throughout the assignment as required.',
    'dress_code': 'Align your professional presentation with the standards established for examination staff.',
    'language': 'Use English consistently and practise the required examination instructions before delivery.',
    'exam_environment': 'Check the examination environment against the required conditions before delivery begins.',
    'it_skills': 'Practise the examination platform and technical escalation procedures before accepting further assignments.',
    'overall': 'Review the role guidelines and strengthen preparation, accuracy and independent execution.',
    'materials': 'Apply the prescribed checking, reconciliation, packing and labelling procedures carefully to prevent avoidable handling errors.',
    'institution': 'Provide clear, consistent guidance and professional support within your examination responsibilities.',
}


def make_brief(report):
    from app.staff_monitoring import ACTIONS
    priority = {'significant': 0, 'improvement': 1, 'insufficient': 2, 'meets': 3, 'strong': 4}
    concerns = sorted([d for d in report['dimensions'] if d['rating'] in {'significant', 'improvement'}],
                      key=lambda d: (priority[d['rating']], d['key']))
    if len(concerns) > 1:
        concerns = [d for d in concerns if d['key'] != 'overall']
    positives = [d for d in report['dimensions'] if d['rating'] in {'strong', 'meets'} and d['key'] in STRENGTHS]
    plans = []
    for dimension in concerns[:3]:
        focus, _, _ = ACTIONS[dimension['key']]
        plans.append(dict(focus=focus, action=IMPROVEMENTS[dimension['key']],
                          success='Demonstrate consistent application of the expected standard in future assignments.'))
    return dict(overview=PDF_OVERVIEWS[report['rating']],
        senior_context=SENIOR_CONTEXT if report.get('senior_staff') else '',
        strengths=[STRENGTHS[d['key']] for d in positives[:4]],
        priorities=[IMPROVEMENTS[d['key']] for d in concerns[:5]], development_plan=plans)


def privacy_terms(data):
    terms = set(data.get('private_names', []))
    for item in data['sessions']:
        terms.add(item['name'])
        when = date.fromisoformat(item['date'])
        terms.update([item['date'], when.strftime('%d/%m/%Y'), when.strftime('%d %B %Y'), when.strftime('%B %d, %Y')])
    for source in data['evidence']:
        institution = source.get('institution_name')
        if institution:
            terms.add(institution)
        raw = source.get('raw_notes', '').strip()
        if len(raw) >= 25:
            terms.add(raw)
        for text in source.get('raw_comments', {}).values():
            if isinstance(text, str) and len(text.strip()) >= 25:
                terms.add(text.strip())
    return {term.casefold() for term in terms if term and len(term) >= 4}


def validate_brief(brief, data=None):
    if not isinstance(brief.get('senior_context', ''), str) or len(brief.get('senior_context', '')) > 500:
        raise ValueError('The Senior staff context must contain no more than 500 characters.')
    if not isinstance(brief.get('overview'), str) or not brief['overview'].strip() or len(brief['overview']) > 550:
        raise ValueError('The PDF overview must contain 1–550 characters.')
    for name, maximum, length in [('strengths', 4, 180), ('priorities', 5, 210)]:
        values = brief.get(name)
        if not isinstance(values, list) or len(values) > maximum:
            raise ValueError(f'Use at most {maximum} PDF {name}.')
        if any(not isinstance(value, str) or not value.strip() or len(value) > length for value in values):
            raise ValueError(f'Each PDF {name[:-1] if name.endswith("s") else name} must contain 1–{length} characters.')
    plans = brief.get('development_plan')
    if not isinstance(plans, list) or len(plans) > 3:
        raise ValueError('Use at most three PDF development priorities.')
    for plan in plans:
        for key, limit in [('focus', 70), ('action', 210), ('success', 150)]:
            if not isinstance(plan.get(key), str) or not plan[key].strip() or len(plan[key]) > limit:
                raise ValueError(f'Each PDF development {key} must contain 1–{limit} characters.')
    if data:
        texts = [brief['overview'], brief.get('senior_context', ''), *brief['strengths'], *brief['priorities'],
                 *[text for plan in plans for text in plan.values()]]
        for text in texts:
            normalised = ' '.join(text.casefold().split())
            identifying_patterns = [r'\b\d{4}-\d{2}-\d{2}\b', r'\b\d{1,2}/\d{1,2}/\d{4}\b',
                r'\b(?:one|two|three|\d+)\s+(?:sessions?|incidents?|discrepancies?|assessments?)\b',
                r'\b(?:the|your)\s+supervisor\s+(?:reported|stated|said|noted|observed)\b',
                r'\b(?:in|during|at)\s+(?:one|a particular|that|the last|the most recent|a recent)\s+(?:exam(?:ination)?\s+)?session\b']
            if any(re.search(pattern, normalised) for pattern in identifying_patterns):
                raise ValueError('Generalise the PDF feedback: describe the expected behaviour without identifying an episode, its frequency or the evaluator.')
            if any(re.search(r'(?<!\w)' + re.escape(' '.join(term.split())) + r'(?!\w)', normalised) for term in privacy_terms(data)):
                raise ValueError('Generalise the PDF feedback: remove session names, dates, institutions, evaluator names and original quotations. Keep case details in the internal report.')

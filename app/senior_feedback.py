"""Identified annual Senior feedback and manually saved drafts."""
import json
import uuid
from flask import abort, current_app, jsonify, render_template, request, url_for
from app import db
from app import models as m

INTRO = "Reflect on the examination season to recognise progress, identify difficulties and turn field observations into academic and operational improvements. Focus on Path's work and the experience of candidates, institutions and the team. Compare with previous years only where you experienced comparable situations."


def is_senior(person):
    return bool(person and person.seniority)


def questionnaire():
    groups = []
    def section(title, prompt, hint, fields):
        number = len(groups) + 1
        questions = []
        for index, (key, text, kind, low, high) in enumerate(fields, 1):
            if number == 1:
                index = (index + 1) // 2 if index <= 6 else index - 3
            questions.append(dict(key=key, text=text, kind=kind, low=low, high=high,
                                  optional=True, number=f"{number}.{index}"))
        groups.append(dict(number=number, title=title, description=prompt, hint=hint, questions=questions))
    def text(key, label): return (key, label, 'text', '', '')
    def rating(key, label, low='Very poor', high='Excellent'): return (key, label, 'scale', low, high)
    def roles(key): return [text(key+'_examiner', 'In your role as Examiner'), text(key+'_supervisor', 'In your role as Supervisor')]
    section('The year in review', 'How would you describe the latest examination season? What improved, what evidence supports this, and what needs more attention?', '',
        [text('strength_examiner','A strength to maintain · Examiner evidence'), text('strength_supervisor','A strength to maintain · Supervisor evidence'),
         text('improvement_examiner','Improvement observed this year · Examiner evidence'), text('improvement_supervisor','Improvement observed this year · Supervisor evidence'),
         text('difficulty_examiner','The difficulty with the greatest impact · Examiner evidence'), text('difficulty_supervisor','The difficulty with the greatest impact · Supervisor evidence'),
         rating('overall_period','How would you rate your overall experience working with Path Examinations during this examination period?'),
         rating('examiner_experience','How would you rate your experience as Examiner this year?'),
         rating('supervisor_experience','How would you rate your experience as Supervisor this year?'),
         rating('supported','How supported, valued and cared for did you feel as a member of the Path Examinations team?', 'Not at all', 'Extremely')])
    section('Training and initial preparation', 'What preparation proved useful during sessions, and which situations need more practice?',
        'Distinguish topics requiring explanation, simulation or agreement on criteria. Which real case from this year would you use in future training? For each topic, explain what worked, what needs adjustment and the concrete experience behind your observations.',
        [text('training_examiner','Cases for Examiner training'), text('training_supervisor','Cases for Supervisor training')])
    section('Invitations and advance information', 'Did the notice and information you received allow you to prepare well? What should be adjusted?',
        'Consider confirmation of participation, role, times, venue, modules, assigned team, changes, emergency contact and administrative conditions. What information arrived late, was contradictory or required repeated enquiries?', roles('invitations'))
    section('Exam centres', 'Which conditions at exam centres supported quality work, and which required intervention?',
        'Consider reception, rooms, acoustics, privacy, movement, waiting areas, equipment and the institutional contact. Was information about candidates and agreed NEP accommodations available in time? What should be checked beforehand?', roles('centres'))
    section('Logistics and travel', 'How did travel arrangements work, and what changes would improve arrival, work and the return journey?',
        'Review times, travel margins, accommodation where applicable, coordination, contacts for changes and clarity about expenses or reimbursements. Distinguish planning failures from unexpected events and assess the response.', [text('travel','Your response')])
    section('Materials and their administration', 'Which parts of the materials process worked well, and which step created the most work or risk?',
        'Consider receipt, quantity checks, identification, preparation, distribution, use, collection, secure storage and return. Include audio, printed and contingency materials. What check or presentation change would have helped?', [text('materials_supervisor','In your role as Supervisor')])
    section('Sinapsis and the internal portal', 'What worked, and where did a specific difficulty arise? Specify whether each action relates to the Examiner role, Supervisor role or both.', '',
        [rating('sinapsis','How would you rate the Sinapsis updates in terms of usability and efficiency?'),
         rating('portal','How useful and user-friendly did you find the new ‘Your exam sessions’ portal?', 'Not at all useful','Extremely useful'),
         text('sinapsis_comments','Sinapsis · Your observations'),text('portal_comments','Internal portal · Your observations')])
    section('The examinations themselves', 'Which tasks helped candidates demonstrate their level, and which materials should be reviewed?',
        'Review instructions, tasks, images, audio, legibility and accessibility. Identify the level, version, module, task or item. Distinguish a materials difficulty from an administration difficulty.',
        [text('exams_examiner','In your role as Examiner'),
         rating('grouping','How would you rate the new grouping of skills into Reading and Writing (RW) and Listening and Speaking (LS) modules?'),
         rating('both_modules','How comfortable did you feel being responsible for both RW and LS modules during the same exam session?', 'Not at all comfortable','Extremely comfortable')])
    section('Reading and Writing administration', 'When was Reading and Writing administration most consistent, and where did differences arise?',
        'Explore admission, preparation, instructions, distribution, queries, timing, agreed accommodations, collection and recording. What needed clarification or additional intervention, and what instruction would have helped?', roles('rw'))
    section('Listening and Speaking administration', 'How did listening, interaction and the application of criteria work across people and sessions?',
        'Review instructions, audio, turns, participation by all candidates, Examiner interventions, transitions and records. When examining, which Speaking assessment criteria needed clarification or calibration?', [text('ls_examiner','In your role as Examiner')])
    section('Duration, schedules, transitions and breaks', 'How did planned timings work? When did actual timings differ, and what was the effect?',
        'Consider preparation, admission, transitions and closing. Were breaks possible and sufficient to recover suitable working conditions? What schedule adjustment would you try, and how would you assess its outcome?', roles('timing'))
    section('The Examiner and Supervisor team', 'Which team practices should be shared, and what needs for support or role clarity did you observe?',
        'Explore coordination, preparation, communication, workload distribution and support for those who needed it. Which situations required your Senior experience? What resource would enable the rest of the team to resolve them consistently?', roles('team'))
    section('Online sessions', 'How was the online academic and operational experience, and what should change before the next examination season?',
        'Review technical preparation, admission, waiting, identification under the procedure, instructions, interaction and recording. What happened during disconnections? Who decided how to continue? Distinguish connection, equipment, platform, preparation and procedure.', [text('online_examiner','In your role as Examiner')])
    section('Irregularities and unexpected situations', 'Which events require institutional review, and how were they managed during and after the session?',
        'Specify what you observed directly, what remains unconfirmed, the condition or procedure affected, impact, immediate response, reporting channel and current status. What is still pending, and who should take ownership? A significant incident deserves attention even if it occurred only once.', roles('incidents'))
    section('End-of-session report', 'Did the report help record relevant matters and ensure reports were followed up?',
        'In your role as Supervisor: which field was missing, unnecessary or confusing? Could you distinguish an observation, an irregularity and a matter requiring a response? Record concrete actions the team could perform more consistently after training. Seniors may propose needs and contribute to training design as agreed.',
        [text('report_keep','Field or step to keep'),text('report_change','Field or step to change'),text('report_benefit','How the change would help'),text('training_actions','Concrete actions and training needs')])
    section('Additional comments', 'Share any comments, needs or opinions not already mentioned.', '', [text('additional_comments','Your response')])
    return groups


def draft_for(ref, year):
    return next((item for item in m.StaffFeedbackResponse.query.filter_by(person_ref=ref, year=year).all()
                 if json.loads(item.answers_json).get('_senior_draft')), None)


def save(ref, year, row, person):
    from app.staff_feedback import now_local
    action = request.form.get('action')
    if action not in {'save', 'submit'}:
        return jsonify(ok=False, error='Choose Save for later or Submit.'), 400
    try:
        incoming = json.loads(request.form.get('answers', '{}'))
        if not isinstance(incoming, dict): raise ValueError('Invalid answers.')
        answers = {}
        groups = questionnaire()
        for group in groups:
            for question in group['questions']:
                value = incoming.get(question['key'])
                if value is None or value == '': continue
                if question['kind'] == 'scale':
                    if type(value) is not int or not 1 <= value <= 10: raise ValueError('Ratings must be between 1 and 10.')
                else:
                    if not isinstance(value, str) or len(value) > 5000: raise ValueError('Written answers must be at most 5,000 characters.')
                    value = value.strip()
                    if not value: continue
                answers[question['key']] = value
        missing = sum(q['key'] not in answers for g in groups for q in g['questions'])
        if action == 'submit' and missing and request.form.get('confirm_incomplete') != '1':
            db.session.rollback()
            return jsonify(ok=False, needs_confirmation=True, unanswered=missing,
                           error=f'{missing} questions have not been answered. Submit anyway?'), 400
    except (ValueError, TypeError) as error:
        db.session.rollback()
        return jsonify(ok=False, error=str(error)), 400
    item = draft_for(ref, year)
    if item is None:
        item = m.StaffFeedbackResponse(id=uuid.uuid4().hex, year=year, person_ref=ref)
        db.session.add(item)
    answers.update(_senior=True, _senior_draft=action == 'save', _revision=row.revision)
    item.profile_name = person.full_name
    item.entered_name = person.full_name
    item.submitted_on = now_local().date()
    item.answers_json = json.dumps(answers, ensure_ascii=False)
    item.questionnaire_json = json.dumps(groups, ensure_ascii=False)
    row.completed = action == 'submit'
    row.last_anonymous = False
    row.revision += 1
    db.session.commit()
    return jsonify(ok=True, revision=row.revision, submitted=row.completed)

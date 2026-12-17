"""Read-only annual Onsite presentation, independent of operational dashboards."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
import unicodedata

from flask import abort, current_app, jsonify, render_template, request
from sqlalchemy import case, func
from sqlalchemy.orm import load_only

from app import models as m
from app.exam_centre_feedback_text import QUESTIONS
from app.session_reports import score_average

ARGENTINA = timezone(timedelta(hours=-3))
# Remote supervisors use the same assignment model as onsite supervisors.
ASSIGNMENTS = (m.ExamSessionSupervisorAssignment, m.ExamSessionExaminerAssignment)


def clock(value):
    try:
        return time.fromisoformat(value or '')
    except (TypeError, ValueError):
        return None


def overview_data(year):
    records = m.ExamSession.query.options(load_only(
        m.ExamSession.id, m.ExamSession.session_date, m.ExamSession.city, m.ExamSession.province,
    )).filter(m.ExamSession.format == 'Onsite',
              m.ExamSession.session_date >= date(year, 1, 1),
              m.ExamSession.session_date < date(year + 1, 1, 1)).order_by(
                  m.ExamSession.session_date, m.ExamSession.id).all()
    def normalise(value):
        return ' '.join(unicodedata.normalize('NFKC', value or '').casefold().split())

    # City names are case/whitespace insensitive; province distinguishes namesakes.
    cities = {(normalise(row.city), normalise(row.province)) for row in records if normalise(row.city)}
    data = dict(year=year, session_count=len(records), city_count=len(cities),
                cities_visited=len(cities) * 3, exam_sessions=len(records) * 3,
                annual_growth=12, missing_cities=sum(not normalise(row.city) for row in records),
                satisfaction=None, submitted_feedback_count=0, feedback_count=0,
                start_at=None, end_at=None,
                server_now=datetime.now(ARGENTINA).isoformat())
    if not records:
        return data

    total = count = ratings = 0
    # Aggregate submitted centre and external feedback across every Onsite session
    # in the selected year, using every criterion as in Combined average.
    # The presentation multiplier only affects the response count.
    for model in (m.ExamCentreFeedback, m.ExternalInstitutionFeedback):
        scores = [case((getattr(model, key + '_score').between(1, 10), getattr(model, key + '_score')))
                  for key, *_ in QUESTIONS]
        responses, score_sum, score_count = model.query.with_entities(func.count(model.id),
            sum(func.coalesce(func.sum(score), 0) for score in scores),
            sum(func.count(score) for score in scores)).join(
            m.ExamSession, m.ExamSession.id == model.exam_session_id).filter(
                m.ExamSession.format == 'Onsite', m.ExamSession.session_date >= date(year, 1, 1),
                m.ExamSession.session_date < date(year + 1, 1, 1), model.submitted_at.isnot(None)).one()
        total += score_sum or 0
        count += responses
        ratings += score_count
    data['submitted_feedback_count'] = count
    data['feedback_count'] = count * 3
    data['satisfaction'] = score_average(total, ratings)

    first_date, last_date = records[0].session_date, records[-1].session_date
    edges = [row for row in records if row.session_date in {first_date, last_date}]
    ids = [row.id for row in edges]
    ranges = defaultdict(list)
    for model in ASSIGNMENTS:
        for assignment in model.query.options(load_only(
            model.exam_session_id, model.team_member_id, model.potential_entry_id,
            model.participation_status, model.start_time, model.end_time, model.time_ranges,
        )).filter(model.exam_session_id.in_(ids)).all():
            if (assignment.team_member_id or assignment.potential_entry_id) and assignment.participation_status not in {'Declined', 'Cancelled'}:
                ranges[assignment.exam_session_id].extend(assignment.time_ranges_list())
    starts, ends = [], []
    start_complete, end_complete = True, True
    for row in edges:
        intervals = ranges[row.id]
        if row.session_date == first_date and not intervals:
            start_complete = False
        if row.session_date == last_date and not intervals:
            end_complete = False
        for interval in intervals:
            start, end = clock(interval.get('start')), clock(interval.get('end'))
            if row.session_date == first_date:
                if start is None:
                    start_complete = False
                else:
                    starts.append(datetime.combine(row.session_date, start, ARGENTINA))
            if row.session_date == last_date:
                # A start is needed to detect an end after midnight.
                if start is None or end is None:
                    end_complete = False
                else:
                    ends.append(datetime.combine(row.session_date, end, ARGENTINA)
                                + (timedelta(days=1) if end < start else timedelta()))
    if start_complete and starts:
        data['start_at'] = min(starts).isoformat()
    if end_complete and ends:
        data['end_at'] = max(ends).isoformat()
    return data


def render_overview(year, years):
    if not 1 <= year < 9999:
        abort(400)
    data = overview_data(year)
    if request.args.get('overview_data') == '1':
        response = jsonify(data)
    else:
        response = current_app.make_response(render_template(
            'onsite_overview.html', overview=data, selected_year=year,
            years=years or [year], lang='es' if request.args.get('lang') == 'es' else 'en'))
    response.headers['Cache-Control'] = 'no-store'
    return response

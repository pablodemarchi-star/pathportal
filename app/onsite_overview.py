"""Read-only annual Onsite presentation, independent of operational dashboards."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
import unicodedata

from flask import abort, current_app, jsonify, render_template, request
from sqlalchemy.orm import load_only

from app import models as m

ARGENTINA = timezone(timedelta(hours=-3))
ASSIGNMENTS = (m.ExamSessionSupervisorAssignment, m.ExamSessionExaminerAssignment,
               m.ExamSessionInternAssignment)


def clock(value):
    try:
        return time.fromisoformat(value or '')
    except (TypeError, ValueError):
        return None


def overview_data(year):
    records = m.ExamSession.query.options(load_only(
        m.ExamSession.id, m.ExamSession.session_date, m.ExamSession.city,
        m.ExamSession.province, m.ExamSession.emergency_contact_required,
        m.ExamSession.emergency_contact_not_required, m.ExamSession.emergency_contact_member_id,
        m.ExamSession.emergency_contact_participation_status,
        m.ExamSession.emergency_contact_start_time, m.ExamSession.emergency_contact_end_time,
        m.ExamSession.emergency_contact_additional_contacts,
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
                start_at=None, end_at=None,
                server_now=datetime.now(ARGENTINA).isoformat())
    if not records:
        return data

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
    for row in edges:
        if row.emergency_contact_required and not row.emergency_contact_not_required:
            for contact in row.emergency_contact_rows():
                if contact.get('member_id') and contact.get('status') not in {'Declined', 'Cancelled'}:
                    ranges[row.id].append(dict(start=contact.get('start_time'), end=contact.get('end_time')))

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
